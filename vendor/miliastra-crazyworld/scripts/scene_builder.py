#!/usr/bin/env python3
"""Reusable native scene builder for Miliastra Wonderland (.blend + .request + .gia).

Defaults to **plugin-free mode** (`use_plugin=False`), creating Blender geometry,
embedded scene snapshots, `.request` JSON, and `.gia` binaries without
importing `miliastra_ugc` (works under `blender --factory-startup --disable-autoexec`).
Pass `use_plugin=True` only when explicit `miliastra_ugc` official-prefab mesh/RNA
compatibility is required.

See references/getting-started.md#build-a-small-scene for a runnable example.
"""
from __future__ import annotations

import json
import math
import os
import random
import sys
import uuid
from pathlib import Path
from typing import Any

# Auto-discover host & library via doctor.py if env vars are unset
_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from offline_gia.prefab_id import parse_prefab_id

_BUILDS = 0
CLASSIC_CAP = 200


def ensure_miliastra_loaded(host_dir: str | None = None, library_dir: str | None = None):
    """Discover, import, and register miliastra_ugc inside headless Blender."""
    import bpy
    from doctor import XINGGOU_CATALOG, catalog_path, find_miliastra_assets

    lib_root, detected_host = find_miliastra_assets(library_dir, host_dir)
    if lib_root and catalog_path(lib_root).name == XINGGOU_CATALOG:
        raise ValueError("XingGou requires use_plugin=False and the native measurement backend.")
    if lib_root:
        os.environ["MILIASTRA_ASSET_LIBRARY_ROOT"] = str(lib_root)
    if detected_host and str(detected_host) not in sys.path:
        sys.path.insert(0, str(detected_host))

    import miliastra_ugc
    if not hasattr(bpy.types.Scene, "miliastra_ugc") and hasattr(miliastra_ugc, "register"):
        miliastra_ugc.register()
    return miliastra_ugc, lib_root, detected_host


# Verified official primitive prefab IDs (all centered at [-0.5, +0.5] in local space)
P_BOX = 10009001      # 长方体 1x1x1
P_SPHERE = 10009002   # 球体 1x1x1
P_PLANE = 10009003    # 平面 1x1x0
P_PRISM = 10009004    # 三棱柱 0.87x0.75x1.0
P_CYL = 10009008      # 圆柱 1x1x1
P_CONE = 10009009     # 圆锥 1x1x1


def rgba_to_ints(rgba) -> tuple[int, int]:
    r = max(0, min(255, int(round(float(rgba[0]) * 255))))
    g = max(0, min(255, int(round(float(rgba[1]) * 255))))
    b = max(0, min(255, int(round(float(rgba[2]) * 255))))
    a = max(0, min(255, int(round(float(rgba[3] if len(rgba) > 3 else 1.0) * 255))))
    rgb = (r << 16) | (g << 8) | b
    argb = (a << 24) | rgb
    return rgb, argb


# ---------------------------------------------------------------------------
# Yaw helpers. GIL yaw (rotation.y) is CLOCKWISE seen from above, Blender headings are CCW from +X.
# For a local axis whose Blender heading at yaw=0 is `local_axis_deg`, pointing it at `heading_deg`
# needs   yaw = local_axis_deg - heading_deg   (never `heading + k`).
#   LOCAL_X  : long axis of boxes / wall panels / roofs                     -> 0
#   RX90_DISC: normal of a disc (cylinder/gear/porthole) placed with rx=90  -> 90
# ---------------------------------------------------------------------------
LOCAL_X = 0.0
RX90_DISC = 90.0


def heading_to_yaw(heading_deg: float, local_axis_deg: float = LOCAL_X) -> float:
    """GIL yaw (deg, -180..180) that turns a local axis toward a Blender heading (CCW from +X)."""
    return (local_axis_deg - heading_deg + 180.0) % 360.0 - 180.0


def tangent_yaw(phi_deg: float, local_axis_deg: float = LOCAL_X) -> float:
    """Yaw laying the local axis along the circle tangent at polar angle phi (CCW from +X)."""
    return heading_to_yaw(phi_deg + 90.0, local_axis_deg)


def radial_yaw(phi_deg: float, local_axis_deg: float = LOCAL_X, outward: bool = True) -> float:
    """Yaw pointing the local axis radially outward (or inward) at polar angle phi."""
    return heading_to_yaw(phi_deg if outward else phi_deg + 180.0, local_axis_deg)


# ---------------------------------------------------------------------------
# Bounds database: measured (project file) > seed (data/) > catalog (search index only).
# ---------------------------------------------------------------------------
_SEED_PATH = _SCRIPT_DIR.parent / "data" / "measured_bounds_seed.json"


def pivot_kind(lo_z: float, hi_z: float, tol: float = 0.06) -> str:
    """Classify where a prefab's local Z origin sits: bottom | top | center | offset."""
    h = hi_z - lo_z
    if abs(lo_z) <= tol:
        return "bottom"
    if abs(hi_z) <= tol:
        return "top"
    if abs(lo_z + hi_z) <= max(0.1, 0.1 * h):
        return "center"
    return "offset"


class BoundsDB:
    def __init__(self, measured_path: str | Path | None = None, library_dir: str | None = None):
        self.entries: dict[int, dict[str, Any]] = {}
        self.names = {}
        self.xinggou = False
        self._load_catalog(library_dir)
        if not self.xinggou:
            self._overlay(_SEED_PATH, "seed")
        path = measured_path or os.environ.get("MILIASTRA_BOUNDS")
        if path:
            self._overlay(Path(path), "measured")

    def _load_catalog(self, library_dir):
        try:
            from doctor import XINGGOU_CATALOG, catalog_path, find_miliastra_assets, read_prefabs

            lib_root, _host = find_miliastra_assets(library_dir, None)
            if not lib_root:
                return
            cat = catalog_path(lib_root)
            self.xinggou = cat.name == XINGGOU_CATALOG
            for e in read_prefabs(cat):
                self.names[int(e["prefab_id"])] = e.get("name", "")
                b = (e.get("display") or {}).get("bounds") or {}
                if b.get("min") and b.get("max"):
                    self.entries[int(e["prefab_id"])] = {
                        "name": e.get("name", ""), "lo": [float(v) for v in b["min"]],
                        "hi": [float(v) for v in b["max"]], "source": "catalog",
                    }
        except Exception:
            pass

    def _overlay(self, path: Path, source: str):
        if not path.is_file():
            return
        for k, v in json.loads(path.read_text(encoding="utf-8")).items():
            if v.get("lo") and v.get("hi"):
                ent = self.entries.setdefault(int(k), {"name": ""})
                ent.update(lo=[float(x) for x in v["lo"]], hi=[float(x) for x in v["hi"]], source=source)

    def info(self, pid: int) -> dict[str, Any]:
        pid = int(pid)
        if pid not in self.entries:
            raise KeyError(f"prefab {pid} has no bounds; run scripts/prefab_bounds.py --ids {pid}")
        return self.entries[pid]


class Assembly:
    """Reusable local-space component group that flattens into independent static entities."""

    def __init__(self, name: str = "assembly"):
        self.name = name
        self.items: list[dict[str, Any]] = []

    def add(
        self,
        prefab_id: int | str,
        name: str,
        x: float,
        y: float,
        z: float,
        sx: float = 1.0,
        sy: float = 1.0,
        sz: float = 1.0,
        *,
        yaw: float = 0.0,
        rx: float = 0.0,
        rz: float = 0.0,
        color=None,
        opacity: float | None = None,
        blend_mode: int | str | None = None,
        float_ok: bool = False,
        fill_material: int | None = None,
        collision: bool = True,
        climbable: bool = True,
    ) -> "Assembly":
        self.items.append({
            "prefab_id": parse_prefab_id(prefab_id),
            "name": name,
            "x": float(x), "y": float(y), "z": float(z),
            "sx": float(sx), "sy": float(sy), "sz": float(sz),
            "yaw": float(yaw), "rx": float(rx), "rz": float(rz),
            "color": color, "opacity": opacity, "blend_mode": blend_mode,
            "float_ok": bool(float_ok), "fill_material": fill_material,
            "collision": bool(collision), "climbable": bool(climbable),
        })
        return self

    def box(self, name: str, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float,
            color, *, yaw: float = 0.0, rx: float = 0.0, rz: float = 0.0, opacity: float | None = None,
            collision: bool = True, climbable: bool = True) -> "Assembly":
        return self.add(
            P_BOX, name, (x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5,
            abs(x1 - x0), abs(y1 - y0), abs(z1 - z0),
            yaw=yaw, rx=rx, rz=rz, color=color, opacity=opacity,
            collision=collision, climbable=climbable,
        )

    def cyl(self, name: str, cx: float, cy: float, z0: float, z1: float, dia: float,
            color, *, opacity: float | None = None, collision: bool = True, climbable: bool = True) -> "Assembly":
        return self.add(
            P_CYL, name, cx, cy, (z0 + z1) * 0.5, dia, dia, abs(z1 - z0),
            color=color, opacity=opacity, collision=collision, climbable=climbable,
        )

    def sphere(self, name: str, cx: float, cy: float, cz: float, dx: float, dy: float, dz: float,
               color, *, opacity: float | None = None, collision: bool = True, climbable: bool = True) -> "Assembly":
        return self.add(
            P_SPHERE, name, cx, cy, cz, dx, dy, dz,
            color=color, opacity=opacity, collision=collision, climbable=climbable,
        )


class MiliastraSceneBuilder:
    """Authoring helper converting Blender world (X, Y, Z_up) -> GIL (x=X, y=Z_up, z=Y).

    Rotation note:
      `yaw` (GIL rotation.y) rotates clockwise when viewed from +Z above (opposite of Blender +Z CCW).
      For example, on `20002143` (default quadrant -X,+Y): yaw=0 -> (-X,+Y), yaw=90 -> (+X,+Y),
      yaw=180 -> (+X,-Y), yaw=270 -> (-X,-Y).
    """

    def __init__(self, scene_name: str = "千星奇域场景", start_id: int = 10001, bounds_path: str | Path | None = None):
        self.scene_name = scene_name
        self.entities: list[dict[str, Any]] = []
        self.next_id = start_id
        self.categories: dict[str, int] = {}
        self.color_map: dict[int, list[float]] = {}
        self.appearance_map: dict[int, dict[str, Any]] = {}  # local_id -> {rgba, opacity, blend_mode}
        self.expected_float: set[int] = set()  # local_ids exempt from grounding warnings (hanging/floating by design)
        self.vistas: list[dict[str, Any]] = []  # Blender-space signature camera viewpoints written to <request>.vistas.json
        self.warnings: list[str] = []
        self.bounds_path = bounds_path
        self._bounds: BoundsDB | None = None

    @property
    def bounds(self) -> BoundsDB:
        if self._bounds is None:
            self._bounds = BoundsDB(self.bounds_path)
        return self._bounds

    def add_entity(
        self,
        cat: str,
        prefab_id: int | str,
        name: str,
        bx: float,
        by: float,
        bz: float,
        sx: float = 1.0,
        sy: float = 1.0,
        sz: float = 1.0,
        rx: float = 0.0,
        ry: float = 0.0,
        rz: float = 0.0,
        color: list[float] | tuple[float, ...] | None = None,
        opacity: float | None = None,
        blend_mode: int | str | None = None,
        float_ok: bool = False,
        fill_material: int | None = None,
        collision: bool = True,
        climbable: bool = True,
    ) -> int:
        """Queue one prefab. `opacity` is percent 0-100 (needs `color`); `float_ok` marks designed floating/hanging parts."""
        if opacity is not None:
            if color is None:
                raise ValueError("opacity requires an explicit color (custom_color_enabled)")
            if not 0.0 <= float(opacity) <= 100.0:
                raise ValueError(f"opacity must be 0..100 percent, got {opacity}")
        pid = parse_prefab_id(prefab_id)
        eid = self.next_id
        self.next_id += 1
        self.categories[cat] = self.categories.get(cat, 0) + 1
        if float_ok:
            self.expected_float.add(eid)
        ent: dict[str, Any] = {
            "local_id": eid,
            "prefab_id": pid,
            "name": name,
            "position": {"x": round(float(bx), 4), "y": round(float(bz), 4), "z": round(float(by), 4)},
            "rotation": {"x": round(float(rx), 4), "y": round(float(ry), 4), "z": round(float(rz), 4)},
            "scale": {"x": round(float(sx), 4), "y": round(float(sz), 4), "z": round(float(sy), 4)},
            "collision": {"is_active": bool(collision), "penetrable": bool(climbable)},
        }
        if color is not None or fill_material is not None:
            rgba = [round(float(c), 4) for c in (list(color if color is not None else (1, 1, 1, 1)) + [1.0])[:4]]
            rgb, argb = rgba_to_ints(rgba)
            ent["appearance"] = {
                "custom_color_enabled": color is not None,
                "override_decor_color": False,
                "color_argb": argb,
                "color_rgb": rgb,
                "color": rgba,
                "opacity": float(100.0 if opacity is None else opacity),
                "blend_mode": int(6700 if blend_mode is None else blend_mode),
                "custom_material_enabled": fill_material is not None,
                "override_decor_material": False,
                "fill_material": int(fill_material) if fill_material is not None else 0,
            }
            if color is not None:
                self.color_map[eid] = rgba
                self.appearance_map[eid] = {
                    "rgba": rgba,
                    "opacity": ent["appearance"]["opacity"],
                    "blend_mode": ent["appearance"]["blend_mode"],
                }
        self.entities.append(ent)
        return eid

    def box(
        self,
        cat: str,
        name: str,
        x0: float,
        x1: float,
        y0: float,
        y1: float,
        z0: float,
        z1: float,
        color: list[float] | tuple[float, ...],
        ry: float = 0.0,
        rx: float = 0.0,
        rz: float = 0.0,
        opacity: float | None = None,
        collision: bool = True,
        climbable: bool = True,
    ) -> int:
        cx, cy, cz = (x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5
        sx, sy, sz = abs(x1 - x0), abs(y1 - y0), abs(z1 - z0)
        return self.add_entity(cat, P_BOX, name, cx, cy, cz, sx, sy, sz, rx=rx, ry=ry, rz=rz,
                               color=color, opacity=opacity, collision=collision, climbable=climbable)

    def cyl(
        self,
        cat: str,
        name: str,
        cx: float,
        cy: float,
        z0: float,
        z1: float,
        dia: float,
        color: list[float] | tuple[float, ...],
        opacity: float | None = None,
        collision: bool = True,
        climbable: bool = True,
    ) -> int:
        return self.add_entity(cat, P_CYL, name, cx, cy, (z0 + z1) * 0.5, dia, dia, abs(z1 - z0),
                               color=color, opacity=opacity, collision=collision, climbable=climbable)

    def sphere(
        self,
        cat: str,
        name: str,
        cx: float,
        cy: float,
        cz: float,
        dx: float,
        dy: float,
        dz: float,
        color: list[float] | tuple[float, ...],
        opacity: float | None = None,
        collision: bool = True,
        climbable: bool = True,
    ) -> int:
        return self.add_entity(cat, P_SPHERE, name, cx, cy, cz, dx, dy, dz,
                               color=color, opacity=opacity, collision=collision, climbable=climbable)

    def prefab(
        self,
        cat: str,
        prefab_id: int | str,
        name: str,
        bx: float,
        by: float,
        bz: float,
        sx: float = 1.0,
        sy: float = 1.0,
        sz: float = 1.0,
        yaw: float = 0.0,
        rx: float = 0.0,
        rz: float = 0.0,
        color: list[float] | tuple[float, ...] | None = None,
        opacity: float | None = None,
        blend_mode: int | str | None = None,
        float_ok: bool = False,
        collision: bool = True,
        climbable: bool = True,
    ) -> int:
        return self.add_entity(
            cat, prefab_id, name, bx, by, bz, sx, sy, sz, rx=rx, ry=yaw, rz=rz,
            color=color, opacity=opacity, blend_mode=blend_mode, float_ok=float_ok,
            collision=collision, climbable=climbable,
        )

    def add_vista(
        self,
        name: str,
        location: tuple[float, float, float] | list[float],
        target: tuple[float, float, float] | list[float],
        *,
        lens: float = 35.0,
    ) -> dict[str, Any]:
        """Register a named signature-vista camera (Blender world coords) saved to <request>.vistas.json."""
        v = {
            "name": str(name),
            "location": [round(float(x), 3) for x in location[:3]],
            "target": [round(float(x), 3) for x in target[:3]],
            "lens": round(float(lens), 2),
        }
        self.vistas.append(v)
        return v

    # -- blockout stage (never ships: build_and_save rejects category "blockout") ----------
    def mass(self, name: str, x: float, y: float, w: float, d: float, z0: float, h: float,
             color=(0.86, 0.86, 0.86, 1.0), yaw: float = 0.0) -> int:
        """White-model volume (native box) centered on (x, y) with base at z0."""
        return self.add_entity("blockout", P_BOX, name, x, y, z0 + h * 0.5, w, d, h, ry=yaw, color=list(color))

    # -- grounded placement from measured bounds -----------------------------------------
    def size(self, pid: int) -> tuple[float, float, float]:
        i = self.bounds.info(pid)
        return tuple(i["hi"][k] - i["lo"][k] for k in range(3))  # type: ignore[return-value]

    def fit(
        self,
        cat: str,
        name: str,
        pid: int,
        x: float,
        y: float,
        z_ref: float = 0.0,
        *,
        anchor: str = "bottom",
        w: float | None = None,
        d: float | None = None,
        h: float | None = None,
        uniform_w: float | None = None,
        yaw: float = 0.0,
        color=None,
        opacity: float | None = None,
        blend_mode: int | str | None = None,
        sink: float = 0.0,
        float_ok: bool = False,
        collision: bool = True,
        climbable: bool = True,
    ) -> int:
        """Place `pid` so its TRUE measured `anchor` face (bottom|center|top) sits at world Z `z_ref`.

        Fixes pivot differences (lantern origin at top, rail origin centered, ruin column root below 0).
        w/d/h rescale to a target X/Y/Z size; `uniform_w` scales all axes so X == uniform_w.
        `sink` embeds the part into the surface (down for bottom anchor, up for top anchor).
        Supports horizontal `yaw`; for tilted pitch/roll (`rx`/`rz` != 0), use `prefab()` with explicit position.
        """
        if anchor not in ("bottom", "center", "top"):
            raise ValueError(f"anchor must be bottom|center|top, got {anchor!r}")
        i = self.bounds.info(pid)
        if i.get("source") == "catalog":
            msg = f"prefab {pid} grounded from catalog bounds (search index only); run prefab_bounds.py"
            if msg not in self.warnings:
                self.warnings.append(msg)
        bw, bd, bh = (i["hi"][k] - i["lo"][k] for k in range(3))
        sx = sy = sz = 1.0
        if uniform_w:
            sx = sy = sz = float(uniform_w) / bw if bw else 1.0
        if w:
            sx = float(w) / bw if bw else 1.0
        if d:
            sy = float(d) / bd if bd else 1.0
        if h:
            sz = float(h) / bh if bh else 1.0
        ref_local = {"bottom": i["lo"][2], "top": i["hi"][2], "center": 0.5 * (i["lo"][2] + i["hi"][2])}[anchor]
        z = z_ref - ref_local * sz + (sink if anchor == "top" else -sink if anchor == "bottom" else 0.0)
        return self.prefab(cat, pid, name, x, y, z, sx=sx, sy=sy, sz=sz, yaw=yaw, color=color,
                           opacity=opacity, blend_mode=blend_mode, float_ok=float_ok, collision=collision, climbable=climbable)

    # -- repetition helpers (yaw handled with the clockwise convention) -------------------
    def run_line(self, cat, name, pid, p0, p1, z_floor=0.0, *, local_axis_deg=LOCAL_X, yaw=0.0,
                 spacing=None, overlap=0.04, color=None, sink=0.0, skip=(), lift=0.0,
                 collision=True, climbable=True):
        """Repeat `pid` from p0 to p1; its local axis is laid along the line. `yaw` is an extra offset."""
        (x0, y0), (x1, y1) = p0, p1
        length = math.hypot(x1 - x0, y1 - y0)
        sz3 = self.size(pid)
        w = sz3[1] if round(local_axis_deg) % 180 == 90 else sz3[0]
        step = spacing if spacing else max(0.2, w * (1.0 - overlap))
        heading = math.degrees(math.atan2(y1 - y0, x1 - x0)) if length > 1e-6 else 0.0
        out = []
        for k in range(max(1, int(length // step) + 1)):
            t = (k * step + step * 0.5) / length if length > 1e-6 else 0.0
            if t > 1.0:
                break
            if k in skip:
                continue
            out.append(self.fit(cat, f"{name}{k}", pid, x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, z_floor + lift,
                                yaw=heading_to_yaw(heading, local_axis_deg) + yaw, color=color, sink=sink,
                                collision=collision, climbable=climbable))
        return out

    def arc_line(self, cat, name, pid, cx, cy, radius, z_floor, a0_deg, a1_deg, count, *,
                 facing="tangent", local_axis_deg=LOCAL_X, color=None, sink=0.0,
                 collision=True, climbable=True):
        """Place `count` copies on an arc. facing: tangent | radial_out | radial_in."""
        if facing not in ("tangent", "radial_out", "radial_in"):
            raise ValueError(f"facing must be tangent|radial_out|radial_in, got {facing!r}")
        out = []
        full_circle = math.isclose(abs(a1_deg - a0_deg), 360.0, abs_tol=1e-8)
        intervals = max(1, count if full_circle else count - 1)
        for k in range(count):
            phi = a0_deg + (a1_deg - a0_deg) * (k / intervals)
            a = math.radians(phi)
            yaw = (tangent_yaw(phi, local_axis_deg) if facing == "tangent"
                   else radial_yaw(phi, local_axis_deg, outward=(facing == "radial_out")))
            out.append(self.fit(cat, f"{name}{k}", pid, cx + radius * math.cos(a), cy + radius * math.sin(a),
                                z_floor, yaw=yaw, color=color, sink=sink,
                                collision=collision, climbable=climbable))
        return out

    def scatter(self, cat, name, pid, x0, y0, x1, y1, count, z_floor=0.0, seed=7, smin=0.8, smax=1.2,
                color=None, sink=0.05, collision=True, climbable=True):
        rng = random.Random(seed)
        out = []
        for k in range(count):
            s = rng.uniform(smin, smax)
            out.append(self.fit(cat, f"{name}{k}", pid, rng.uniform(min(x0, x1), max(x0, x1)),
                                rng.uniform(min(y0, y1), max(y0, y1)), z_floor, uniform_w=self.size(pid)[0] * s,
                                yaw=rng.uniform(-180, 180), color=color, sink=sink,
                                collision=collision, climbable=climbable))
        return out

    def scatter_avoid(
        self,
        cat: str,
        name: str,
        pid: int,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        count: int,
        z_floor: float = 0.0,
        *,
        avoid: list[tuple[float, ...]] | tuple[tuple[float, ...], ...] = (),
        min_dist: float = 0.0,
        agent_radius: float = 0.0,
        seed: int = 7,
        smin: float = 0.8,
        smax: float = 1.2,
        color=None,
        sink: float = 0.05,
        collision: bool = True,
        climbable: bool = True,
        max_attempts: int | None = None,
    ) -> list[int]:
        """Scatter `pid` while avoiding rects `(ax0, ay0, ax1, ay1)`, circles `(cx, cy, r)`, and `min_dist`.

        `agent_radius` expands every avoid zone outward so large rocks/trees do not clip into walls or roads.
        """
        rng = random.Random(seed)
        lo_x, hi_x = min(x0, x1), max(x0, x1)
        lo_y, hi_y = min(y0, y1), max(y0, y1)
        limit = max_attempts or max(200, count * 40)
        placed_pts: list[tuple[float, float]] = []
        out: list[int] = []
        base_w = self.size(pid)[0]
        pad = max(0.0, float(agent_radius))

        def blocked(px: float, py: float) -> bool:
            for zone in avoid:
                if len(zone) == 3:
                    cx, cy, rad = zone
                    r_eff = rad + pad
                    if (px - cx) ** 2 + (py - cy) ** 2 <= r_eff * r_eff:
                        return True
                elif len(zone) == 4:
                    ax0, ay0, ax1, ay1 = zone
                    if min(ax0, ax1) - pad <= px <= max(ax0, ax1) + pad and min(ay0, ay1) - pad <= py <= max(ay0, ay1) + pad:
                        return True
            if min_dist > 0.0:
                md2 = min_dist * min_dist
                if any((px - ox) ** 2 + (py - oy) ** 2 < md2 for ox, oy in placed_pts):
                    return True
            return False

        for _ in range(limit):
            if len(out) >= count:
                break
            px, py = rng.uniform(lo_x, hi_x), rng.uniform(lo_y, hi_y)
            if blocked(px, py):
                continue
            s = rng.uniform(smin, smax)
            placed_pts.append((px, py))
            out.append(self.fit(
                cat, f"{name}{len(out)}", pid, px, py, z_floor,
                uniform_w=base_w * s, yaw=rng.uniform(-180, 180),
                color=color, sink=sink, collision=collision, climbable=climbable,
            ))
        return out

    def spline_line(
        self,
        cat: str,
        name: str,
        pid: int,
        points: list[tuple[float, ...]],
        z_floor: float = 0.0,
        *,
        local_axis_deg: float = LOCAL_X,
        yaw: float = 0.0,
        spacing: float | None = None,
        overlap: float = 0.04,
        color=None,
        sink: float = 0.0,
        collision: bool = True,
        climbable: bool = True,
        samples_per_seg: int = 24,
    ) -> list[int]:
        """Lay `pid` along a smooth Catmull-Rom curve through 2D/3D control points, oriented tangent to the path."""
        if len(points) < 2:
            raise ValueError("spline_line requires at least 2 control points")
        pts = [(float(p[0]), float(p[1]), float(p[2]) if len(p) >= 3 else float(z_floor)) for p in points]
        ext = [pts[0]] + pts + [pts[-1]]
        dense: list[tuple[float, float, float]] = []
        for i in range(len(pts) - 1):
            p0, p1, p2, p3 = ext[i], ext[i + 1], ext[i + 2], ext[i + 3]
            steps = samples_per_seg if i == len(pts) - 2 else samples_per_seg
            for s_idx in range(steps + (1 if i == len(pts) - 2 else 0)):
                t = s_idx / steps
                t2, t3 = t * t, t * t * t
                xyz = tuple(
                    0.5 * ((2 * p1[c]) + (-p0[c] + p2[c]) * t + (2 * p0[c] - 5 * p1[c] + 4 * p2[c] - p3[c]) * t2
                           + (-p0[c] + 3 * p1[c] - 3 * p2[c] + p3[c]) * t3)
                    for c in range(3)
                )
                dense.append(xyz)  # type: ignore[arg-type]

        cum = [0.0]
        for a, b in zip(dense, dense[1:]):
            cum.append(cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]))
        total_len = cum[-1]
        if total_len <= 1e-6:
            return []

        sz3 = self.size(pid)
        w = sz3[1] if round(local_axis_deg) % 180 == 90 else sz3[0]
        step = spacing if spacing else max(0.2, w * (1.0 - overlap))
        n_items = max(1, int(total_len // step))
        out: list[int] = []
        seg_idx = 0
        for k in range(n_items):
            dist = (k + 0.5) * (total_len / n_items)
            while seg_idx < len(cum) - 2 and cum[seg_idx + 1] < dist:
                seg_idx += 1
            seg_len = max(1e-9, cum[seg_idx + 1] - cum[seg_idx])
            frac = (dist - cum[seg_idx]) / seg_len
            a, b = dense[seg_idx], dense[seg_idx + 1]
            px = a[0] + (b[0] - a[0]) * frac
            py = a[1] + (b[1] - a[1]) * frac
            pz = a[2] + (b[2] - a[2]) * frac
            heading = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
            out.append(self.fit(
                cat, f"{name}{k}", pid, px, py, pz,
                yaw=heading_to_yaw(heading, local_axis_deg) + yaw,
                color=color, sink=sink, collision=collision, climbable=climbable,
            ))
        return out

    def place_assembly(
        self,
        cat: str,
        prefix: str,
        assembly: Assembly,
        bx: float,
        by: float,
        bz: float = 0.0,
        *,
        yaw: float = 0.0,
        scale: float = 1.0,
        mirror_x: bool = False,
        collision: bool | None = None,
        climbable: bool | None = None,
    ) -> list[int]:
        """Instantiate an `Assembly` as flat independent static entities (no host or parenting)."""
        if scale <= 0:
            raise ValueError(f"Assembly scale must be positive, got {scale}")
        theta = math.radians(-yaw)  # GIL yaw is clockwise around +Z
        ct, st = math.cos(theta), math.sin(theta)
        out: list[int] = []
        for item in assembly.items:
            lx = (-item["x"] if mirror_x else item["x"]) * scale
            ly = item["y"] * scale
            lz = item["z"] * scale
            wx = bx + lx * ct - ly * st
            wy = by + lx * st + ly * ct
            wz = bz + lz
            local_yaw = -item["yaw"] if mirror_x else item["yaw"]
            final_yaw = ((local_yaw + yaw + 180.0) % 360.0) - 180.0
            final_rz = -item["rz"] if mirror_x else item["rz"]
            out.append(self.add_entity(
                cat, item["prefab_id"], f"{prefix}{item['name']}",
                wx, wy, wz,
                item["sx"] * scale, item["sy"] * scale, item["sz"] * scale,
                rx=item["rx"], ry=final_yaw, rz=final_rz,
                color=item["color"], opacity=item["opacity"], blend_mode=item["blend_mode"],
                float_ok=item["float_ok"], fill_material=item["fill_material"],
                collision=item["collision"] if collision is None else bool(collision),
                climbable=item["climbable"] if climbable is None else bool(climbable),
            ))
        return out


def _stamp_official_appearance(entity_ids: set[int], appearance_map: dict[int, Any]) -> int:
    """Apply authored appearance to the plugin properties and display preview."""
    import bpy
    from miliastra_ugc.display_integrity import material_fingerprint
    from miliastra_ugc.model_property_preview import apply_model_property_preview
    from miliastra_ugc.model_properties import UPDATE_LOCK_PROPERTY

    stamped = 0
    seen_materials = set()
    for obj in bpy.context.scene.objects:
        eid = obj.get("gil_entity_id")
        if eid is None or int(eid) not in entity_ids:
            continue
        # New display assets may acquire different node socket defaults in this Blender version.
        display_objects = obj.instance_collection.all_objects if obj.instance_collection else (obj,)
        for display_obj in display_objects:
            for slot in display_obj.material_slots:
                material = slot.material
                if material and material not in seen_materials and material.get("miliastra_display_material_sha256"):
                    material["miliastra_display_material_sha256"] = material_fingerprint(material)
                    seen_materials.add(material)
        spec = appearance_map.get(int(eid))
        if spec is None:
            continue
        mp = obj.miliastra_model_properties
        obj[UPDATE_LOCK_PROPERTY] = True
        try:
            mp.has_appearance = True
            mp.custom_color_enabled = spec["custom_color_enabled"]
            mp.override_decor_color = False
            mp.color = spec["color"]
            mp.opacity = float(spec["opacity"])
            mp.blend_mode = str(int(spec["blend_mode"]))
            mp.custom_material_enabled = spec["custom_material_enabled"]
            mp.override_decor_material = False
            if mp.custom_material_enabled:
                mp.fill_material = str(spec["fill_material"])
            stamped += int(mp.custom_color_enabled)
        finally:
            del obj[UPDATE_LOCK_PROPERTY]
        apply_model_property_preview(obj)
    return stamped


def _build_plugin_free_mesh(pid: int, name: str, bounds_db: BoundsDB):
    """Create a pure-Blender mesh (or None for 10005018 empty host) with zero plugin imports.

    Returns (mesh, geom_kind) where `geom_kind` is 'empty_host', 'primitive', or 'bbox_proxy'.
    Non-primitive native prefab IDs use an axis-aligned bounding-box proxy from BoundsDB,
    NOT the official prefab mesh.
    """
    import bpy
    import bmesh

    if pid == 10005018:
        return None, "empty_host"
    mesh = bpy.data.meshes.new(f"MF_{pid}_{name}")
    bm = bmesh.new()
    geom_kind = "primitive"
    try:
        if pid == P_BOX:
            bmesh.ops.create_cube(bm, size=1.0)
        elif pid == P_SPHERE:
            bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=12, radius=0.5)
        elif pid == P_PLANE:
            bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=0.5)
        elif pid == P_CYL:
            bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=24, radius1=0.5, radius2=0.5, depth=1.0)
        elif pid == P_CONE:
            bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=24, radius1=0.5, radius2=0.0, depth=1.0)
        elif pid == P_PRISM:
            v0 = bm.verts.new((-0.433, 0.25, -0.5))
            v1 = bm.verts.new((0.433, 0.25, -0.5))
            v2 = bm.verts.new((0.0, -0.5, -0.5))
            v3 = bm.verts.new((-0.433, 0.25, 0.5))
            v4 = bm.verts.new((0.433, 0.25, 0.5))
            v5 = bm.verts.new((0.0, -0.5, 0.5))
            bm.faces.new((v0, v1, v2))
            bm.faces.new((v3, v5, v4))
            bm.faces.new((v0, v3, v4, v1))
            bm.faces.new((v1, v4, v5, v2))
            bm.faces.new((v2, v5, v3, v0))
        else:
            geom_kind = "bbox_proxy"
            entry = bounds_db.entries.get(pid)
            lo = entry["lo"] if entry else [-0.5, -0.5, -0.5]
            hi = entry["hi"] if entry else [0.5, 0.5, 0.5]
            cx = (lo[0] + hi[0]) * 0.5
            cy = (lo[1] + hi[1]) * 0.5
            cz = (lo[2] + hi[2]) * 0.5
            sx = max(1e-4, hi[0] - lo[0])
            sy = max(1e-4, hi[1] - lo[1])
            sz = max(1e-4, hi[2] - lo[2])
            bmesh.ops.create_cube(bm, size=1.0)
            for v in bm.verts:
                v.co.x = v.co.x * sx + cx
                v.co.y = v.co.y * sy + cy
                v.co.z = v.co.z * sz + cz
        bm.to_mesh(mesh)
    finally:
        bm.free()
    return mesh, geom_kind


def _apply_preview_material(obj, appearance: dict[str, Any] | None, mat_cache: dict) -> bool:
    """Apply an offline Blender preview material (approximation only).

    Maps `appearance.opacity` to Principled BSDF `Alpha` purely for offline Blender preview.
    Does NOT match Yuanxing static-decoration preview (where `color_argb`'s 4th channel
    encodes color-blend strength, not transparency) or in-game `.gia` rendering, and never
    modifies the independent serialized `color_argb`, `color_rgb`, or `opacity` fields.
    """
    import bpy

    if obj.type != "MESH" or obj.data is None or not appearance:
        return False
    if appearance.get("custom_material_enabled") and int(appearance.get("fill_material", 0)) in (6710, 6711):
        from native_appearance import _fill_material
        argb = int(appearance.get("color_argb", 0xFFFFFFFF)) if appearance.get("custom_color_enabled") else 0xFFFFFFFF
        tint = tuple(((argb >> shift) & 255) / 255.0 for shift in (16, 8, 0))
        alpha = float(appearance.get("opacity", 100.0)) / 100.0
        key = ("fill", int(appearance["fill_material"]), tint, alpha)
        if key not in mat_cache:
            mat_cache[key] = _fill_material(key[1], tint, alpha)
        obj.data.materials.clear()
        obj.data.materials.append(mat_cache[key])
        return True
    if not appearance.get("custom_color_enabled"):
        return False
    rgba_list = appearance.get("color")
    if not rgba_list:
        rgb_int = int(appearance.get("color_rgb", 0xFFFFFF))
        alpha = max(0.0, min(1.0, float(appearance.get("opacity", 100.0)) / 100.0))
        rgba_key = (round(((rgb_int >> 16) & 0xFF) / 255.0, 4), round(((rgb_int >> 8) & 0xFF) / 255.0, 4),
                    round((rgb_int & 0xFF) / 255.0, 4), round(alpha, 4))
    else:
        alpha = max(0.0, min(1.0, float(appearance.get("opacity", 100.0)) / 100.0))
        rgba_key = (round(float(rgba_list[0]), 4), round(float(rgba_list[1]), 4),
                    round(float(rgba_list[2]), 4), round(alpha, 4))
    mat = mat_cache.get(rgba_key)
    if mat is None:
        mat = bpy.data.materials.new(f"MFMat_{len(mat_cache):03d}")
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get("Principled BSDF") if mat.node_tree else None
        if bsdf:
            def _lin(c: float) -> float:
                return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

            bsdf.inputs["Base Color"].default_value = (_lin(rgba_key[0]), _lin(rgba_key[1]), _lin(rgba_key[2]), 1.0)
            bsdf.inputs["Roughness"].default_value = 0.68
            if rgba_key[3] < 0.999 and "Alpha" in bsdf.inputs:
                bsdf.inputs["Alpha"].default_value = rgba_key[3]
        mat_cache[rgba_key] = mat
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    return True


def plugin_request(scene, base, rows, export_mode):
    """Rebuild the same request during creation, audit and add-on extraction."""
    from miliastra_ugc.runtime import build_gia_export_payload

    doc = json.loads(build_gia_export_payload(base, rows, export_mode=export_mode))
    kind = scene.get("crazyworld_asset_kind", "scene")
    if kind != "scene":
        doc["asset_kind"] = kind
        doc["name"] = base["name"]
    return doc


def build_and_save(
    builder: MiliastraSceneBuilder,
    *,
    blend_path: str | Path,
    request_path: str | Path,
    gia_path: str | Path | None = None,
    pack_decorations: bool | None = None,
    gia_backend: str = "auto",
    asset_kind: str = "scene",
    budget: int = 0,
    export_mode: str = "unlimited",
    host_dir: str | None = None,
    library_dir: str | None = None,
    allow_blockout: bool = False,
    strict_appearance: bool = True,
    use_plugin: bool = False,
    native_preview: bool = True,
) -> dict[str, Any]:
    """Build `.blend` + `.request` (+ optional `.gia`).

    Set asset_kind="prop", "building" or "single" for a reusable object. Up to 999 parts
    become one static empty-model prefab. Unmarked scenes retain independent entities.
    Defaults to `use_plugin=False` (Blender + embedded snapshot + `.gia`, no miliastra_ugc).
    XingGou previews use Blender's glTF importer. Native previews use local assets when available;
    missing previews fall back to bounding boxes. `native_preview=False` disables them.
    Pass `use_plugin=True` only for explicit `miliastra_ugc` RNA compatibility.
    Final deliverables must not contain
    blockout volumes (category "blockout"): pass `allow_blockout=True` for white-model only.
    The request's automatic vista and floating-exemption sidecars reflect this build.
    """
    import bpy

    from export_gia import ASSET_KINDS
    if asset_kind not in ASSET_KINDS:
        raise ValueError(f"Invalid asset_kind {asset_kind!r}")
    total = len(builder.entities)
    if budget < 0:
        raise ValueError("budget must be non-negative")
    if budget > 0 and total > budget:
        raise ValueError(f"Entity count {total} exceeds budget {budget}")
    if builder.categories.get("blockout") and not allow_blockout:
        raise ValueError(
            f"{builder.categories['blockout']} blockout entities present; replace them via fit() or pass allow_blockout=True"
        )
    if export_mode == "classic" and total > CLASSIC_CAP:
        builder.warnings.append(
            f"{total} entities exceed the classic budget ({CLASSIC_CAP}); the payload builder does not enforce it. "
            "Use export_mode='unlimited' and state it in the handoff, or trim the scene."
        )

    global _BUILDS
    if _BUILDS:
        raise RuntimeError(
            "build_and_save supports ONE build per Blender process (the plugin refuses to replace restored project "
            "entities). Run each .blend build in its own `blender --background --python ...` process."
        )
    from output_paths import validate_outputs
    blend_p = Path(blend_path).resolve()
    req_p = Path(request_path).resolve()
    expected_float_p = req_p.with_name(req_p.name + ".expected_float.json")
    vistas_p = req_p.with_name(req_p.name + ".vistas.json")
    validate_outputs([], [(blend_path, (".blend",)), (request_path, (".request", ".json")),
                          (gia_path, (".gia",)), (expected_float_p, (".json",)), (vistas_p, (".json",))])
    _BUILDS += 1
    local_to_actual: dict[int, int] = {}
    bbox_proxy_count = 0
    native_asset_count = 0
    native_color_unpreviewed = 0
    native_appearance_count = 0
    native_appearance_cache = {}

    if not use_plugin:
        native_loader = None
        native_errors = {}
        primitive_ids = {P_BOX, P_SPHERE, P_PLANE, P_CYL, P_CONE, P_PRISM, 10005018}
        native_ids = sorted({int(ent["prefab_id"]) for ent in builder.entities
                             if int(ent["prefab_id"]) not in primitive_ids})
        if native_preview and native_ids:
            from doctor import find_miliastra_assets
            library_root, _ = find_miliastra_assets(library_dir, None)
            if library_root:
                from offline_asset_preview import NativeAssetPreview
                native_loader = NativeAssetPreview(library_root)
                if native_loader.xinggou:
                    unknown = [pid for pid in native_ids if str(pid) not in native_loader.entries]
                    if unknown:
                        raise ValueError(f"No default XingGou template binding for {unknown[:8]}. "
                                         "Choose a bound model or verify these IDs in the Yuanxing library.")
                native_errors = native_loader.prepare(native_ids, strict=False)
                if native_errors:
                    details = "; ".join(f"{key}: {value}" for key, value in list(native_errors.items())[:3])
                    builder.warnings.append(f"Native preview unavailable for {len(native_errors)} prefab ID(s); bounding-box fallback: {details}")
            else:
                builder.warnings.append("Native preview library not found; non-primitive prefabs use bounding-box proxies.")
        bpy.ops.object.select_all(action="SELECT")
        bpy.ops.object.delete(use_global=False)

        from offline_gia.offline_blend_extract import entity_local_matrix

        mat_cache: dict[tuple[float, float, float, float], Any] = {}
        bounds_db = builder.bounds
        request_entities: list[dict[str, Any]] = []
        stamped = 0

        for idx, ent in enumerate(builder.entities):
            actual_eid = 1098900001 + idx
            local_to_actual[ent["local_id"]] = actual_eid
            pid = int(ent["prefab_id"])
            if native_loader is not None and str(pid) in native_loader.collections:
                obj = bpy.data.objects.new(ent["name"], None)
                native_loader.attach(obj, pid)
                geom_kind = "native_asset"
                native_asset_count += 1
            else:
                mesh, geom_kind = _build_plugin_free_mesh(pid, ent["name"], bounds_db)
                if geom_kind == "bbox_proxy":
                    bbox_proxy_count += 1
                obj = bpy.data.objects.new(ent["name"], mesh)
            bpy.context.scene.collection.objects.link(obj)

            obj.matrix_local = entity_local_matrix(ent)
            obj["gil_roundtrip_role"] = "entity_root"
            obj["gil_entity_id"] = actual_eid
            obj["gil_prefab_id"] = pid
            obj["gil_entity_name"] = ent["name"]
            obj["miliastra_geometry_kind"] = geom_kind

            app = dict(ent.get("appearance") or {
                "custom_color_enabled": False,
                "override_decor_color": False,
                "color_argb": 0xFFFFFFFF,
                "opacity": 100.0,
                "color_rgb": 0xFFFFFF,
                "blend_mode": 6700,
                "custom_material_enabled": False,
                "override_decor_material": False,
                "fill_material": 0,
            })
            if geom_kind == "native_asset":
                from native_appearance import apply_native_appearance
                unsupported = apply_native_appearance(obj, app, native_appearance_cache)
                if unsupported:
                    native_color_unpreviewed += 1
                    builder.warnings.append(f"Native preview {ent['name']}: unsupported {', '.join(unsupported)}")
                if app.get("custom_color_enabled") or app.get("custom_material_enabled"):
                    native_appearance_count += 1
            else:
                if app.get("custom_material_enabled") and int(app.get("fill_material", 0)) not in (6710, 6711):
                    builder.warnings.append(f"Preview {ent['name']}: unsupported fill_material {app.get('fill_material')}")
                if _apply_preview_material(obj, app, mat_cache):
                    stamped += 1

            request_entities.append({
                "entity_id": actual_eid,
                "prefab_id": pid,
                "name": ent["name"],
                "position": ent["position"],
                "rotation": ent["rotation"],
                "scale": ent["scale"],
                "shell_id": 1402,
                "variant": 0,
                "appearance": {k: v for k, v in app.items() if k != "color"},
                "collision": ent.get("collision") or {"is_active": True, "penetrable": True},
                "visibility": {"model_visible": True},
                "display": {"display_type": 0},
                "unit": {"is_static": True},
            })

        used_mode = export_mode
        mode_fallback = False
        parsed = {
            "name": builder.scene_name,
            "schema_version": 1,
            "export_mode": used_mode,
            "entities": request_entities,
        }
        if asset_kind != "scene":
            parsed["asset_kind"] = asset_kind
        # Blender text blocks become very slow with multi-megabyte single lines.
        header = json.dumps({k: v for k, v in parsed.items() if k != "entities"}, ensure_ascii=False, separators=(",", ":"))
        rows = (json.dumps(ent, ensure_ascii=False, separators=(",", ":")) for ent in request_entities)
        payload = (header[:-1] + ',"entities":[\n' + ',\n'.join(rows) + '\n]}').encode("utf-8")

        text_name = "miliastra_ugc_scene"
        txt = bpy.data.texts.get(text_name) or bpy.data.texts.new(text_name)
        txt.clear()
        txt.write(payload.decode("utf-8"))
        bpy.context.scene["miliastra_ugc_scene_text_name"] = text_name
        bpy.context.view_layer.update()
        from offline_gia.preview_identity import stamp_preview
        stamp_preview(bpy.context.scene)

        try:
            bpy.ops.file.pack_all()
        except Exception:
            pass

        blend_p.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=str(blend_p))
        req_p.parent.mkdir(parents=True, exist_ok=True)
        req_p.write_bytes(payload)
    else:
        ensure_miliastra_loaded(host_dir, library_dir)
        from miliastra_ugc import automation
        from miliastra_ugc.scene import load_base_scene, save_base_scene, transform_rows

        def call(method, params=None, **binding):
            resp = automation.call({
                "schema": "miliastra.automation.v1",
                "request_id": uuid.uuid4().hex,
                "method": method,
                "params": params or {},
                **binding,
            })
            if resp["status"] == "failed":
                raise RuntimeError(f"{method} failed: {resp['error']}")
            return resp

        bpy.ops.object.select_all(action="SELECT")
        bpy.ops.object.delete(use_global=False)

        scene_id = next(s["scene_id"] for s in call("scene.list")["data"]["scenes"] if s["active"])
        cur = call("scene.read", scene_id=scene_id)

        operations = [
            {
                "op": "add",
                "prefab_id": str(ent["prefab_id"]),
                "ref": f"e_{ent['local_id']}",
                "name": ent["name"],
                "position": ent["position"],
                "rotation": ent["rotation"],
                "scale": ent["scale"],
            }
            for ent in builder.entities
        ]
        # A second edit can fail the add-on's display-material checks on newly added objects.
        for ent in builder.entities:
            collision = ent["collision"]
            if not (collision["is_active"] and collision["penetrable"]):
                operations.append({
                    "op": "properties",
                    "entity_id": f"$e_{ent['local_id']}",
                    "properties": {
                        "collision": {
                            "is_active": collision["is_active"],
                            "climbable": collision["penetrable"],
                        },
                    },
                })
        res = call("scene.edit", {"operations": operations}, scene_id=scene_id, expected_revision=cur["revision"])
        refs = res["data"]["refs"]
        bpy.context.view_layer.update()

        base_scene = load_base_scene(bpy.context.scene)
        base_scene["name"] = builder.scene_name
        ent_by_id = {int(e["entity_id"]): e for e in base_scene["entities"]}
        actual_app_map: dict[int, dict[str, Any]] = {}
        for ent in builder.entities:
            actual_eid = int(refs[f"e_{ent['local_id']}"])
            local_to_actual[ent["local_id"]] = actual_eid
            if "appearance" in ent and actual_eid in ent_by_id:
                ent_by_id[actual_eid]["appearance"] = ent["appearance"]
                actual_app_map[actual_eid] = ent["appearance"]
        save_base_scene(base_scene, bpy.context.scene)
        # The add-on's payload schema doesn't carry the skill's auto-export choice.
        bpy.context.scene["crazyworld_asset_kind"] = asset_kind
        stamped = _stamp_official_appearance(set(local_to_actual.values()), actual_app_map)
        bpy.context.view_layer.update()

        try:
            bpy.ops.file.pack_all()
        except Exception:
            pass

        blend_p.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=str(blend_p))

        base_after = load_base_scene(bpy.context.scene)
        rows = transform_rows(bpy.context.scene)
        used_mode = export_mode
        mode_fallback = False
        try:
            parsed = plugin_request(bpy.context.scene, base_after, rows, used_mode)
        except Exception as exc:
            print(f"WARNING: export_mode={export_mode!r} failed ({exc}); falling back to 'unlimited'")
            used_mode = "unlimited"
            mode_fallback = True
            parsed = plugin_request(bpy.context.scene, base_after, rows, used_mode)

        req_p.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(parsed, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        req_p.write_bytes(payload)
    colored_out = sum(1 for e in parsed.get("entities", []) if (e.get("appearance") or {}).get("custom_color_enabled"))

    # Appearance readback: what the request carries must equal what the builder asked for.
    out_by_id = {int(e["entity_id"]): e for e in parsed.get("entities", [])}
    # Blender stores the add-on's opacity percentage as float32.
    opacity_tol = 4e-6 if use_plugin else 1e-6
    mismatches = []
    for ent in builder.entities:
        spec = ent.get("appearance")
        if spec is None:
            continue
        local_id = ent["local_id"]
        got = (out_by_id.get(local_to_actual.get(local_id, -1)) or {}).get("appearance") or {}
        differences = {key: {"want": expected, "got": got.get(key)}
                       for key, expected in spec.items()
                       if key not in ("color", "opacity") and got.get(key) != expected}
        if abs(float(got.get("opacity", 100.0)) - float(spec["opacity"])) > opacity_tol:
            differences["opacity"] = {"want": spec["opacity"], "got": got.get("opacity")}
        if differences:
            mismatches.append({"local_id": local_id, "fields": differences})
    semi = sum(1 for s in builder.appearance_map.values() if s["opacity"] < 100.0)
    if mismatches and strict_appearance:
        raise RuntimeError(f"appearance readback mismatch on {len(mismatches)} entities, e.g. {mismatches[:3]}")

    if builder.expected_float:
        expected_float_p.write_text(
            json.dumps({"entity_ids": sorted(local_to_actual[i] for i in builder.expected_float)}), encoding="utf-8"
        )
    else:
        expected_float_p.unlink(missing_ok=True)

    if builder.vistas:
        vistas_p.write_text(json.dumps({"vistas": builder.vistas}, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        vistas_p.unlink(missing_ok=True)

    if native_color_unpreviewed:
        builder.warnings.append(
            f"{native_color_unpreviewed} native preview instance(s) have unsupported appearance values; "
            "those values are exported but may not be shown in Blender preview."
        )
    if bbox_proxy_count:
        builder.warnings.append(
            f"{bbox_proxy_count} non-primitive prefab(s) built as bounding-box proxies (not native meshes); "
            "offline renders and geometry checks do not represent official prefab geometry or in-game .gia rendering."
        )

    summary = {
        "scene_name": builder.scene_name,
        "build_backend": "miliastra_ugc" if use_plugin else "plugin-free",
        "use_plugin": bool(use_plugin),
        "plugin_loaded": "miliastra_ugc" in sys.modules,
        "bbox_proxy_entities": bbox_proxy_count,
        "native_asset_entities": native_asset_count,
        "native_appearance_entities": native_appearance_count,
        "native_appearance_overrides_not_previewed": native_color_unpreviewed,
        "preview_alpha_approximation": (not use_plugin),
        "total_entities": total,
        "categories": builder.categories,
        "stamped_colors": stamped,
        "serialized_colored": colored_out,
        "semi_transparent": semi,
        "appearance_mismatches": len(mismatches),
        "export_mode": used_mode,
        "export_mode_requested": export_mode,
        "export_mode_fallback": mode_fallback,
        "warnings": list(builder.warnings),
        "blend_path": str(blend_p),
        "request_path": str(req_p),
        "vista_count": len(builder.vistas),
        "vistas_path": str(vistas_p) if builder.vistas else None,
    }
    if gia_path is not None:
        from export_gia import export_request_to_gia

        gia_res = export_request_to_gia(parsed, gia_path, pack_decorations=pack_decorations, backend=gia_backend)
        v = gia_res["verification"]
        summary["gia_path"] = gia_res["output_path"]
        summary["gia_backend"] = gia_res["backend"]
        summary["gia_prefab_count"] = v.get("prefab_count", 0)
        summary["gia_decoration_count"] = v["decoration_count"]
        summary["warnings"].extend(gia_res["warnings"])
        summary["gia_bytes"] = v["container"]["file_size"]
        summary["gia_sha256"] = v["container"]["sha256"]
        summary["gia_verified"] = bool(v["passed"])
        summary["gia_pack_decorations"] = bool(gia_res.get("pack_decorations", False))
    # This builder has no evidence from a subsequent audit, image review or game session.
    summary["verification"] = {
        "gia_wire_readback": {True: "passed", False: "failed", None: "not_run"}[summary.get("gia_verified")],
        "geometry_audit": "not_run",
        "visual_review": "not_run",
        "in_game": "not_run",
    }
    print("BUILD_SUMMARY=" + json.dumps(summary, ensure_ascii=False))
    return summary
