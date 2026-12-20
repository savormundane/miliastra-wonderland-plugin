#!/usr/bin/env python3
"""Plugin-free `.gia` binary exporter and wire verifier for Miliastra Wonderland.

Auto-selects static prefabs for marked single assets up to 999 parts and independent static entities for scenes
(`scripts/offline_gia/` + `entity_template.gia`) and plugin-free Blender snapshot extraction
(`offline_blend_extract.py` with `--factory-startup --disable-autoexec`).
Does not require YuanxingTools desktop service, Blender add-on, network access,
or protobuf runtime.

Supported inputs:
  1. Scene `.request` JSON (from `scene_builder.py`, `offline_blend_extract.py`, or `miliastra_ugc`)
  2. Primitive `components.json` / object-list JSON (works even without Blender)
  3. `.blend` scene (via `--blend`, defaults to plugin-free embedded snapshot extraction)

Examples:
  python scripts/export_gia.py --request deliverables/scene.request --out deliverables/scene.gia
  python scripts/export_gia.py --components components.json --asset-kind prop --out prop.gia
  python scripts/export_gia.py --blend scene.blend --out scene.gia --allow-unverified-appearance --sync-transforms
  python scripts/export_gia.py --verify deliverables/scene.gia --compare deliverables/scene.request
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import struct
import subprocess
import sys
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence
from offline_gia.prefab_id import HOST_PREFAB_ID, is_prefab_id, parse_prefab_id
from output_paths import validate_outputs

# ---------------------------------------------------------------------------
# Binary container constants (Miliastra Wonderland .gia format)
# ---------------------------------------------------------------------------
HEADER_SIZE = 20
FOOTER_SIZE = 4
CONTAINER_SCHEMA = 1
HEAD_MAGIC = 0x00000326
FILE_TYPE_GIA = 3
TAIL_MAGIC = b"\x00\x00\x06\x79"
DEFAULT_GIA_VERSION = "6.7.0"
WIRE_TRANSFORM_TOLERANCE = 1e-4
ENVIRONMENT_ASSET_TYPE = 49

DEFAULT_SHELL_ID = 1402
MAX_DECORATIONS_PER_PARENT = 999
DEFAULT_HOST_NAME_PREFIX = "SceneGroup"
ASSET_KINDS = ("scene", "single", "prop", "building")
DEFAULT_PREFAB_NAME = "静态元件"
DEFAULT_ENTITY_ID_START = 1_078_400_000
DEFAULT_DECORATION_ID_START = 0x40000001  # 1_073_741_825

SHAPE_TO_PREFAB_ID: dict[str, int] = {
    "box": 10009001,
    "cube": 10009001,
    "长方体": 10009001,
    "sphere": 10009002,
    "球体": 10009002,
    "plane": 10009003,
    "平面": 10009003,
    "prism": 10009004,
    "三棱柱": 10009004,
    "pentagonal_prism": 10009005,
    "五棱柱": 10009005,
    "pyramid": 10009006,
    "triangular_pyramid": 10009006,
    "三棱锥": 10009006,
    "pentagonal_pyramid": 10009007,
    "五棱锥": 10009007,
    "cylinder": 10009008,
    "cyl": 10009008,
    "圆柱": 10009008,
    "cone": 10009009,
    "圆锥": 10009009,
    "wire_box": 10009010,
    "线框长方体": 10009010,
    "wire_cylinder": 10009011,
    "线框圆柱": 10009011,
}


# ---------------------------------------------------------------------------
# Minimal Protobuf Wire Codec (stdlib only, lossless parsing + deterministic encoding)
# ---------------------------------------------------------------------------
class WireError(ValueError):
    pass


@dataclass(frozen=True)
class WireField:
    number: int
    wire_type: int
    value: int | bytes


def _encode_varint(value: int) -> bytes:
    val = int(value)
    if val < 0:
        raise WireError(f"Negative varint not supported: {val}")
    out = bytearray()
    while val > 0x7F:
        out.append((val & 0x7F) | 0x80)
        val >>= 7
    out.append(val)
    return bytes(out)


def _decode_varint(data: bytes, offset: int = 0) -> tuple[int, int]:
    result = 0
    shift = 0
    start = offset
    n = len(data)
    while offset < n and shift < 70:
        b = data[offset]
        offset += 1
        result |= (b & 0x7F) << shift
        if not (b & 0x80):
            return result, offset
        shift += 7
    raise WireError(f"Invalid/truncated varint at offset {start}")


def _w_varint(number: int, value: int) -> bytes:
    return _encode_varint((number << 3) | 0) + _encode_varint(int(value))


def _w_f32(number: int, value: float) -> bytes:
    return _encode_varint((number << 3) | 5) + struct.pack("<f", float(value))


def _w_bytes(number: int, payload: bytes) -> bytes:
    return _encode_varint((number << 3) | 2) + _encode_varint(len(payload)) + payload


def _w_str(number: int, text: str) -> bytes:
    return _w_bytes(number, text.encode("utf-8"))


def _encode_packed_varints(values: Iterable[int]) -> bytes:
    return b"".join(_encode_varint(v) for v in values)


def _decode_packed_varints(data: bytes) -> list[int]:
    vals: list[int] = []
    off = 0
    while off < len(data):
        v, off = _decode_varint(data, off)
        vals.append(v)
    return vals


def parse_wire(data: bytes) -> list[WireField]:
    fields: list[WireField] = []
    off = 0
    n = len(data)
    while off < n:
        key, off = _decode_varint(data, off)
        number = key >> 3
        wt = key & 7
        if number <= 0:
            raise WireError(f"Illegal field number {number}")
        if wt == 0:
            val, off = _decode_varint(data, off)
            fields.append(WireField(number, wt, val))
        elif wt == 1:
            end = off + 8
            if end > n:
                raise WireError(f"Truncated fixed64 field {number}")
            fields.append(WireField(number, wt, data[off:end]))
            off = end
        elif wt == 2:
            length, off = _decode_varint(data, off)
            end = off + length
            if end > n:
                raise WireError(f"Truncated bytes field {number}")
            fields.append(WireField(number, wt, data[off:end]))
            off = end
        elif wt == 5:
            end = off + 4
            if end > n:
                raise WireError(f"Truncated fixed32 field {number}")
            fields.append(WireField(number, wt, data[off:end]))
            off = end
        else:
            raise WireError(f"Unsupported wire type {wt} on field {number}")
    return fields


def _first_varint(fields: Sequence[WireField], number: int, default: int | None = None) -> int | None:
    for f in fields:
        if f.number == number and f.wire_type == 0:
            return int(f.value)
    return default


def _first_bytes(fields: Sequence[WireField], number: int) -> bytes | None:
    for f in fields:
        if f.number == number and f.wire_type == 2:
            return bytes(f.value)
    return None


def _first_f32(fields: Sequence[WireField], number: int, default: float = 0.0) -> float:
    for f in fields:
        if f.number == number and f.wire_type == 5:
            return struct.unpack("<f", bytes(f.value))[0]
    return default


def _f32(val: float) -> float:
    return struct.unpack("<f", struct.pack("<f", float(val)))[0]


# ---------------------------------------------------------------------------
# Normalization helpers (request JSON / primitive components.json -> canonical entities)
# ---------------------------------------------------------------------------
def _parse_hex_or_rgba(color: Any) -> tuple[int, int, int, float]:
    """Return (r, g, b, opacity_percent) from hex string, [r,g,b(,a)], or dict."""
    if isinstance(color, str):
        s = color.strip().lstrip("#")
        if len(s) == 6:
            return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), 100.0
        if len(s) == 8:
            return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), round(int(s[6:8], 16) / 255.0 * 100.0, 4)
        raise ValueError(f"Unsupported hex color: {color!r}")
    if isinstance(color, (list, tuple)):
        if len(color) not in (3, 4):
            raise ValueError(f"Color list must have 3 or 4 values: {color!r}")
        nums = [float(x) for x in color]
        if max(nums[:3]) <= 1.0:
            r, g, b = (max(0, min(255, int(round(c * 255.0)))) for c in nums[:3])
            op = max(0.0, min(100.0, (nums[3] * 100.0 if nums[3] <= 1.0 else nums[3]))) if len(nums) == 4 else 100.0
        else:
            r, g, b = (max(0, min(255, int(round(c)))) for c in nums[:3])
            op = max(0.0, min(100.0, nums[3])) if len(nums) == 4 else 100.0
        return r, g, b, op
    if isinstance(color, dict):
        if "rgb" in color:
            r, g, b = (max(0, min(255, int(c))) for c in color["rgb"])
        else:
            r = max(0, min(255, int(color.get("r", 255))))
            g = max(0, min(255, int(color.get("g", 255))))
            b = max(0, min(255, int(color.get("b", 255))))
        op = float(color.get("opacity", color.get("alpha_percent", 100.0)))
        if "alpha" in color:
            op = int(color["alpha"]) / 255.0 * 100.0
        return r, g, b, max(0.0, min(100.0, op))
    return 255, 255, 255, 100.0


def _vec3_dict(raw: Any, default: tuple[float, float, float], field: str) -> dict[str, float]:
    if isinstance(raw, dict):
        unknown = set(raw) - {"x", "y", "z"}
        if unknown:
            raise ValueError(f"{field} has unknown coordinate(s): {sorted(unknown, key=str)}")
        values = [raw.get(axis, fallback) for axis, fallback in zip("xyz", default)]
    elif isinstance(raw, (list, tuple)) and len(raw) == 3:
        values = raw
    else:
        raise ValueError(f"{field} must be an x/y/z object or a list of three coordinates")
    if any(isinstance(value, bool) for value in values):
        raise ValueError(f"{field} cannot have boolean coordinates")
    try:
        coords = dict(zip("xyz", map(float, values)))
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{field} must have finite numeric coordinates") from exc
    if not all(map(math.isfinite, coords.values())):
        raise ValueError(f"{field} must have finite numeric coordinates")
    return coords


def _record(raw, field):
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError(f"{field} must be an object")
    return raw


def _flag(value, field):
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    raise ValueError(f"{field} must be boolean or 0/1")


def _single_input(item, keys, default):
    present = [key for key in keys if key in item]
    if len(present) > 1:
        raise ValueError(f"Conflicting fields: {', '.join(present)}")
    return item[present[0]] if present else default


def _normalize_appearance(raw: dict[str, Any] | None) -> dict[str, Any]:
    app = _record(raw, "appearance")
    custom_color = _flag(app.get("custom_color_enabled", False), "custom_color_enabled")
    override_color = _flag(app.get("override_decor_color", False), "override_decor_color")
    custom_mat = _flag(app.get("custom_material_enabled", False), "custom_material_enabled")
    override_mat = _flag(app.get("override_decor_material", False), "override_decor_material")
    opacity = float(app.get("opacity", 100.0))
    blend_mode = int(app.get("blend_mode", 6700))
    fill_material = int(app.get("fill_material", 0))

    if app.get("color") is not None and not ("color_rgb" in app and "color_argb" in app):
        r, g, b, op = _parse_hex_or_rgba(app["color"])
        if "opacity" not in app:
            opacity = op
        alpha = max(0, min(255, int(round(op / 100.0 * 255.0))))
        color_rgb = (r << 16) | (g << 8) | b
        color_argb = (alpha << 24) | color_rgb
    else:
        color_rgb = int(app.get("color_argb", 0xFFFFFF)) & 0xFFFFFF
        color_argb = 0xFF000000 | (int(app.get("color_rgb", color_rgb)) & 0xFFFFFF)
    color_rgb = int(app.get("color_rgb", color_rgb)) & 0xFFFFFF
    color_argb = int(app.get("color_argb", color_argb)) & 0xFFFFFFFF

    return {
        "custom_color_enabled": custom_color,
        "override_decor_color": override_color,
        "color_argb": color_argb,
        "color_rgb": color_rgb,
        "opacity": opacity,
        "blend_mode": blend_mode,
        "custom_material_enabled": custom_mat,
        "override_decor_material": override_mat,
        "fill_material": fill_material,
    }


def normalize_input_document(data: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """Normalize `.request` dict, `components.json` dict, or raw object list into canonical entity dicts."""
    warnings: list[str] = []
    if isinstance(data, dict) and "entities" in data and "components" in data:
        raise ValueError("Choose either entities or components, not both")
    if isinstance(data, dict) and isinstance(data.get("entities"), list):
        for extra in ("environments", "lights", "terrains"):
            items = data.get(extra)
            if isinstance(items, list) and items:
                warnings.append(
                    f"Input contains {len(items)} `{extra}` record(s); handling depends on the GIA backend."
                )
        raw_entities = data["entities"]
        entities: list[dict[str, Any]] = []
        for idx, ent in enumerate(raw_entities):
            if not isinstance(ent, dict):
                raise ValueError(f"Entity #{idx} must be an object")
            mixed = {"pos", "rot", "rotation_deg", "enable_collision", "enable_climb", "climb",
                     "model_visible", "static", "static_export", "out_of_range_display_mode"} & ent.keys()
            if mixed:
                raise ValueError(f"Entity #{idx} has component-only field(s): {sorted(mixed)}")
            eid = int(ent.get("entity_id", DEFAULT_ENTITY_ID_START + idx))
            pid = parse_prefab_id(ent.get("prefab_id"))
            parent_id = ent.get("gia_parent_id")
            if parent_id is not None:
                parent_id = int(parent_id)
            col = _record(ent.get("collision"), "collision")
            vis = _record(ent.get("visibility"), "visibility")
            disp = _record(ent.get("display"), "display")
            unit = _record(ent.get("unit"), "unit")
            entities.append({
                "entity_id": eid,
                "prefab_id": pid,
                "name": str(ent.get("name", f"Entity_{eid}")),
                "gia_parent_id": parent_id,
                "shell_id": int(ent.get("shell_id", DEFAULT_SHELL_ID)),
                "variant": int(ent.get("variant", 0)),
                "position": _vec3_dict(ent.get("position", {}), (0.0, 0.0, 0.0), f"Entity {eid} position"),
                "rotation": _vec3_dict(ent.get("rotation", {}), (0.0, 0.0, 0.0), f"Entity {eid} rotation"),
                "scale": _vec3_dict(ent.get("scale", {}), (1.0, 1.0, 1.0), f"Entity {eid} scale"),
                "appearance": _normalize_appearance(ent.get("appearance")),
                "collision": {
                    "is_active": _flag(col.get("is_active", True), "collision.is_active"),
                    "penetrable": _flag(col.get("penetrable", True), "collision.penetrable"),
                },
                "visibility": {"model_visible": _flag(vis.get("model_visible", True), "visibility.model_visible")},
                "display": {"display_type": int(disp.get("display_type", 0))},
                "unit": {"is_static": _flag(unit.get("is_static", True), "unit.is_static")},
            })
        return entities, warnings

    # Primitive components.json or plain list of objects
    if isinstance(data, dict) and isinstance(data.get("components"), list):
        raw_list = data["components"]
    elif isinstance(data, list):
        raw_list = data
    else:
        raise ValueError("Unsupported JSON input: expected `.request` (`entities`), `components.json` (`components`), or list of objects.")

    entities = []
    for idx, item in enumerate(raw_list):
        if not isinstance(item, dict):
            raise ValueError(f"Item #{idx} must be a JSON object")
        mixed = {"visibility", "display", "unit"} & item.keys()
        if mixed:
            raise ValueError(f"Item #{idx} has entity-only field(s): {sorted(mixed)}")
        raw_pid = _single_input(item, ("prefab_id", "template_id", "type_id", "shape", "type"), None)
        if raw_pid is None:
            raise ValueError(f"Item #{idx} missing prefab_id/template_id/shape")
        if isinstance(raw_pid, str):
            raw_pid = SHAPE_TO_PREFAB_ID.get(raw_pid.strip().lower(), raw_pid)
        pid = parse_prefab_id(raw_pid)

        eid = int(item.get("entity_id", item.get("object_id", DEFAULT_ENTITY_ID_START + idx)))
        name = str(item.get("name", item.get("id", f"Part_{idx + 1}")))
        pos = _vec3_dict(_single_input(item, ("position", "pos"), {}), (0.0, 0.0, 0.0), f"Item #{idx} position")
        rot = _vec3_dict(_single_input(item, ("rotation", "rotation_deg", "rot"), {}),
                         (0.0, 0.0, 0.0), f"Item #{idx} rotation")
        scl = _vec3_dict(item.get("scale", {}), (1.0, 1.0, 1.0), f"Item #{idx} scale")

        appearance = dict(_record(item.get("appearance"), "appearance"))
        for field in ("color_argb", "color_rgb", "opacity", "blend_mode", "custom_color_enabled"):
            if field in item:
                appearance[field] = item[field]
        color_raw = item.get("color", item.get("rgb"))
        if color_raw is not None:
            appearance["color"] = color_raw
        if color_raw is not None or "color_argb" in item or "color_rgb" in item:
            appearance.setdefault("custom_color_enabled", True)
        app = _normalize_appearance(appearance)

        entities.append({
            "entity_id": eid,
            "prefab_id": pid,
            "name": name,
            "gia_parent_id": int(item["gia_parent_id"]) if item.get("gia_parent_id") is not None else None,
            "shell_id": int(item.get("shell_id", DEFAULT_SHELL_ID)),
            "variant": int(item.get("variant", 0)),
            "position": pos,
            "rotation": rot,
            "scale": scl,
            "appearance": app,
            "collision": {
                "is_active": _flag(_single_input(item, ("enable_collision", "collision"), True), "collision"),
                "penetrable": _flag(_single_input(item, ("enable_climb", "climb"), True), "climb"),
            },
            "visibility": {"model_visible": _flag(item.get("model_visible", True), "model_visible")},
            "display": {"display_type": int(item.get("out_of_range_display_mode", 0))},
            "unit": {"is_static": _flag(_single_input(item, ("static", "static_export"), True), "static")},
        })
    return entities, warnings


# ---------------------------------------------------------------------------
# Protobuf builders for Miliastra .gia assets
# ---------------------------------------------------------------------------
def _encode_vec3(v: dict[str, float]) -> bytes:
    return _w_f32(1, v["x"]) + _w_f32(2, v["y"]) + _w_f32(3, v["z"])


def _encode_appearance_payload(app: dict[str, Any]) -> bytes:
    parts = bytearray()
    if app.get("custom_color_enabled"):
        parts += _w_varint(1, 1)
    if app.get("override_decor_color"):
        parts += _w_varint(2, 1)
    parts += _w_varint(3, int(app.get("color_argb", 0xFFFFFFFF)) & 0xFFFFFFFF)
    parts += _w_f32(4, float(app.get("opacity", 100.0)))
    parts += _w_varint(5, int(app.get("color_rgb", 0xFFFFFF)) & 0xFFFFFF)
    parts += _w_varint(6, int(app.get("blend_mode", 6700)))
    if app.get("custom_material_enabled"):
        parts += _w_varint(7, 1)
    if app.get("override_decor_material"):
        parts += _w_varint(8, 1)
    fill_mat = int(app.get("fill_material", 0))
    if app.get("custom_material_enabled") or fill_mat:
        parts += _w_varint(9, fill_mat)
    return bytes(parts)


def _encode_collision_payload(col: dict[str, Any]) -> bytes:
    parts = bytearray()
    if col.get("is_active", True):
        parts += _w_varint(1, 1)
    if col.get("penetrable", True):
        parts += _w_varint(2, 1)
    return bytes(parts)


def _encode_unit_defaults_component() -> bytes:
    # Matches component_type=7 (field 17) observed across Miliastra standalone/host entities
    f17 = (
        _w_f32(1, 1000.0)
        + _w_f32(3, 500.0)
        + _w_varint(4, 1)
        + _w_varint(5, 1)
        + _w_bytes(6, _w_varint(2, 10200002))
        + b"".join(_w_f32(n, 0.1) for n in range(8, 16))
    )
    return _w_varint(1, 7) + _w_bytes(17, f17)


def _encode_asset_meta(meta_type: int, asset_id: int) -> bytes:
    return _w_varint(2, 1) + _w_varint(3, meta_type) + _w_varint(4, asset_id)


def _encode_primary_entity_asset(ent: dict[str, Any], child_ids: Sequence[int]) -> bytes:
    eid = int(ent["entity_id"])
    pid = int(ent["prefab_id"])
    name = str(ent["name"])
    is_static = bool(ent.get("unit", {}).get("is_static", True))

    # Properties (EntityCore.field 5)
    name_payload = _w_str(1, name) + (_w_varint(2, 1) if is_static else b"")
    prop_name = _w_varint(1, 1) + _w_bytes(11, name_payload)
    prop_111 = _w_varint(1, 111) + _w_bytes(93, b"")

    # Components (EntityCore.field 6)
    tf_payload = (
        _w_bytes(1, _encode_vec3(ent["position"]))
        + _w_bytes(2, _encode_vec3(ent["rotation"]))
        + _w_bytes(3, _encode_vec3(ent["scale"]))
        + _w_varint(501, 0xFFFFFFFF)
    )
    comp_tf = _w_varint(1, 1) + _w_bytes(11, tf_payload)
    comp_col = _w_varint(1, 5) + _w_bytes(15, _encode_collision_payload(ent.get("collision") or {}))
    comp_unit = _encode_unit_defaults_component()
    vis_payload = _w_varint(1, 1) if ent.get("visibility", {}).get("model_visible", True) else b""
    comp_vis = _w_varint(1, 8) + _w_bytes(18, vis_payload)
    comp_app = _w_varint(1, 22) + _w_bytes(32, _encode_appearance_payload(ent.get("appearance") or {}))

    core_parts = bytearray()
    core_parts += _w_varint(1, eid)
    core_parts += _w_bytes(2, _w_varint(1, pid) + _w_varint(2, 1))
    core_parts += _w_varint(8, pid)
    core_parts += _w_bytes(6, comp_unit)
    core_parts += _w_bytes(5, prop_name)
    core_parts += _w_bytes(6, comp_tf)
    core_parts += _w_bytes(6, comp_col)
    core_parts += _w_bytes(6, comp_vis)
    core_parts += _w_bytes(5, prop_111)
    display_type = int(ent.get("display", {}).get("display_type", 0))
    if display_type:
        comp_disp = _w_varint(1, 20) + _w_bytes(30, _w_varint(2, display_type))
        core_parts += _w_bytes(6, comp_disp)
    core_parts += _w_bytes(6, comp_app)
    if child_ids:
        prop_refs = _w_varint(1, 40) + _w_bytes(50, _w_bytes(501, _encode_packed_varints(child_ids)))
        core_parts += _w_bytes(5, prop_refs)

    # EntityData (Asset.field 12)
    ed_parts = bytearray()
    ed_parts += _w_bytes(1, bytes(core_parts))
    ed_parts += _w_varint(2, int(ent.get("shell_id", DEFAULT_SHELL_ID)))
    variant = int(ent.get("variant", 0))
    if variant:
        ed_parts += _w_varint(3, variant)
    ed_parts += _w_varint(4, pid)

    # Asset
    asset_parts = bytearray()
    asset_parts += _w_bytes(1, _encode_asset_meta(2, eid))
    asset_parts += _w_str(3, name)
    asset_parts += _w_varint(5, 3)
    asset_parts += _w_bytes(12, bytes(ed_parts))
    for cid in child_ids:
        asset_parts += _w_bytes(2, _encode_asset_meta(14, cid))
    return bytes(asset_parts)


def _encode_decoration_asset(ent: dict[str, Any], owner_id: int) -> bytes:
    did = int(ent["entity_id"])
    pid = int(ent["prefab_id"])
    name = str(ent["name"])

    prop_name = _w_varint(1, 1) + _w_bytes(11, _w_str(1, name))
    prop_111 = _w_varint(1, 111) + _w_bytes(93, b"")
    prop_owner = _w_varint(1, 40) + _w_bytes(50, _w_varint(502, owner_id))

    tf_payload = (
        _w_bytes(1, _encode_vec3(ent["position"]))
        + _w_bytes(2, _encode_vec3(ent["rotation"]))
        + _w_bytes(3, _encode_vec3(ent["scale"]))
    )
    comp_tf = _w_varint(1, 1) + _w_bytes(11, tf_payload)
    comp_col = _w_varint(1, 5) + _w_bytes(15, _encode_collision_payload(ent.get("collision") or {}))
    vis_payload = _w_varint(1, 1) if ent.get("visibility", {}).get("model_visible", True) else b""
    comp_vis = _w_varint(1, 8) + _w_bytes(18, vis_payload)
    comp_app = _w_varint(1, 22) + _w_bytes(32, _encode_appearance_payload(ent.get("appearance") or {}))

    body_parts = bytearray()
    body_parts += _w_varint(1, did)
    body_parts += _w_varint(2, pid)
    body_parts += _w_bytes(12, b"")
    body_parts += _w_bytes(4, prop_name)
    body_parts += _w_bytes(5, comp_tf)
    body_parts += _w_bytes(5, comp_col)
    body_parts += _w_bytes(5, comp_vis)
    body_parts += _w_bytes(4, prop_111)
    display_type = int(ent.get("display", {}).get("display_type", 0))
    if display_type:
        comp_disp = _w_varint(1, 20) + _w_bytes(30, _w_varint(2, display_type))
        body_parts += _w_bytes(5, comp_disp)
    body_parts += _w_bytes(5, comp_app)
    body_parts += _w_bytes(4, prop_owner)

    wrapper = _w_bytes(1, bytes(body_parts))

    asset_parts = bytearray()
    asset_parts += _w_bytes(1, _encode_asset_meta(14, did))
    asset_parts += _w_str(3, name)
    asset_parts += _w_varint(5, 28)
    asset_parts += _w_bytes(21, wrapper)
    return bytes(asset_parts)


def pack_standalone_into_hosts(
    entities: list[dict[str, Any]],
    *,
    max_per_parent: int = MAX_DECORATIONS_PER_PARENT,
    host_name_prefix: str = DEFAULT_HOST_NAME_PREFIX,
) -> list[dict[str, Any]]:
    """Wrap standalone entities into identity 10005018 empty-model hosts (<=999 decorations/host)."""
    if not 1 <= max_per_parent <= MAX_DECORATIONS_PER_PARENT:
        raise ValueError(f"max_per_parent must be 1..{MAX_DECORATIONS_PER_PARENT}")

    # Preserve already-parented entities and their hosts; only wrap orphan standalone entities
    parent_ids_in_use = {e["gia_parent_id"] for e in entities if e.get("gia_parent_id") is not None}
    preserved: list[dict[str, Any]] = []
    standalone: list[dict[str, Any]] = []
    used_ids = {int(e["entity_id"]) for e in entities}

    for ent in entities:
        if ent.get("gia_parent_id") is not None or ent["entity_id"] in parent_ids_in_use or ent["prefab_id"] == HOST_PREFAB_ID:
            preserved.append(ent)
        else:
            standalone.append(ent)

    if not standalone:
        return list(entities)

    next_host_id = max(DEFAULT_ENTITY_ID_START, (max(used_ids) + 1) if used_ids else DEFAULT_ENTITY_ID_START)
    next_decor_id = DEFAULT_DECORATION_ID_START
    result = list(preserved)

    for grp_idx, start in enumerate(range(0, len(standalone), max_per_parent), start=1):
        chunk = standalone[start : start + max_per_parent]
        while next_host_id in used_ids:
            next_host_id += 1
        host_id = next_host_id
        used_ids.add(host_id)
        next_host_id += 1

        result.append({
            "entity_id": host_id,
            "prefab_id": HOST_PREFAB_ID,
            "name": f"{host_name_prefix}_{grp_idx:03d}·空模型",
            "gia_parent_id": None,
            "shell_id": DEFAULT_SHELL_ID,
            "variant": 0,
            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
            "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
            "scale": {"x": 1.0, "y": 1.0, "z": 1.0},
            "appearance": _normalize_appearance(None),
            "collision": {"is_active": True, "penetrable": True},
            "visibility": {"model_visible": True},
            "display": {"display_type": 0},
            "unit": {"is_static": True},
        })
        for ent in chunk:
            child = dict(ent)
            child["gia_parent_id"] = host_id
            # Ensure decoration ID is within valid uint32 range and unique
            if not (1 <= int(child["entity_id"]) <= 0xFFFFFFFF):
                while next_decor_id in used_ids:
                    next_decor_id += 1
                child["entity_id"] = next_decor_id
                used_ids.add(next_decor_id)
                next_decor_id += 1
            result.append(child)
    return result


def encode_gia_bytes(
    entities: Sequence[dict[str, Any]],
    *,
    source_name: str = "scene.gia",
    version: str = DEFAULT_GIA_VERSION,
) -> bytes:
    """Encode normalized entities (standalone and/or parent-child decorations) into `.gia` binary bytes."""
    if not entities:
        raise ValueError("Cannot export empty entity list to .gia")

    by_id: dict[int, dict[str, Any]] = {}
    for ent in entities:
        eid = int(ent["entity_id"])
        if not is_prefab_id(ent.get("prefab_id")):
            raise ValueError(f"Invalid native prefab_id for entity {eid}")
        if not (1 <= eid <= 0xFFFFFFFF):
            raise ValueError(f"entity_id out of uint32 range: {eid}")
        if eid in by_id:
            raise ValueError(f"Duplicate entity_id: {eid}")
        by_id[eid] = ent

    children_by_parent: dict[int, list[dict[str, Any]]] = {}
    primaries: list[dict[str, Any]] = []
    decorations: list[dict[str, Any]] = []
    for ent in entities:
        pid = ent.get("gia_parent_id")
        if pid is None:
            primaries.append(ent)
        else:
            pid = int(pid)
            if pid not in by_id:
                raise ValueError(f"Decoration {ent['entity_id']} references missing parent {pid}")
            if by_id[pid].get("gia_parent_id") is not None:
                raise ValueError(f"Nested decoration not supported: {ent['entity_id']} -> {pid}")
            children_by_parent.setdefault(pid, []).append(ent)
            decorations.append(ent)

    for pid, kids in children_by_parent.items():
        if len(kids) > MAX_DECORATIONS_PER_PARENT:
            raise ValueError(f"Parent {pid} has {len(kids)} decorations (max {MAX_DECORATIONS_PER_PARENT})")

    payload_parts = bytearray()
    for ent in primaries:
        kids = children_by_parent.get(int(ent["entity_id"]), [])
        child_ids = [int(k["entity_id"]) for k in kids]
        payload_parts += _w_bytes(1, _encode_primary_entity_asset(ent, child_ids))
    for dec in decorations:
        payload_parts += _w_bytes(2, _encode_decoration_asset(dec, int(dec["gia_parent_id"])))

    payload_parts += _w_str(3, source_name)
    payload_parts += _w_str(5, version)
    payload = bytes(payload_parts)

    header = struct.pack(
        ">IIIII",
        len(payload) + HEADER_SIZE,
        CONTAINER_SCHEMA,
        HEAD_MAGIC,
        FILE_TYPE_GIA,
        len(payload),
    )
    return header + payload + TAIL_MAGIC


# ---------------------------------------------------------------------------
# Pure-Python .gia decoder & round-trip verifier
# ---------------------------------------------------------------------------
def _decode_vec3(blob: bytes | None, default: float = 0.0) -> dict[str, float]:
    if not blob:
        return {"x": default, "y": default, "z": default}
    fs = parse_wire(blob)
    coords = {axis: _first_f32(fs, field, default) for field, axis in enumerate("xyz", 1)}
    if not all(map(math.isfinite, coords.values())):
        raise WireError("Non-finite transform in .gia")
    return coords


def _decode_components(comp_blobs: Sequence[bytes]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "position": {"x": 0.0, "y": 0.0, "z": 0.0},
        "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
        "scale": {"x": 1.0, "y": 1.0, "z": 1.0},
        "collision": {"is_active": False, "penetrable": False},
        "visibility": {"model_visible": False},
        "display": {"display_type": 0},
        "appearance": _normalize_appearance(None),
    }
    for blob in comp_blobs:
        cm = parse_wire(blob)
        ct = _first_varint(cm, 1)
        if ct == 1:
            tf = parse_wire(_first_bytes(cm, 11) or b"")
            out["position"] = _decode_vec3(_first_bytes(tf, 1), 0.0)
            out["rotation"] = _decode_vec3(_first_bytes(tf, 2), 0.0)
            out["scale"] = _decode_vec3(_first_bytes(tf, 3), 1.0)
        elif ct == 5:
            col = parse_wire(_first_bytes(cm, 15) or b"")
            out["collision"] = {
                "is_active": bool(_first_varint(col, 1, 0)),
                "penetrable": bool(_first_varint(col, 2, 0)),
            }
        elif ct == 8:
            vis = parse_wire(_first_bytes(cm, 18) or b"")
            out["visibility"] = {"model_visible": bool(_first_varint(vis, 1, 0))}
        elif ct == 20:
            disp = parse_wire(_first_bytes(cm, 30) or b"")
            out["display"] = {"display_type": int(_first_varint(disp, 2, 0) or 0)}
        elif ct == 22:
            ap = parse_wire(_first_bytes(cm, 32) or b"")
            out["appearance"] = {
                "custom_color_enabled": bool(_first_varint(ap, 1, 0)),
                "override_decor_color": bool(_first_varint(ap, 2, 0)),
                "color_argb": int(_first_varint(ap, 3, 0xFFFFFFFF) or 0),
                "opacity": _first_f32(ap, 4, 100.0),
                "color_rgb": int(_first_varint(ap, 5, 0xFFFFFF) or 0),
                "blend_mode": int(_first_varint(ap, 6, 6700) or 0),
                "custom_material_enabled": bool(_first_varint(ap, 7, 0)),
                "override_decor_material": bool(_first_varint(ap, 8, 0)),
                "fill_material": int(_first_varint(ap, 9, 0) or 0),
            }
    return out


def decode_gia_bytes(data: bytes) -> dict[str, Any]:
    """Decode and validate a `.gia` binary container purely in Python."""
    if len(data) < HEADER_SIZE + FOOTER_SIZE:
        raise WireError(f"File too small ({len(data)} bytes) for .gia container")
    left_size, schema, head_tag, file_type, payload_size = struct.unpack(">IIIII", data[:HEADER_SIZE])
    footer = data[-FOOTER_SIZE:]
    if head_tag != HEAD_MAGIC:
        raise WireError(f"Invalid header magic: 0x{head_tag:08X} (expected 0x{HEAD_MAGIC:08X})")
    if file_type != FILE_TYPE_GIA:
        raise WireError(f"Invalid file type: {file_type} (expected {FILE_TYPE_GIA})")
    if footer != TAIL_MAGIC:
        raise WireError(f"Invalid footer magic: {footer.hex()} (expected {TAIL_MAGIC.hex()})")
    if left_size != len(data) - FOOTER_SIZE:
        raise WireError(f"Header left_size={left_size} != file_size-4 ({len(data) - FOOTER_SIZE})")
    if HEADER_SIZE + payload_size + FOOTER_SIZE != len(data):
        raise WireError(f"Header payload_size={payload_size} mismatches file length {len(data)}")

    payload = data[HEADER_SIZE : HEADER_SIZE + payload_size]
    top = parse_wire(payload)
    source_path = (_first_bytes(top, 3) or b"").decode("utf-8", errors="replace")
    version = (_first_bytes(top, 5) or b"").decode("utf-8", errors="replace")

    entities: list[dict[str, Any]] = []
    other_assets: list[dict[str, Any]] = []
    parent_dep_links: dict[int, list[int]] = {}
    parent_ref_links: dict[int, list[int]] = {}
    has_static_template_fields = False
    prefab_ids = set()
    prefab_deps = {}
    decoration_meta = {}

    for f in top:
        if f.number not in (1, 2):
            continue
        if f.wire_type != 2:
            raise WireError("Invalid GIA asset record")
        asset = parse_wire(bytes(f.value))
        atype = _first_varint(asset, 5)
        raw_meta = _first_bytes(asset, 1) or b""
        meta = parse_wire(raw_meta)
        asset_id = _first_varint(meta, 4)
        name = (_first_bytes(asset, 3) or b"").decode("utf-8", errors="replace")
        prefab = f.number == 1 and atype == 1 and _first_bytes(asset, 11) is not None
        if not prefab and (f.number, atype) not in ((1, 3), (2, 28)):
            other_assets.append({"asset_type": atype, "asset_id": asset_id, "name": name})
            continue
        if f.number == 1:
            dep_ids = [
                int(_first_varint(parse_wire(bytes(df.value)), 4) or 0)
                for df in asset
                if df.number == 2 and df.wire_type == 2
            ]
            ed = parse_wire(_first_bytes(asset, 11 if prefab else 12) or b"")
            core = parse_wire(_first_bytes(ed, 1) or b"")
            eid = int(_first_varint(core, 1) or 0)
            if prefab:
                if (not eid or eid != asset_id or _first_varint(meta, 2) != 1 or _first_varint(meta, 3) != 1
                        or _first_bytes(asset, 12) is not None):
                    raise WireError("Invalid prefab identity or payload")
                if [field for field in core if field.number == 10] != [WireField(10, 0, 1)]:
                    raise WireError("Expected static prefab field 11.1.10 = 1")
                prefab_ids.add(eid)
                prefab_deps[eid] = [df.value for df in asset if df.number == 2 and df.wire_type == 2]
                pid = int(_first_varint(core, 2) or 0)
                shell_id, variant = DEFAULT_SHELL_ID, 0
            else:
                pid = int(_first_varint(ed, 4) or _first_varint(core, 8) or 0)
                shell_id = int(_first_varint(ed, 2, DEFAULT_SHELL_ID))
                variant = int(_first_varint(ed, 3, 0) or 0)
            if not is_prefab_id(pid):
                raise WireError(f"Invalid native prefab_id for entity {eid}")
            properties = 6 if prefab else 5

            is_static = False
            ref_ids: list[int] = []
            for pf in core:
                if pf.number == properties and pf.wire_type == 2:
                    pm = parse_wire(bytes(pf.value))
                    pt = _first_varint(pm, 1)
                    if pt == 1:
                        np = parse_wire(_first_bytes(pm, 11) or b"")
                        if prefab and _first_bytes(np, 1) != name.encode("utf-8"):
                            raise WireError("Prefab name mismatch")
                        is_static = bool(_first_varint(np, 2, 0))
                    elif pt == 40:
                        has_static_template_fields = True
                        rp = parse_wire(_first_bytes(pm, 50) or b"")
                        packed = _first_bytes(rp, 501)
                        if packed:
                            ref_ids = _decode_packed_varints(packed)

            component_blobs = [bytes(cf.value) for cf in core if cf.number == properties + 1 and cf.wire_type == 2]
            if not has_static_template_fields:
                has_static_template_fields = any(
                    _first_varint(parse_wire(blob), 1) in (4, 12) for blob in component_blobs
                )
            comps = _decode_components(component_blobs)
            if dep_ids or ref_ids:
                parent_dep_links[eid] = dep_ids
                parent_ref_links[eid] = ref_ids
            entities.append({
                "entity_id": eid,
                "prefab_id": pid,
                "name": name,
                "gia_parent_id": None,
                "shell_id": shell_id,
                "variant": variant,
                "unit": {"is_static": is_static},
                **comps,
            })
        else:
            wrapper = parse_wire(_first_bytes(asset, 21) or b"")
            body = parse_wire(_first_bytes(wrapper, 1) or b"")
            did = int(_first_varint(body, 1) or 0)
            pid = int(_first_varint(body, 2) or 0)
            if not is_prefab_id(pid):
                raise WireError(f"Invalid native prefab_id for decoration {did}")
            owner_id = None
            for pf in body:
                if pf.number == 4 and pf.wire_type == 2:
                    pm = parse_wire(bytes(pf.value))
                    if _first_varint(pm, 1) == 40:
                        op = parse_wire(_first_bytes(pm, 50) or b"")
                        owner_id = _first_varint(op, 502)
            components = [bytes(cf.value) for cf in body if cf.number == 5 and cf.wire_type == 2]
            comps = _decode_components(components)
            if owner_id in prefab_ids:
                if (_first_varint(meta, 2) != 1 or _first_varint(meta, 3) != 14 or _first_varint(meta, 4) != did
                        or _first_varint(body, 3) != 1 or _first_bytes(body, 11) is None
                        or _first_bytes(body, 12) is not None):
                    raise WireError("Invalid prefab decoration identity or ownership")
                decoration_meta[did] = raw_meta
                if not any(_first_varint(parse_wire(c), 1) == 8 for c in components):
                    comps["visibility"]["model_visible"] = True
            entities.append({
                "entity_id": did,
                "prefab_id": pid,
                "name": name,
                "gia_parent_id": owner_id,
                **comps,
            })

    for eid, deps in prefab_deps.items():
        if deps != [decoration_meta.get(i) for i in parent_ref_links.get(eid, [])]:
            raise WireError("Prefab dependency metadata or decoration owner mismatch")
    return {
        "prefab_count": len(prefab_ids),
        "container": {
            "schema": schema,
            "head_tag": f"0x{head_tag:08X}",
            "file_type": file_type,
            "payload_size": payload_size,
            "file_size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        },
        "source_path": source_path,
        "version": version,
        "entities": entities,
        "other_assets": other_assets,
        "parent_dep_links": parent_dep_links,
        "parent_ref_links": parent_ref_links,
        "has_static_template_fields": has_static_template_fields,
    }


def verify_gia_roundtrip(expected_entities: Sequence[dict[str, Any]], gia_bytes: bytes) -> dict[str, Any]:
    """Decode `gia_bytes` and verify exact 1:1 structural and numeric parity with `expected_entities`."""
    return _verify_decoded_gia(expected_entities, decode_gia_bytes(gia_bytes))


def _verify_decoded_gia(expected_entities: Sequence[dict[str, Any]], decoded: dict[str, Any]) -> dict[str, Any]:
    actual_list = decoded["entities"]
    errors: list[str] = []
    if decoded["prefab_count"] and decoded["other_assets"]:
        errors.append("Static prefab contains unexpected assets")

    if len(actual_list) != len(expected_entities):
        errors.append(f"Entity count mismatch: expected {len(expected_entities)}, got {len(actual_list)}")

    actual_by_id = {int(e["entity_id"]): e for e in actual_list}
    if len(actual_by_id) != len(actual_list):
        errors.append("Duplicate entity_id found in decoded .gia")
    if len({int(e["entity_id"]) for e in expected_entities}) != len(expected_entities):
        errors.append("Duplicate entity_id found in comparison input")

    max_pos_err = 0.0
    max_rot_err = 0.0
    max_scl_err = 0.0
    colored_count = 0
    material_count = 0

    for exp in expected_entities:
        eid = int(exp["entity_id"])
        act = actual_by_id.get(eid)
        if act is None:
            errors.append(f"Missing entity_id {eid} ({exp['name']})")
            continue
        if act["prefab_id"] != exp["prefab_id"]:
            errors.append(f"Entity {eid} prefab_id mismatch: {exp['prefab_id']} vs {act['prefab_id']}")
        if act["name"] != exp["name"]:
            errors.append(f"Entity {eid} name mismatch: {exp['name']!r} vs {act['name']!r}")
        if act.get("gia_parent_id") != exp.get("gia_parent_id"):
            errors.append(f"Entity {eid} parent mismatch: {exp.get('gia_parent_id')} vs {act.get('gia_parent_id')}")
        for field in ("collision", "visibility", "display"):
            if act[field] != exp[field]:
                errors.append(f"Entity {eid} {field} mismatch: {exp[field]} vs {act[field]}")
        # Decorations have no independent shell, variant or static setting.
        for field, default in (("shell_id", DEFAULT_SHELL_ID), ("variant", 0), ("unit", {"is_static": True})):
            actual = act.get(field, default)
            if actual != exp[field]:
                errors.append(f"Entity {eid} {field} mismatch: {exp[field]} vs {actual}")

        for field, key in (("position", "pos"), ("rotation", "rot"), ("scale", "scl")):
            err = max(abs(_f32(exp[field][ax]) - act[field][ax]) for ax in ("x", "y", "z"))
            if key == "pos":
                max_pos_err = max(max_pos_err, err)
            elif key == "rot":
                max_rot_err = max(max_rot_err, err)
            else:
                max_scl_err = max(max_scl_err, err)
            if err > WIRE_TRANSFORM_TOLERANCE:
                errors.append(f"Entity {eid} {field} error {err}")

        e_app = exp.get("appearance") or {}
        a_app = act.get("appearance") or {}
        if e_app.get("custom_color_enabled"):
            colored_count += 1
        if e_app.get("custom_material_enabled"):
            material_count += 1
        for k in (
            "custom_color_enabled",
            "override_decor_color",
            "custom_material_enabled",
            "override_decor_material",
        ):
            if bool(e_app.get(k)) != bool(a_app.get(k)):
                errors.append(f"Entity {eid} appearance.{k} mismatch: {e_app.get(k)} vs {a_app.get(k)}")
        if e_app.get("custom_color_enabled"):
            for k in ("color_argb", "color_rgb", "blend_mode"):
                if e_app.get(k) != a_app.get(k):
                    errors.append(f"Entity {eid} appearance.{k} mismatch: {e_app.get(k)} vs {a_app.get(k)}")
            if not math.isclose(_f32(e_app.get("opacity", 100.0)), a_app.get("opacity", 100.0), abs_tol=1e-3):
                errors.append(f"Entity {eid} opacity mismatch: {e_app.get('opacity')} vs {a_app.get('opacity')}")
        if e_app.get("custom_material_enabled") and e_app.get("fill_material") != a_app.get("fill_material"):
            errors.append(f"Entity {eid} appearance.fill_material mismatch: {e_app.get('fill_material')} vs {a_app.get('fill_material')}")

    # Verify parent dependency lists == Property(40) ref lists == actual child owner_ids
    actual_children: dict[int, set[int]] = {}
    for act in actual_list:
        if act.get("gia_parent_id") is not None:
            actual_children.setdefault(int(act["gia_parent_id"]), set()).add(int(act["entity_id"]))
    for pid in actual_children.keys() | decoded["parent_dep_links"].keys() | decoded["parent_ref_links"].keys():
        kids = actual_children.get(pid, set())
        deps = decoded["parent_dep_links"].get(pid, [])
        refs = decoded["parent_ref_links"].get(pid, [])
        if pid not in actual_by_id or deps != refs or len(deps) != len(kids) or set(deps) != kids:
            errors.append(f"Parent {pid} dependency/ref link mismatch (deps={len(deps)}, refs={len(refs)}, kids={len(kids)})")

    primaries = sum(1 for e in actual_list if e.get("gia_parent_id") is None)
    decorations = len(actual_list) - primaries
    return {
        "passed": len(errors) == 0,
        "entity_count": len(actual_list),
        "prefab_count": decoded["prefab_count"],
        "primary_count": primaries,
        "decoration_count": decorations,
        "colored_count": colored_count,
        "material_count": material_count,
        "max_pos_err": round(max_pos_err, 6),
        "max_rot_err": round(max_rot_err, 6),
        "max_scl_err": round(max_scl_err, 6),
        "container": decoded["container"],
        "errors": errors[:20],
    }


def verify_gia_against_input(
    expected_entities: Sequence[dict[str, Any]],
    gia_bytes: bytes,
    *,
    max_per_parent: int = MAX_DECORATIONS_PER_PARENT,
    host_name_prefix: str = DEFAULT_HOST_NAME_PREFIX,
    baseline_ids: Mapping[int, int] | None = None,
    prefab_name: str = DEFAULT_PREFAB_NAME,
) -> dict[str, Any]:
    """Check independent entities, grouped entities or one static prefab against input."""
    decoded = decode_gia_bytes(gia_bytes)
    if len({e["entity_id"] for e in expected_entities}) != len(expected_entities):
        return _verify_decoded_gia(expected_entities, decoded)
    if baseline_ids is not None:
        expected_entities = _remap_entity_ids(expected_entities, baseline_ids)
    if _is_independent_static(decoded) and decoded["has_static_template_fields"]:
        if baseline_ids is None:
            actual_keys = [(e["name"], e["prefab_id"]) for e in decoded["entities"]]
            by_name = {(e["name"], e["prefab_id"]): e for e in expected_entities}
            if len(by_name) == len(expected_entities) == len(actual_keys) and set(by_name) == set(actual_keys):
                expected_entities = [by_name[key] for key in actual_keys]
        offline_dir = str((Path(__file__).resolve().parent / "offline_gia").resolve())
        if offline_dir not in sys.path:
            sys.path.insert(0, offline_dir)
        import static_export
        return static_export.check_static_gia(gia_bytes, list(expected_entities), match_ids=baseline_ids is not None)

    direct = _verify_decoded_gia(expected_entities, decoded)
    if direct["passed"] or baseline_ids is not None:
        return direct

    dec_entities = decoded["entities"]
    dec_hosts = [e for e in dec_entities if e.get("gia_parent_id") is None and int(e["prefab_id"]) == HOST_PREFAB_ID]
    dec_decs = [e for e in dec_entities if e.get("gia_parent_id") is not None]
    if not dec_hosts or len(dec_hosts) + len(dec_decs) != len(dec_entities):
        return direct

    has_standalone = any(e.get("gia_parent_id") is None and int(e["prefab_id"]) != HOST_PREFAB_ID for e in expected_entities)
    packed = list(expected_entities)
    if decoded["prefab_count"]:
        if len(expected_entities) != len(dec_decs) or any(
            e["gia_parent_id"] is not None or e["prefab_id"] == HOST_PREFAB_ID for e in expected_entities
        ):
            return direct
        packed = _single_prefab(expected_entities, prefab_name, max_per_parent)
    elif has_standalone:
        packed = pack_standalone_into_hosts(packed, max_per_parent=max_per_parent, host_name_prefix=host_name_prefix)
    exp_hosts = [e for e in packed if e.get("gia_parent_id") is None and int(e["prefab_id"]) == HOST_PREFAB_ID]
    exp_decs = [e for e in packed if e.get("gia_parent_id") is not None]
    if len(exp_hosts) != len(dec_hosts) or len(exp_decs) != len(dec_decs):
        return direct

    id_map = {int(eh["entity_id"]): int(dh["entity_id"]) for eh, dh in zip(exp_hosts, dec_hosts)}
    if any(int(e["gia_parent_id"]) not in id_map for e in exp_decs):
        return direct
    # Grouped export writes each host's decorations together, regardless of input interleaving.
    exp_decs.sort(key=lambda e: id_map[int(e["gia_parent_id"])])
    dec_decs.sort(key=lambda e: e["gia_parent_id"])
    id_map.update((int(ed["entity_id"]), int(dd["entity_id"])) for ed, dd in zip(exp_decs, dec_decs))

    grouped_ver = _verify_decoded_gia(_remap_entity_ids(packed, id_map), decoded)
    grouped_ver["compared_input"] = True
    grouped_ver["grouped_compare_remapped"] = True
    return grouped_ver


def _remap_entity_ids(entities: Sequence[dict[str, Any]], ids: Mapping[int, int]) -> list[dict[str, Any]]:
    return [
        {**ent, "entity_id": ids[ent["entity_id"]], "gia_parent_id": ids.get(ent.get("gia_parent_id"))}
        for ent in entities
    ]


def _is_independent_static(decoded: dict[str, Any]) -> bool:
    entities = decoded["entities"]
    return bool(entities) and not decoded["prefab_count"] and not decoded["other_assets"] and not decoded["parent_dep_links"] and not decoded["parent_ref_links"] and all(
        e.get("gia_parent_id") is None and e.get("prefab_id") != HOST_PREFAB_ID and e.get("unit", {}).get("is_static")
        for e in entities
    )


def _import_offline_gia():
    offline_dir = str((Path(__file__).resolve().parent / "offline_gia").resolve())
    if offline_dir not in sys.path:
        sys.path.insert(0, offline_dir)
    import grouped_export
    import preserving_export
    return grouped_export, preserving_export


def _baseline_id_map(
    reference_entities: Sequence[dict[str, Any]], source_entities: Sequence[dict[str, Any]],
) -> dict[int, int]:
    def original_transform(entity: dict[str, Any]) -> tuple[float, ...]:
        return tuple(_f32(entity[key][axis]) for key in ("position", "rotation", "scale") for axis in "xyz")

    candidates = defaultdict(list)
    by_transform = defaultdict(list)
    source_transforms = {}
    for entity in source_entities:
        entity_id = entity["entity_id"]
        key = (entity.get("gia_parent_id"), entity["name"], entity["prefab_id"])
        transform = original_transform(entity)
        candidates[key].append(entity_id)
        by_transform[key, transform].append(entity_id)
        source_transforms[entity_id] = transform

    # Match roots before decorations so repeated names under different hosts stay distinct.
    id_map: dict[int, int] = {}
    matched: set[int] = set()
    for entity in sorted(reference_entities, key=lambda e: e.get("gia_parent_id") is not None):
        parent_id = entity.get("gia_parent_id")
        if parent_id is not None and parent_id not in id_map:
            raise ValueError(f"Missing or unsupported baseline parent for {entity['name']!r}")
        key = (id_map.get(parent_id), entity["name"], entity["prefab_id"])
        matches = candidates.get(key, [])
        if len(matches) > 1:
            transform = original_transform(entity)
            exact = by_transform.get((key, transform), [])
            matches = exact or [
                entity_id for entity_id in matches
                if all(abs(expected - actual) <= WIRE_TRANSFORM_TOLERANCE
                       for expected, actual in zip(transform, source_transforms[entity_id]))
            ]
        if not matches:
            raise ValueError(f"No matched baseline GIA asset: {entity['name']!r} (request ID {entity['entity_id']})")
        if len(matches) != 1 or matches[0] in matched:
            raise ValueError(f"Ambiguous baseline GIA identity: {entity['name']!r} (request ID {entity['entity_id']})")
        id_map[entity["entity_id"]] = matches[0]
        matched.add(matches[0])

    if len(matched) != len(source_entities):
        raise ValueError("Baseline request and GIA have different sets of scene entities")
    return id_map


def _load_preserving_baseline(source_gia: str | Path, reference: str | Path, report: str | Path, input_data: Any):
    if not isinstance(input_data, dict) or not isinstance(input_data.get("entities"), list):
        raise ValueError("--source-gia requires a full `.request` object with `entities`")
    report_doc = json.loads(Path(report).read_bytes())
    reference_bytes = Path(reference).read_bytes()
    if hashlib.sha256(reference_bytes).hexdigest() != report_doc["request_sha256"]:
        raise ValueError("Reference request hash differs from the original export report")
    source_bytes = Path(source_gia).read_bytes()
    if hashlib.sha256(source_bytes).hexdigest() != report_doc["gia_sha256"]:
        raise ValueError("Source GIA hash differs from its reference report")
    reference_doc = json.loads(reference_bytes)
    _, preserving_export = _import_offline_gia()
    preserving_export.validate_update(input_data, reference_doc)
    reference_entities, _ = normalize_input_document(reference_doc)
    decoded = decode_gia_bytes(source_bytes)
    id_map = _baseline_id_map(reference_entities, decoded["entities"])
    verification = _verify_decoded_gia(_remap_entity_ids(reference_entities, id_map), decoded)
    if not verification["passed"]:
        raise ValueError("Baseline request does not match its GIA: " + "; ".join(verification["errors"]))
    environments = reference_doc.get("environments") or []
    if not isinstance(environments, list):
        raise ValueError("Baseline request environments must be a list of records")
    if sum(asset["asset_type"] == ENVIRONMENT_ASSET_TYPE for asset in decoded["other_assets"]) != len(environments):
        raise ValueError("Baseline environment count differs between the request and GIA")
    return source_bytes, reference_entities, id_map


def _verify_comparison_environments(
    input_data: Any,
    gia_bytes: bytes,
    decoded: dict[str, Any],
    *,
    env_source: Path | None,
    env_reference: Path | None,
    baseline_report: Path | None,
) -> int:
    environments = []
    if isinstance(input_data, dict):
        for extra in ("lights", "terrains"):
            if input_data.get(extra):
                raise ValueError(f"Cannot compare `{extra}`: independent records are unsupported")
        environments = input_data.get("environments") or []
        if not isinstance(environments, list):
            raise ValueError("Cannot compare `environments`: expected a list of records")
    if not environments and not decoded["other_assets"]:
        return 0

    grouped_export, _ = _import_offline_gia()
    actual_assets = grouped_export.environment_assets(gia_bytes)
    if len(actual_assets) != len(environments):
        raise ValueError(f"Cannot compare `environments`: the GIA contains {len(actual_assets)}, "
                         f"but the input contains {len(environments)}")
    if not environments:
        return 0

    try:
        baseline_assets = grouped_export.load_environment_assets(environments, env_source, env_reference, baseline_report)
    except ValueError as exc:
        raise ValueError(f"Cannot compare `environments`: {exc}") from exc
    if [asset.value for asset in actual_assets] != [asset.value for asset in baseline_assets]:
        raise ValueError("Cannot compare `environments`: GIA records differ from the baseline GIA")
    return len(actual_assets)


def _single_prefab(entities, name, limit):
    if not 1 <= len(entities) <= limit <= MAX_DECORATIONS_PER_PARENT:
        raise ValueError("One static prefab requires 1..999 pieces within --max-per-parent")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Static prefab name must be a nonempty string")
    if any(e["gia_parent_id"] is not None or e["prefab_id"] == HOST_PREFAB_ID for e in entities):
        raise ValueError("Prefab export takes flat parts only. Use grouped for existing hosts.")
    if len({e["entity_id"] for e in entities}) != len(entities):
        raise ValueError("Duplicate source entity IDs")
    packed = pack_standalone_into_hosts(entities, max_per_parent=limit)
    packed[0]["name"] = name
    return packed


def export_request_to_gia(
    input_data: Any,
    output_path: str | Path,
    *,
    pack_decorations: bool | None = None,
    max_per_parent: int = MAX_DECORATIONS_PER_PARENT,
    host_name_prefix: str = DEFAULT_HOST_NAME_PREFIX,
    overwrite: bool = True,
    backend: str = "auto",
    asset_kind: str | None = None,
    env_source: str | Path | None = None,
    env_reference: str | Path | None = None,
    baseline_report: str | Path | None = None,
    source_gia: str | Path | None = None,
) -> dict[str, Any]:
    """Auto-select a static prefab for a declared single asset, independent entities for scenes."""
    out_p = Path(output_path).resolve()
    validate_outputs([source_gia, env_source, env_reference, baseline_report], [(output_path, (".gia",))])
    if out_p.exists() and not overwrite:
        raise FileExistsError(f"Output .gia already exists (pass overwrite=True): {out_p}")

    out_p.parent.mkdir(parents=True, exist_ok=True)
    entities, warnings = normalize_input_document(input_data)

    if source_gia is not None:
        if backend == "prefab":
            raise ValueError("Cannot combine prefab generation with --source-gia preservation")
        if not env_reference or not baseline_report:
            raise ValueError("Preserving --source-gia mode requires --reference and --baseline-report.")
        source_path = Path(source_gia).resolve()
        _, preserving_export = _import_offline_gia()
        source_bytes, reference_entities, id_map = _load_preserving_baseline(
            source_path, env_reference, baseline_report, input_data,
        )
        gia_bytes, pres_res = preserving_export.build(source_bytes, entities, reference_entities, id_map)
        pres_res["environment_count"] = len(input_data.get("environments") or [])
        mapped_entities = _remap_entity_ids(entities, id_map)
        fd, tmp_name = tempfile.mkstemp(prefix=".gia_tmp_", suffix=".gia", dir=str(out_p.parent))
        tmp_p = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as temp:
                temp.write(gia_bytes)
            verification = verify_gia_roundtrip(mapped_entities, tmp_p.read_bytes())
            if not verification["passed"]:
                raise RuntimeError(f"Preserving .gia wire verification failed: {verification['errors']}")
            os.replace(tmp_p, out_p)
        finally:
            tmp_p.unlink(missing_ok=True)
        return {
            "backend": "preserving",
            "output_path": str(out_p),
            "pack_decorations": False,
            "preserving_summary": pres_res,
            "warnings": warnings,
            "verified_tiers": ["T1_source_schema", "T2_preserving_gia_export", "T3_local_gia_wire_readback"],
            "unverified_tiers": [],
            "verification": verification,
        }

    doc_meta = input_data if isinstance(input_data, dict) else {}
    kind = asset_kind if asset_kind is not None else doc_meta.get("asset_kind", "scene")
    if kind not in ASSET_KINDS:
        raise ValueError(f"Invalid asset_kind {kind!r}, expected one of {ASSET_KINDS}")
    if backend == "auto":
        backend = "static"
        if kind != "scene":
            if len(entities) <= MAX_DECORATIONS_PER_PARENT:
                backend = "prefab"
            else:
                warnings.append("Single asset exceeds 999 parts. Exporting independent static entities.")
    if backend == "static":
        if pack_decorations:
            raise ValueError("--pack-decorations requires --backend grouped or legacy; static export has no hosts")
        if isinstance(input_data, dict):
            for extra in ("environments", "lights", "terrains"):
                if input_data.get(extra):
                    raise ValueError(f"Static export does not support `{extra}`; use a compatible preserving/grouped route")
        if env_source is not None or env_reference is not None or baseline_report is not None:
            raise ValueError("Environment/baseline inputs require the grouped or source-GIA preserving route")

        offline_dir = str((Path(__file__).resolve().parent / "offline_gia").resolve())
        if offline_dir not in sys.path:
            sys.path.insert(0, offline_dir)
        import static_export

        fd, tmp_name = tempfile.mkstemp(prefix=".gia_tmp_", suffix=".gia", dir=str(out_p.parent))
        os.close(fd)
        tmp_p = Path(tmp_name)
        try:
            tmp_p.unlink(missing_ok=True)
            static_res = static_export.build(entities, tmp_p, overwrite=True, source_name=f"generated\\{out_p.name}")
            verification = static_res["verification"]
            os.replace(tmp_p, out_p)
        finally:
            tmp_p.unlink(missing_ok=True)
        return {
            "backend": "static",
            "output_path": str(out_p),
            "pack_decorations": False,
            "id_mapping_count": len(static_res["mapping"]),
            "warnings": warnings,
            "verified_tiers": ["T1_source_schema", "T2_static_gia_binary_export", "T3_local_gia_wire_readback"],
            "unverified_tiers": [],
            "verification": verification,
        }

    if backend in ("grouped", "prefab"):
        prefab = backend == "prefab"
        if prefab:
            if pack_decorations is False or env_source or env_reference or baseline_report:
                raise ValueError("Prefab requires decoration packing and cannot use environment or baseline inputs")
            entities = _single_prefab(entities, doc_meta.get("name", DEFAULT_PREFAB_NAME), max_per_parent)
        if pack_decorations is None:
            pack_decorations = True
        grouped_export, _ = _import_offline_gia()
        has_non_host_root = any(e.get("gia_parent_id") is None and int(e["prefab_id"]) != HOST_PREFAB_ID for e in entities)
        if not prefab and (pack_decorations or has_non_host_root):
            if not pack_decorations and has_non_host_root:
                warnings.append("Standalone non-host entities were auto-wrapped into 10005018 hosts for grouped export.")
            entities = pack_standalone_into_hosts(
                entities,
                max_per_parent=max_per_parent,
                host_name_prefix=host_name_prefix,
            )

        doc: dict[str, Any] = {"entities": entities}
        if isinstance(input_data, dict):
            for extra in ("environments", "lights", "terrains"):
                if extra in input_data:
                    doc[extra] = input_data[extra]

        fd, tmp_name = tempfile.mkstemp(prefix=".gia_tmp_", suffix=".gia", dir=str(out_p.parent))
        os.close(fd)
        tmp_p = Path(tmp_name)
        try:
            tmp_p.unlink(missing_ok=True)
            mapping = grouped_export.build(
                doc,
                tmp_p,
                prefab=prefab,
                env_source=env_source,
                reference=env_reference,
                baseline_report=baseline_report,
                overwrite=True,
                source_name=f"generated\\{out_p.name}",
                quiet=True,
            )
            gia_bytes = tmp_p.read_bytes()
            id_map = {int(m["source_id"]): int(m["gia_id"]) for m in mapping}
            verification = verify_gia_roundtrip(_remap_entity_ids(entities, id_map), gia_bytes)
            if not verification["passed"] or verification["prefab_count"] != int(prefab):
                raise RuntimeError(f"{backend} .gia wire verification failed: {verification['errors']}")
            os.replace(tmp_p, out_p)
        finally:
            tmp_p.unlink(missing_ok=True)

        return {
            "backend": backend,
            "output_path": str(out_p),
            "pack_decorations": bool(pack_decorations or has_non_host_root),
            "id_mapping_count": len(mapping),
            "warnings": warnings,
            "verified_tiers": ["T1_source_schema", f"T2_{backend}_gia_binary_export", "T3_local_gia_wire_readback"],
            "unverified_tiers": [],
            "verification": verification,
        }

    if backend != "legacy":
        raise ValueError(f"Unknown GIA export backend: {backend!r} (expected auto, static, prefab, grouped or legacy)")
    if isinstance(input_data, dict):
        for extra in ("environments", "lights", "terrains"):
            if input_data.get(extra):
                raise ValueError(f"Legacy export does not support `{extra}`; use a compatible preserving/grouped route")
    if any(value is not None for value in (env_source, env_reference, baseline_report)):
        raise ValueError("Environment/baseline inputs require the grouped or source-GIA preserving route")
    for entity in entities:
        if min(entity["scale"].values()) <= 0:
            raise ValueError(f"Legacy export requires positive scale: {entity['name']!r}")
        if not 0 <= entity["appearance"]["opacity"] <= 100:
            raise ValueError(f"Opacity must be between 0 and 100: {entity['name']!r}")

    if pack_decorations is None:
        pack_decorations = True
    if pack_decorations:
        entities = pack_standalone_into_hosts(
            entities,
            max_per_parent=max_per_parent,
            host_name_prefix=host_name_prefix,
        )

    gia_bytes = encode_gia_bytes(entities, source_name=f"generated\\{out_p.name}")
    verification = verify_gia_roundtrip(entities, gia_bytes)
    if not verification["passed"]:
        raise RuntimeError(f"Local .gia wire verification failed: {verification['errors']}")
    out_p.write_bytes(gia_bytes)

    return {
        "backend": "legacy-pure-python",
        "output_path": str(out_p),
        "pack_decorations": bool(pack_decorations),
        "warnings": warnings,
        "verified_tiers": ["T1_source_schema", "T2_local_gia_binary_export", "T3_local_gia_wire_readback"],
        "unverified_tiers": [],
        "verification": verification,
    }


def _extract_request_from_blend(
    blend_path: Path,
    *,
    blender_bin: str | None = None,
    host_dir: str | None = None,
    library_dir: str | None = None,
    export_mode: str = "unlimited",
    use_plugin: bool = False,
    allow_unverified_appearance: bool = False,
    sync_transforms: bool = False,
    ignore_objects: Sequence[str] = (),
    preview_report: dict | None = None,
) -> dict[str, Any]:
    script_dir = Path(__file__).resolve().parent
    if str(script_dir) not in sys.path:
        sys.path.insert(0, str(script_dir))
    from doctor import find_blender, find_miliastra_assets

    b_bin = find_blender(blender_bin)
    if not b_bin:
        raise RuntimeError("Blender executable not found; pass --blender or export from --request JSON directly.")

    if not use_plugin:
        if not allow_unverified_appearance:
            raise ValueError(
                "Plugin-free .blend extraction reads appearance/non-object fields from the embedded scene snapshot "
                "and cannot detect unsynchronized add-on property edits. Pass --allow-unverified-appearance after "
                "reviewing that limitation."
            )
        extract_script = script_dir / "offline_gia" / "offline_blend_extract.py"
        with tempfile.TemporaryDirectory(prefix="gia_blend_req_") as td:
            tmp_req = Path(td) / "extracted.request"
            cmd = [
                b_bin,
                "--factory-startup",
                "--background",
                "--disable-autoexec",
                "--python-exit-code",
                "1",
                str(blend_path.resolve()),
                "--python",
                str(extract_script),
                "--",
                "--out",
                str(tmp_req),
                "--allow-unverified-appearance",
            ]
            if sync_transforms:
                cmd.append("--sync-transforms")
            for obj_name in ignore_objects:
                cmd.extend(["--ignore-object", obj_name])
            proc = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace", timeout=120)
            if proc.returncode != 0 or not tmp_req.is_file():
                raise RuntimeError(f"Plugin-free .blend extraction failed: {(proc.stderr or proc.stdout)[-600:]}")
            if preview_report is not None:
                for line in proc.stdout.splitlines():
                    if line.startswith("OFFLINE_EXTRACT "):
                        preview_report.update(json.loads(line.split(" ", 1)[1])["preview"])
            return json.loads(tmp_req.read_bytes())

    lib_root, detected_host = find_miliastra_assets(library_dir, host_dir)
    if not detected_host:
        raise RuntimeError("miliastra_ugc host_dir not found; use default plugin-free extraction or pass --host-dir.")

    with tempfile.TemporaryDirectory(prefix="miliastra_blend_req_") as td:
        tmp_req = Path(td) / "extracted.request"
        helper_py = Path(td) / "extract_req.py"
        helper_py.write_text(
            "\n".join([
                "import json, os, sys, bpy",
                f"sys.path.insert(0, {str(detected_host)!r})",
                f"os.environ['MILIASTRA_ASSET_LIBRARY_ROOT'] = {str(lib_root or '')!r}",
                "import miliastra_ugc",
                "if not hasattr(bpy.types.Scene, 'miliastra_ugc'):",
                "    miliastra_ugc.register()",
                f"bpy.ops.wm.open_mainfile(filepath={str(blend_path.resolve())!r}, use_scripts=False)",
                "from miliastra_ugc.scene import load_base_scene, transform_rows",
                "sys.dont_write_bytecode = True",
                f"sys.path.insert(0, {str(script_dir)!r})",
                "from scene_builder import plugin_request",
                "base = load_base_scene(bpy.context.scene)",
                "rows = transform_rows(bpy.context.scene)",
                f"doc = plugin_request(bpy.context.scene, base, rows, {export_mode!r})",
                f"with open({str(tmp_req)!r}, 'w', encoding='utf-8') as output:",
                "    json.dump(doc, output, ensure_ascii=False)",
            ]),
            encoding="utf-8",
        )
        proc = subprocess.run(
            [b_bin, "--factory-startup", "--background", "--disable-autoexec", "--python-exit-code", "1",
            "--python", str(helper_py)], capture_output=True, encoding="utf-8", errors="replace", timeout=120,
        )
        if proc.returncode != 0 or not tmp_req.is_file():
            raise RuntimeError(f"Failed to extract request from .blend: {(proc.stderr or proc.stdout)[-500:]}")
        return json.loads(tmp_req.read_bytes())


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Plugin-free .gia exporter and wire round-trip verifier.")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--request", type=Path, help="Path to scene `.request` JSON")
    src.add_argument("--components", type=Path, help="Path to primitive `components.json` or object list JSON")
    src.add_argument("--blend", type=Path, help="Path to `.blend` scene (defaults to plugin-free snapshot extraction)")
    src.add_argument("--verify", type=Path, help="Verify/inspect an existing `.gia` file (optionally against --compare)")

    ap.add_argument("--out", type=Path, help="Output `.gia` path (required unless --verify)")
    ap.add_argument("--compare", type=Path, help="Optional `.request` or `components.json` to compare when using --verify")
    ap.add_argument("--backend", choices=("auto", "static", "prefab", "grouped", "legacy"), default="auto",
                    help="auto: declared single assets with 1..999 parts use one static prefab, scenes use static")
    ap.add_argument("--asset-kind", choices=ASSET_KINDS, help="Override input asset_kind (untagged: scene)")
    ap.add_argument("--pack-decorations", dest="pack_decorations", action="store_true", default=None, help="Wrap entities in hosts (grouped or legacy backend only)")
    ap.add_argument("--no-pack-decorations", dest="pack_decorations", action="store_false", help="Do not request packing (grouped backend still requires hosts)")
    ap.add_argument("--max-per-parent", type=int, default=MAX_DECORATIONS_PER_PARENT,
                    help="Max decorations per host (1..999); repeat nondefault values with --verify --compare")
    ap.add_argument("--host-prefix", default=DEFAULT_HOST_NAME_PREFIX,
                    help="Name prefix for auto-created 10005018 hosts; repeat nondefault values with --verify --compare")
    ap.add_argument("--no-overwrite", action="store_true", help="Fail if output .gia already exists")
    ap.add_argument("--blender", help="Explicit Blender path (only for --blend)")
    ap.add_argument("--allow-unverified-appearance", action="store_true",
                    help="Use saved native data for plugin-free --blend extraction; display-mesh edits are omitted")
    ap.add_argument("--sync-transforms", action="store_true", help="Sync supported Blender object transforms into extracted snapshot")
    ap.add_argument("--ignore-object", action="append", default=[], help="Ignore named Blender-only reference object during plugin-free --blend extraction")
    ap.add_argument("--source-gia", type=Path,
                    help="Baseline `.gia` for preserving update or identity comparison (with --reference and --baseline-report)")
    ap.add_argument("--reference", type=Path, help="Matching baseline `.request` for --source-gia preserving update")
    ap.add_argument("--environment-source", type=Path, help="Matching source `.gia` for environment export or comparison")
    ap.add_argument("--environment-reference", type=Path, help="Matching `.request` for --environment-source")
    ap.add_argument("--baseline-report", type=Path, help="Matching `GIA回读.json` baseline report with SHA-256 hashes")
    ap.add_argument("--plugin-extract", action="store_true", help="Opt in to legacy miliastra_ugc add-on extraction for --blend")
    ap.add_argument("--library", help="Explicit prefab library root (only for --plugin-extract)")
    ap.add_argument("--host-dir", help="Explicit miliastra_ugc host dir (only for --plugin-extract)")
    ap.add_argument("--export-mode", choices=("classic", "unlimited"),
                    help="Add-on payload mode for --blend --plugin-extract (default: unlimited)")
    ap.add_argument("--json", action="store_true", help="Emit JSON output")
    args = ap.parse_args(argv)
    if args.export_mode and not (args.blend and args.plugin_extract):
        ap.error("--export-mode requires --blend --plugin-extract")
    if args.verify and args.source_gia and not (args.compare and args.reference and args.baseline_report):
        ap.error("--verify with --source-gia requires --compare, --reference and --baseline-report")

    if args.verify:
        raw = args.verify.read_bytes()
        try:
            decoded = decode_gia_bytes(raw)
        except WireError as exc:
            sys.exit(str(exc))
        if args.backend == "static" and not _is_independent_static(decoded):
            sys.exit("Expected independent static entities")
        if args.backend == "grouped" and (decoded["prefab_count"] or not decoded["parent_ref_links"]):
            sys.exit("Expected grouped entities with decorations")
        if args.backend == "prefab":
            roots = [e for e in decoded["entities"] if e["gia_parent_id"] is None]
            if (decoded["prefab_count"] != 1 or len(roots) != 1 or roots[0]["prefab_id"] != HOST_PREFAB_ID
                    or not roots[0]["unit"]["is_static"] or not 1 <= len(decoded["entities"]) - 1 <= MAX_DECORATIONS_PER_PARENT
                    or decoded["other_assets"]):
                sys.exit("Expected one static empty-model prefab with 1..999 decorations")
        if args.compare:
            comp_data = json.loads(args.compare.read_bytes())
            expected, warnings = normalize_input_document(comp_data)
            baseline_ids = None
            try:
                if args.source_gia:
                    _, _, baseline_ids = _load_preserving_baseline(
                        args.source_gia, args.reference, args.baseline_report, comp_data,
                    )
                environment_count = _verify_comparison_environments(
                    comp_data, raw, decoded, env_source=args.environment_source or args.source_gia,
                    env_reference=args.reference or args.environment_reference, baseline_report=args.baseline_report,
                )
            except ValueError as exc:
                sys.exit(str(exc))
            verification = verify_gia_against_input(
                expected, raw, max_per_parent=args.max_per_parent, host_name_prefix=args.host_prefix,
                baseline_ids=baseline_ids,
                prefab_name=comp_data.get("name", DEFAULT_PREFAB_NAME) if isinstance(comp_data, dict) else DEFAULT_PREFAB_NAME,
            )
            verification["environment_count"] = environment_count
            res = {"file": str(args.verify.resolve()), "warnings": warnings, "verification": verification}
        else:
            res = {
                "file": str(args.verify.resolve()),
                "container": decoded["container"],
                "version": decoded["version"],
                "source_path": decoded["source_path"],
                "entity_count": len(decoded["entities"]),
                "primary_count": sum(1 for e in decoded["entities"] if e.get("gia_parent_id") is None),
                "decoration_count": sum(1 for e in decoded["entities"] if e.get("gia_parent_id") is not None),
                "prefab_count": decoded["prefab_count"],
                "independent_static": _is_independent_static(decoded),
                "other_assets": decoded["other_assets"],
            }
        print(json.dumps(res, ensure_ascii=False, indent=2))
        if args.compare and not res["verification"]["passed"]:
            sys.exit(1)
        return

    if not args.out:
        ap.error("--out is required when exporting .gia")
    try:
        validate_outputs([args.blend, args.request, args.components], [(args.out, (".gia",))])
    except ValueError as exc:
        ap.error(str(exc))

    preview = {}
    if args.request:
        input_data = json.loads(args.request.read_bytes())
    elif args.components:
        input_data = json.loads(args.components.read_bytes())
    else:
        input_data = _extract_request_from_blend(
            args.blend,
            blender_bin=args.blender,
            host_dir=args.host_dir,
            library_dir=args.library,
            export_mode=args.export_mode or "unlimited",
            use_plugin=args.plugin_extract,
            allow_unverified_appearance=args.allow_unverified_appearance,
            sync_transforms=args.sync_transforms,
            ignore_objects=args.ignore_object,
            preview_report=preview,
        )

    env_ref = args.reference or args.environment_reference
    result = export_request_to_gia(
        input_data,
        args.out,
        pack_decorations=args.pack_decorations,
        max_per_parent=args.max_per_parent,
        host_name_prefix=args.host_prefix,
        overwrite=not args.no_overwrite,
        backend=args.backend,
        asset_kind=args.asset_kind,
        env_source=args.environment_source,
        env_reference=env_ref,
        baseline_report=args.baseline_report,
        source_gia=args.source_gia,
    )
    if args.blend and not args.plugin_extract:
        result["preview"] = preview
        if preview.get("status") != "verified":
            result["warnings"].append(
                "Preview unverified. Rebuild native displays for full comparison "
                f"(legacy={preview.get('legacy_count')}, proxies={preview.get('proxy_count')})."
            )
        result["warnings"].append(
            "Native appearance and environment use the embedded snapshot. Blender display-mesh edits and object "
            "renames in the Outliner do not export."
        )
        if args.ignore_object:
            result["warnings"].append(f"Ignored Blender-only objects: {', '.join(args.ignore_object)}")
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        v = result["verification"]
        print(
            f"EXPORT_GIA_OK [{result['backend']}] {result['output_path']} "
            f"bytes={v['container']['file_size']} entities={v['entity_count']} "
            f"(primary={v['primary_count']}, decor={v['decoration_count']}, colored={v['colored_count']}) "
            f"max_err=(pos={v['max_pos_err']}, rot={v['max_rot_err']}, scl={v['max_scl_err']}) "
            f"sha256={v['container']['sha256'][:16]}"
        )
        for w in result["warnings"]:
            print(f"  WARN: {w}")


if __name__ == "__main__":
    main()
