#!/usr/bin/env python3
"""Export a Miliastra 3D Blender scene (.blend) to an interactive standalone WebGL HTML preview.

Run inside headless Blender (single-line, PowerShell & Bash compatible):
  blender --background --python scripts/export_webgl_preview.py -- --blend scene.blend --request scene.request --out preview.html

Features:
  - Preserves serialized official appearance colors (`color_rgb`) when `--request` is supplied.
  - Exports evaluated geometry via Blender's built-in glTF 2.0 (GLB) exporter.
  - Embeds the model and viewer by default so the HTML opens directly over `file://`.
  - A separate GLB for development requires an explicit option.
  - Includes OrbitControls, auto-fitted bounding-box camera presets (Overview, Eye-Level, Rear, Top),
    lighting presets, grid/auto-rotate toggles, and scene metadata HUD.
"""
import argparse
import base64
import json
import math
import sys
import tempfile
from contextlib import contextmanager
from html import escape
from pathlib import Path
from urllib.parse import quote

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bl_eval import render_visible_viewport, visible_mesh_instances
from render_preview import load_custom_vistas
from output_paths import scene_inputs, validate_outputs
from native_appearance import apply_native_appearance, clone_collection_with_materials

FILL_PREVIEW_RGB = {6710: 0x81BDD9, 6711: 0x818183}


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description="Export a .blend scene to an interactive WebGL HTML preview.")
    ap.add_argument("--blend", required=True, help="Path to input .blend file")
    ap.add_argument("--request", help="Optional companion .request JSON (applies serialized appearance colors & metadata)")
    ap.add_argument("--out", required=True, help="Output HTML path (e.g., deliverables/preview.html)")
    ap.add_argument("--cameras", help="Explicit vista JSON (default: <request>.vistas.json)")
    eye = ap.add_mutually_exclusive_group()
    eye.add_argument("--eye-vista", help="Use this named Blender vista as the player preset (default: spawn if present)")
    eye.add_argument("--ground-z", type=float, help="Override auto spawn and put eye 1.55 m above this Blender Z")
    ap.add_argument("--glb-out", help="Optional path to also save the standalone .glb binary")
    ap.add_argument("--title", default="", help="Optional title displayed in the WebGL viewer HUD")
    ap.add_argument("--embed-limit-mb", type=float,
                    help="Optional development limit in MiB for sidecar output. Default: always embed.")
    ap.add_argument("--no-embed", action="store_true", help="Always write a sidecar .glb instead of base64 embedding")
    args = ap.parse_args(argv)
    if args.ground_z is not None and not math.isfinite(args.ground_z):
        ap.error("--ground-z must be finite")
    if args.eye_vista is not None and not args.eye_vista.strip():
        ap.error("--eye-vista must be nonempty")
    try:
        validate_outputs(scene_inputs(args.blend, args.request, args.cameras),
                         [(args.out, (".html", ".htm")), (args.glb_out, (".glb",))])
    except ValueError as exc:
        ap.error(str(exc))
    return args


def player_vista(args):
    """Convert a saved Blender Z-up camera to the glTF Y-up frame."""
    if args.ground_z is not None:
        return None
    name = args.eye_vista or "spawn"
    shots = [v for v in load_custom_vistas(args) if v["name"] == name]
    if len(shots) > 1 or (args.eye_vista and not shots):
        raise ValueError(f"Expected exactly one player vista {name!r}, found {len(shots)}")
    if not shots:
        return None
    shot = shots[0]

    def yup(xyz):
        return [xyz[0], xyz[2], -xyz[1]]

    return {"position": yup(shot["location"]), "target": yup(shot["target"]), "lens": shot["lens"]}


def srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def apply_request_appearance_colors(req_path: Path):
    """Apply serialized appearance.color_rgb from .request onto Blender preview instances (in-memory only)."""
    req_data = json.loads(req_path.read_bytes())
    entities = req_data.get("entities") or []
    appearance_by_eid = {int(e['entity_id']): e.get('appearance') or {} for e in entities}
    native_cache = {}
    native_appearance_count = 0
    for obj in bpy.context.scene.objects:
        eid = obj.get('gil_entity_id')
        if obj.get('miliastra_geometry_kind') == 'native_asset' and eid is not None and int(eid) in appearance_by_eid:
            unsupported = apply_native_appearance(obj, appearance_by_eid[int(eid)], native_cache)
            app = appearance_by_eid[int(eid)]
            native_appearance_count += bool(app.get('custom_color_enabled') or app.get('custom_material_enabled'))
            if unsupported:
                print(f"Native preview {obj.name}: unsupported {', '.join(unsupported)}")
    color_by_eid = {}
    fill_approximation_ids = set()
    for eid, app in appearance_by_eid.items():
        fill = int(app.get("fill_material", 0)) if app.get("custom_material_enabled") else 0
        rgb = app.get("color_rgb")
        colored = app.get("custom_color_enabled") and isinstance(rgb, int)
        if not colored:
            rgb = FILL_PREVIEW_RGB.get(fill)
        if rgb is None:
            continue
        if fill in FILL_PREVIEW_RGB:
            fill_approximation_ids.add(eid)
        alpha = max(0.0, min(1.0, float(app.get("opacity", 100.0)) / 100.0)) if colored else 1.0
        color_by_eid[eid] = tuple(round(((rgb >> shift) & 0xFF) / 255.0, 4) for shift in (16, 8, 0)) + (alpha,)

    mat_cache = {}
    col_cache = {}
    applied = 0
    fills_approximated = 0
    for obj in bpy.data.objects:
        eid = obj.get("gil_entity_id")
        if eid is None:
            continue
        rgba = color_by_eid.get(int(eid))
        if rgba is None:
            continue
        if obj.get("miliastra_geometry_kind") == "native_asset":
            continue
        mat = mat_cache.get(rgba)
        if mat is None:
            mat = bpy.data.materials.new(f"WebGLPreview_{len(mat_cache):02d}")
            if mat.node_tree is None:
                mat.use_nodes = True
            bsdf = mat.node_tree.nodes.get("Principled BSDF")
            if bsdf:
                bsdf.inputs["Base Color"].default_value = (
                    srgb_to_linear(rgba[0]),
                    srgb_to_linear(rgba[1]),
                    srgb_to_linear(rgba[2]),
                    1.0,
                )
                bsdf.inputs["Alpha"].default_value = rgba[3]
                if rgba[3] < 1.0:
                    if hasattr(mat, "surface_render_method"):
                        mat.surface_render_method = "BLENDED"
                    else:
                        mat.blend_method = "BLEND"
                bsdf.inputs["Roughness"].default_value = 0.68
            mat_cache[rgba] = mat

        if obj.type == "MESH" and obj.data is not None:
            obj.data = obj.data.copy()
            obj.data.materials.clear()
            obj.data.materials.append(mat)
        elif obj.instance_collection is not None:
            ic = obj.instance_collection
            key = (ic, rgba)
            if key not in col_cache:
                col_cache[key] = clone_collection_with_materials(ic, lambda _: mat, fallback_material=mat)
            obj.instance_collection = col_cache[key]
        else:
            continue
        applied += 1
        fills_approximated += int(eid) in fill_approximation_ids

    meta = {
        "entity_count": len(entities),
        "colored_applied": applied,
        "native_appearance_webgl_limited": native_appearance_count,
        "fill_material_webgl_approximated": fills_approximated,
        "request_name": req_data.get("name") or "",
    }
    return meta


def compute_scene_bounds():
    xs, ys, zs = [], [], []
    for inst, _ in visible_mesh_instances():
        mw = inst.matrix_world
        for corner in inst.object.bound_box:
            p = mw @ Vector(corner)
            xs.append(p.x)
            ys.append(p.y)
            zs.append(p.z)
    if not xs:
        return {"min": [0.0, 0.0, 0.0], "max": [0.0, 0.0, 0.0], "size": [0.0, 0.0, 0.0]}
    lo = [round(min(xs), 3), round(min(ys), 3), round(min(zs), 3)]
    hi = [round(max(xs), 3), round(max(ys), 3), round(max(zs), 3)]
    sz = [round(hi[i] - lo[i], 3) for i in range(3)]
    return {"min": lo, "max": hi, "size": sz}


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>__TITLE__ — Miliastra 3D WebGL Preview</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { width: 100%; height: 100%; overflow: hidden; background: #141820; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif; color: #eef2f7; }
  #canvas-wrap { width: 100%; height: 100%; position: relative; }
  #hud-top {
    position: absolute; top: 14px; left: 14px; z-index: 10;
    background: rgba(16, 21, 30, 0.78); backdrop-filter: blur(8px);
    border: 1px solid rgba(255,255,255,0.12); border-radius: 10px;
    padding: 10px 14px; max-width: 340px; pointer-events: auto;
  }
  #hud-top h1 { font-size: 15px; font-weight: 600; color: #f6e7c8; margin-bottom: 4px; }
  #hud-meta { font-size: 12px; color: #b8c4d4; line-height: 1.5; }
  #hud-controls {
    position: absolute; bottom: 16px; left: 50%; transform: translateX(-50%); z-index: 10;
    display: flex; flex-wrap: wrap; gap: 6px; justify-content: center;
    background: rgba(16, 21, 30, 0.78); backdrop-filter: blur(8px);
    border: 1px solid rgba(255,255,255,0.12); border-radius: 10px;
    padding: 8px 10px; max-width: 96vw;
  }
  button {
    background: rgba(255,255,255,0.08); color: #eef2f7; border: 1px solid rgba(255,255,255,0.14);
    border-radius: 6px; padding: 6px 10px; font-size: 12px; cursor: pointer; transition: 0.15s;
  }
  button:hover { background: rgba(232, 188, 108, 0.24); border-color: rgba(232, 188, 108, 0.55); }
  button.active { background: rgba(214, 158, 66, 0.35); border-color: #e8bc6c; color: #fff6e0; }
  #hint {
    position: absolute; top: 14px; right: 14px; z-index: 10;
    background: rgba(16, 21, 30, 0.68); border: 1px solid rgba(255,255,255,0.10);
    border-radius: 8px; padding: 8px 12px; font-size: 11px; color: #aeb9c9; line-height: 1.5;
  }
  #status {
    position: absolute; inset: 0; display: flex; align-items: center; justify-content: center;
    background: rgba(16, 21, 30, 0.86); z-index: 20; font-size: 14px; color: #f6e7c8;
    text-align: center; padding: 24px;
  }
  #status-message { margin-bottom: 8px; }
</style>
</head>
<body>
<div id="canvas-wrap">
  <div id="hud-top">
    <h1 id="scene-title">__TITLE__</h1>
    <div id="hud-meta">__META_HTML__</div>
  </div>
  <div id="hint">左键旋转 · 右键平移 · 滚轮缩放<br/>快捷键：1 鸟瞰 · 2 玩家视角 · 3 背面 · 4 俯视 · R 重置</div>
  <div id="hud-controls">
    <button data-cam="overview" class="active">鸟瞰 3/4</button>
    <button data-cam="eye">玩家视角</button>
    <button data-cam="rear">背面 3/4</button>
    <button data-cam="top">俯视</button>
    <button id="btn-light">光照：暖阳</button>
    <button id="btn-grid">网格：关</button>
    <button id="btn-spin">自动旋转：关</button>
  </div>
  <div id="status"><div>
    <p id="status-message" role="status">正在加载 3D 场景...</p>
    <label id="glb-picker" hidden>选择 .glb 文件 <input type="file" accept=".glb" /></label>
  </div></div>
</div>
<script>
/*
__VIEWER_LICENSE__
*/
__VIEWER_JS__
</script>
<script>
const THREE = MiliastraViewer;
const { OrbitControls, GLTFLoader } = THREE;
const statusEl = document.getElementById('status');
const statusMessage = document.getElementById('status-message');
const glbPicker = document.getElementById('glb-picker');
const GLB_BASE64 = "__GLB_BASE64__";
const GLB_URL = "__GLB_URL__";

const wrap = document.getElementById('canvas-wrap');

const renderer = new THREE.WebGLRenderer({ logarithmicDepthBuffer: true, antialias: true, powerPreference: 'high-performance' });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.setSize(wrap.clientWidth, wrap.clientHeight);
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.05;
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
wrap.appendChild(renderer.domElement);

const scene = new THREE.Scene();
scene.background = new THREE.Color(0xc5d8ee);

const camera = new THREE.PerspectiveCamera(42, wrap.clientWidth / wrap.clientHeight, 0.1, 500);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.dampingFactor = 0.06;
const playerVista = __PLAYER_VISTA__;
const groundZ = __GROUND_Z__;

// Lights
const hemi = new THREE.HemisphereLight(0xdcebff, 0x5c5346, 0.85);
scene.add(hemi);

const sun = new THREE.DirectionalLight(0xfff0d4, 2.4);
sun.position.set(16, 22, 18);
sun.castShadow = true;
sun.shadow.mapSize.set(2048, 2048);
sun.shadow.camera.near = 1;
sun.shadow.camera.far = 80;
const d = 18;
sun.shadow.camera.left = -d; sun.shadow.camera.right = d;
sun.shadow.camera.top = d; sun.shadow.camera.bottom = -d;
sun.shadow.bias = -0.0005;
scene.add(sun);

const fill = new THREE.DirectionalLight(0xb8d0f0, 0.55);
fill.position.set(-14, 10, -14);
scene.add(fill);

const grid = new THREE.GridHelper(30, 30, 0x667788, 0x445566);
grid.visible = false;
scene.add(grid);

let boxCenter = new THREE.Vector3(0, 2, 0);
let boxRadius = 12;
let boxSize = new THREE.Vector3(16, 7, 16);

function setCamPreset(mode) {
  document.querySelectorAll('button[data-cam]').forEach(b => b.classList.toggle('active', b.dataset.cam === mode));
  // Clear any pending damping so changing presets restores the exact saved pose.
  controls.enableDamping = false;
  controls.update();
  controls.enableDamping = true;
  controls.maxPolarAngle = mode === 'eye' ? Math.PI : Math.PI * 0.495;
  camera.fov = 42;
  const c = boxCenter;
  const halfVertical = camera.fov * Math.PI / 360;
  const halfHorizontal = Math.atan(Math.tan(halfVertical) * camera.aspect);
  const distance = boxRadius * 1.05 / Math.sin(Math.min(halfVertical, halfHorizontal));
  controls.target.copy(c);
  if (mode === 'eye' && playerVista) {
    camera.position.fromArray(playerVista.position);
    controls.target.fromArray(playerVista.target);
    // Blender camera sensor fit AUTO uses the longer dimension (36 mm).
    camera.fov = 360 / Math.PI * Math.atan(18 / (playerVista.lens * Math.max(1, camera.aspect)));
  } else if (mode === 'eye') {
    camera.position.set(c.x, (groundZ ?? (c.y - boxSize.y * 0.5)) + 1.55, c.z + distance);
  } else {
    const direction = mode === 'top' ? new THREE.Vector3(0, 1, 0.0001)
      : mode === 'rear' ? new THREE.Vector3(-1.12, 0.70, -1.15)
      : new THREE.Vector3(1.15, 0.82, 1.25);
    camera.position.copy(c).addScaledVector(direction.normalize(), distance);
  }
  camera.near = Math.min(0.05, Math.max(0.0001, boxRadius * 0.0005));
  camera.far = Math.max(distance * 8, boxRadius * 64, camera.position.distanceTo(c) + boxRadius,
                        camera.position.distanceTo(controls.target) * 2, 10);
  controls.maxDistance = camera.far * 0.8;
  camera.updateProjectionMatrix();
  controls.update();
}

const LIGHT_MODES = [
  { name: '暖阳', bg: 0xc5d8ee, sunColor: 0xfff0d4, sunInt: 2.4, hemiInt: 0.85, exp: 1.05 },
  { name: '阴天柔和', bg: 0xd5dce4, sunColor: 0xf4f7fb, sunInt: 1.35, hemiInt: 1.15, exp: 1.00 },
  { name: '暮色灯火', bg: 0x1e2738, sunColor: 0xffa66b, sunInt: 0.85, hemiInt: 0.45, exp: 0.95 },
];
let lightIdx = 0;

function applyLightMode() {
  const m = LIGHT_MODES[lightIdx];
  scene.background.setHex(m.bg);
  sun.color.setHex(m.sunColor);
  sun.intensity = m.sunInt;
  hemi.intensity = m.hemiInt;
  renderer.toneMappingExposure = m.exp;
  document.getElementById('btn-light').textContent = `光照：${m.name}`;
}

document.querySelectorAll('button[data-cam]').forEach(btn => {
  btn.addEventListener('click', () => setCamPreset(btn.dataset.cam));
});
document.getElementById('btn-light').addEventListener('click', () => {
  lightIdx = (lightIdx + 1) % LIGHT_MODES.length;
  applyLightMode();
});
document.getElementById('btn-grid').addEventListener('click', (e) => {
  grid.visible = !grid.visible;
  e.target.textContent = `网格：${grid.visible ? '开' : '关'}`;
  e.target.classList.toggle('active', grid.visible);
});
document.getElementById('btn-spin').addEventListener('click', (e) => {
  controls.autoRotate = !controls.autoRotate;
  controls.autoRotateSpeed = 1.2;
  e.target.textContent = `自动旋转：${controls.autoRotate ? '开' : '关'}`;
  e.target.classList.toggle('active', controls.autoRotate);
});

window.addEventListener('keydown', (e) => {
  if (e.key === '1' || e.key === 'r' || e.key === 'R') setCamPreset('overview');
  else if (e.key === '2') setCamPreset('eye');
  else if (e.key === '3') setCamPreset('rear');
  else if (e.key === '4') setCamPreset('top');
});

function onModelLoaded(gltf) {
  const root = gltf.scene;
  root.traverse((obj) => {
    if (obj.isMesh) {
      obj.castShadow = true;
      obj.receiveShadow = true;
    }
  });
  const box = new THREE.Box3().setFromObject(root);
  if (box.isEmpty()) {
    setCamPreset('overview');
    statusMessage.textContent = '当前预览没有可见网格';
    if (GLB_URL) glbPicker.hidden = false;
    return;
  }
  scene.add(root);
  box.getCenter(boxCenter);
  box.getSize(boxSize);
  const sphere = new THREE.Sphere();
  box.getBoundingSphere(sphere);
  boxRadius = Math.max(sphere.radius, 0.01);
  grid.position.set(boxCenter.x, box.min.y, boxCenter.z);

  setCamPreset('overview');
  statusEl.style.display = 'none';
}

function showError(err) {
  statusMessage.textContent = `WebGL 加载失败：${String(err)}`;
  if (GLB_URL) glbPicker.hidden = false;
}

const loader = new GLTFLoader();
if (GLB_BASE64) {
  try {
    const bin = atob(GLB_BASE64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    loader.parse(bytes.buffer, '', onModelLoaded, showError);
  } catch (err) {
    showError(err);
  }
} else if (GLB_URL) {
  const input = glbPicker.querySelector('input');
  input.addEventListener('change', async () => {
    const file = input.files[0];
    if (!file) return;
    input.value = '';
    glbPicker.hidden = true;
    statusMessage.textContent = '正在加载 3D 场景...';
    try {
      loader.parse(await file.arrayBuffer(), '', onModelLoaded, showError);
    } catch (err) {
      showError(err);
    }
  });
  if (location.protocol === 'file:') {
    statusMessage.textContent = `请选择 ${decodeURIComponent(GLB_URL)}`;
    glbPicker.hidden = false;
  } else {
    loader.load(GLB_URL, onModelLoaded, undefined, showError);
  }
} else {
  showError('未找到嵌入或外置 GLB 数据');
}

window.addEventListener('resize', () => {
  camera.aspect = wrap.clientWidth / wrap.clientHeight;
  if (playerVista && document.querySelector('button[data-cam="eye"].active')) {
    camera.fov = 360 / Math.PI * Math.atan(18 / (playerVista.lens * Math.max(1, camera.aspect)));
  }
  camera.updateProjectionMatrix();
  renderer.setSize(wrap.clientWidth, wrap.clientHeight);
});

function animate() {
  requestAnimationFrame(animate);
  controls.update();
  renderer.render(scene, camera);
}
animate();
</script>
</body>
</html>
"""


@contextmanager
def visible_instance_children():
    """glTF checks direct membership only when traversing an instance's subcollections."""
    roots = {obj.instance_collection for obj in bpy.data.objects
             if obj.instance_type == "COLLECTION" and obj.instance_collection and not obj.hide_viewport}
    parents = roots.union(child for root in roots for child in root.children_recursive)
    detached = []
    try:
        for parent in parents:
            for child in list(parent.children):
                if child.hide_viewport:
                    parent.children.unlink(child)
                    detached.append((parent, child))
        yield
    finally:
        for parent, child in detached:
            parent.children.link(child)


def main():
    args = parse_args()
    blend_p = Path(args.blend).resolve()
    if not blend_p.is_file():
        print(f"ERROR: .blend not found: {blend_p}", file=sys.stderr)
        sys.exit(2)

    player = player_vista(args)
    out_html = Path(args.out).resolve()
    out_html.parent.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.open_mainfile(filepath=str(blend_p))

    meta = {
        "entity_count": None, "colored_applied": 0, "native_appearance_webgl_limited": 0,
        "fill_material_webgl_approximated": 0, "request_name": "",
    }
    if args.request:
        req_p = Path(args.request).resolve()
        if not req_p.is_file():
            print(f"ERROR: .request not found: {req_p}", file=sys.stderr)
            sys.exit(2)
        meta = apply_request_appearance_colors(req_p)

    with render_visible_viewport(), visible_instance_children(), tempfile.TemporaryDirectory() as td:
        bounds = compute_scene_bounds()
        tmp_glb = Path(td) / "scene.glb"
        bpy.ops.export_scene.gltf(
            filepath=str(tmp_glb),
            export_format="GLB",
            export_yup=True,
            export_apply=True,
            export_materials="EXPORT",
            export_texcoords=True,
            export_normals=True,
            use_active_scene=True,
            use_visible=True,
            use_renderable=True,
            export_cameras=False,
            export_lights=False,
        )
        glb_bytes = tmp_glb.read_bytes()

    glb_mb = len(glb_bytes) / (1024 * 1024)
    embed = not args.no_embed and (args.embed_limit_mb is None or glb_mb <= args.embed_limit_mb)
    sidecar = out_html.with_suffix(".glb")
    if not embed:
        validate_outputs(scene_inputs(args.blend, args.request, args.cameras, out_html, args.glb_out),
                         [(sidecar, (".glb",))])
    if args.glb_out:
        glb_dest = Path(args.glb_out).resolve()
        glb_dest.parent.mkdir(parents=True, exist_ok=True)
        glb_dest.write_bytes(glb_bytes)
        print(f"GLB_WRITTEN={glb_dest} ({glb_mb:.2f} MB)")

    if embed:
        glb_b64 = base64.b64encode(glb_bytes).decode("ascii")
        glb_url = ""
    else:
        sidecar.write_bytes(glb_bytes)
        glb_b64 = ""
        glb_url = quote(sidecar.name)
        print(f"SIDECAR_GLB_WRITTEN={sidecar} ({glb_mb:.2f} MiB)")

    title = args.title or meta["request_name"] or blend_p.stem
    sz = bounds["size"]
    meta_lines = [f"尺寸：{sz[0]:.1f} × {sz[1]:.1f} × {sz[2]:.1f} m"]
    if meta["entity_count"] is not None:
        meta_lines.append(f"实体数：{meta['entity_count']} 件")
    if meta["native_appearance_webgl_limited"]:
        meta_lines.append("原生素材颜色与材质可能无法完整显示，请以 Blender 预览为准")
    if meta["fill_material_webgl_approximated"]:
        meta_lines.append("程序填充材质以纯色近似显示")
    meta_lines.append(f"模型体积：{glb_mb:.2f} MB（{'单文件内嵌' if embed else '外置 GLB'}）")

    runtime_dir = Path(__file__).parent / "vendor" / "three-preview"
    html = (
        HTML_TEMPLATE
        .replace("__PLAYER_VISTA__", json.dumps(player))
        .replace("__GROUND_Z__", json.dumps(args.ground_z))
        .replace("__TITLE__", escape(title))
        .replace("__META_HTML__", " · ".join(meta_lines))
        .replace("__GLB_BASE64__", glb_b64)
        .replace("__GLB_URL__", glb_url)
        .replace("__VIEWER_LICENSE__", (runtime_dir / "LICENSE").read_text(encoding="utf-8"))
        .replace("__VIEWER_JS__", (runtime_dir / "viewer.min.js").read_text(encoding="utf-8"))
    )
    out_html.write_text(html, encoding="utf-8")

    summary = {
        "html_path": str(out_html),
        "glb_bytes": len(glb_bytes),
        "glb_mb": round(glb_mb, 3),
        "embedded": embed,
        "bounds_m": bounds,
        "eye_vista": (args.eye_vista or "spawn") if player else None,
        "ground_z": args.ground_z,
        "entity_count": meta["entity_count"],
        "colored_applied": meta["colored_applied"],
        "native_appearance_webgl_limited": meta["native_appearance_webgl_limited"],
        "fill_material_webgl_approximated": meta["fill_material_webgl_approximated"],
    }
    print("WEBGL_PREVIEW_SUMMARY=" + json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
