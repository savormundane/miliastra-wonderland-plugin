"""A single-file 3D preview of whitebox parts that opens in any browser, phones included.

The same parts that `model_preview` sketches are turned into triangles, written as a
glTF 2.0 binary (GLB) and embedded with the bundled Three.js runtime, so the page needs
no network and no Blender. It can be rotated, panned and zoomed by mouse or touch.

The viewer page follows the WebGL preview of miliastra-crazyworld-3d-modeling
(GPL-3.0, scripts/export_webgl_preview.py) and uses its bundled Three.js 0.170.0
runtime (MIT, scripts/vendor/three-preview). The game uses a left-handed frame with Y
up; glTF is right-handed, so Z is mirrored and the picture reads the same as in game.
"""
import base64
import contextlib
import json
import struct
from html import escape
from pathlib import Path

import model_preview

RUNTIME = Path(__file__).resolve().parent.parent / 'vendor' / 'miliastra-crazyworld' / 'scripts' / 'vendor' / 'three-preview'
SMOOTH = {10009002: lambda: model_preview._sphere(14, 28), 10009008: lambda: model_preview._prism(32),
          10009009: lambda: model_preview._prism(32, 0)}


@contextlib.contextmanager
def _smooth_meshes():
    """Rounder spheres, cylinders and cones than the sketch needs, only while the page is built."""
    saved = {k: model_preview.MESHES[k] for k in SMOOTH}
    try:
        for key, make in SMOOTH.items():
            model_preview.MESHES[key] = make()
        yield
    finally:
        model_preview.MESHES.update(saved)


def _linear(c):
    c /= 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _primitives(parts, sizes, binary, views, accessors, materials):
    """Primitives (one per colour) for the parts, appended to the shared buffers."""
    with _smooth_meshes():
        tris = model_preview.triangles(parts, sizes)
    groups = {}
    for world, rgb in tris:
        a, b, c = ((p[0], p[1], -p[2]) for p in world)
        u = [b[i] - a[i] for i in range(3)]
        v = [c[i] - a[i] for i in range(3)]
        cross = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
        if sum(x * x for x in cross) < 1e-24:
            continue  # degenerate
        groups.setdefault(tuple(rgb), []).extend((*a, *b, *c))
    primitives = []
    for rgb, positions in sorted(groups.items()):
        views.append({'buffer': 0, 'byteOffset': len(binary), 'byteLength': len(positions) * 4, 'target': 34962})
        binary += struct.pack(f'<{len(positions)}f', *positions)
        accessors.append({'bufferView': len(views) - 1, 'componentType': 5126, 'count': len(positions) // 3,
                          'type': 'VEC3', 'min': [min(positions[i::3]) for i in range(3)],
                          'max': [max(positions[i::3]) for i in range(3)]})
        # No normals: the viewer shades each face flat, which also halves the page.
        materials.append({'pbrMetallicRoughness': {'baseColorFactor': [*(_linear(c) for c in rgb), 1.0],
                                                   'metallicFactor': 0.0, 'roughnessFactor': 0.78},
                          'doubleSided': True})
        primitives.append({'attributes': {'POSITION': len(accessors) - 1}, 'material': len(materials) - 1})
    return primitives


def glb(parts, sizes=None, moving=(), ground=()):
    """GLB bytes: the still parts as one node, and one node per moving group named move:N, placed at
    the group's pivot with its parts in local coordinates. Game X and Y are kept and Z mirrored."""
    binary = bytearray()
    views, accessors, materials, meshes, nodes = [], [], [], [], []
    for name, group, translation in [('still', parts, None), ('ground', ground, None)] + [
            (f'move:{i}', m['parts'], m['position_m']) for i, m in enumerate(moving)]:
        primitives = _primitives(group, sizes, binary, views, accessors, materials)
        if not primitives:
            continue
        meshes.append({'primitives': primitives})
        node = {'name': name, 'mesh': len(meshes) - 1}
        if translation is not None:
            node['translation'] = [translation[0], translation[1], -translation[2]]
        nodes.append(node)
    document = {'asset': {'version': '2.0', 'generator': 'miliastra-wonderland-plugin model_web'},
                'scene': 0, 'scenes': [{'nodes': list(range(len(nodes)))}], 'nodes': nodes, 'meshes': meshes,
                'materials': materials, 'accessors': accessors, 'bufferViews': views,
                'buffers': [{'byteLength': len(binary)}]}
    text = json.dumps(document, separators=(',', ':')).encode()
    text += b' ' * (-len(text) % 4)
    binary += b'\0' * (-len(binary) % 4)
    body = struct.pack('<II', len(text), 0x4E4F534A) + text + struct.pack('<II', len(binary), 0x004E4942) + bytes(binary)
    return struct.pack('<III', 0x46546C67, 2, 12 + len(body)) + body


def _official_note(parts, sizes):
    """Corner-panel lines that say how official (non-whitebox) models are drawn."""
    official = [p['template_id'] for p in parts if p['template_id'] not in model_preview.MESHES]
    if not official:
        return []
    known = lambda t: isinstance(sizes.get(t), dict) and sizes[t].get('look')
    unknown = sum(1 for t in official if not known(t))
    lines = ['官方物件按编辑器实拍缩略图量出的轮廓和颜色绘制，形状是近似的']
    if unknown:
        lines.append(f'灰色方块：{unknown} 个没有实拍资料的官方物件，只画出真实大小')
    return lines


def write_html(parts, path, *, title, meta=(), sizes=None, moving=(), ground=()):
    """Write a self-contained viewer page for the parts; `meta` lines show in the corner panel.

    `moving` lists groups that play their motion in the page: each has `parts` (local to the pivot),
    `position_m`, `rotation_deg` and `motion` (see miliastra.native.motion). `ground` parts are drawn
    but left out of the first framing, so a wide terrain does not shrink the scene on it."""
    from miliastra.native.motion import waypoints
    meta = list(meta) + _official_note([*parts, *(p for g in moving for p in g['parts'])], sizes or {})
    runtime = (RUNTIME / 'viewer.min.js').read_text(encoding='utf-8')
    licence = (RUNTIME / 'LICENSE').read_text(encoding='utf-8').replace('*/', '* /')
    data = base64.b64encode(glb(parts, sizes, moving, ground)).decode('ascii')
    plays = []
    for i, group in enumerate(moving):
        steps, loop = waypoints(group['motion'])
        plays.append({'node': f'move:{i}', 'rotation': group['rotation_deg'], 'steps': steps, 'loop': loop})
    page = (PAGE.replace('__VIEWER_LICENSE__', licence).replace('__VIEWER_JS__', runtime)
            .replace('__TITLE__', escape(title))
            .replace('__META_HTML__', '<br/>'.join(escape(line) for line in meta))
            .replace('__MOTIONS__', json.dumps(plays, separators=(',', ':')))
            .replace('__GLB_BASE64__', data))
    Path(path).write_text(page, encoding='utf-8', newline='\n')
    return len(page.encode('utf-8'))


PAGE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0" />
<title>__TITLE__ · 3D 预览</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { width: 100%; height: 100%; overflow: hidden; background: #141820; touch-action: none;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif; color: #eef2f7; }
  #wrap { width: 100%; height: 100%; position: relative; }
  .panel { position: absolute; z-index: 10; background: rgba(16, 21, 30, 0.78); border: 1px solid rgba(255,255,255,0.12);
    border-radius: 10px; }
  #info { top: 12px; left: 12px; padding: 10px 14px; max-width: min(340px, 70vw); }
  #info h1 { font-size: 15px; font-weight: 600; margin-bottom: 4px; }
  #meta { font-size: 12px; color: #b8c4d4; line-height: 1.5; }
  #hint { top: 12px; right: 12px; padding: 8px 12px; font-size: 11px; color: #aeb9c9; line-height: 1.5; }
  #controls { bottom: 14px; left: 50%; transform: translateX(-50%); display: flex; flex-wrap: wrap; gap: 6px;
    justify-content: center; padding: 8px 10px; max-width: 96vw; }
  button { background: rgba(255,255,255,0.08); color: #eef2f7; border: 1px solid rgba(255,255,255,0.14);
    border-radius: 6px; padding: 7px 11px; font-size: 13px; cursor: pointer; }
  button.active { background: rgba(120, 170, 230, 0.32); border-color: #8cb8ec; }
  #status { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center;
    background: rgba(16, 21, 30, 0.86); z-index: 20; font-size: 14px; padding: 24px; text-align: center; }
  @media (max-width: 600px) { #hint { display: none; } }
</style>
</head>
<body>
<div id="wrap">
  <div id="info" class="panel"><h1>__TITLE__</h1><div id="meta">__META_HTML__</div></div>
  <div id="hint" class="panel">拖动旋转 · 右键或双指平移 · 滚轮或双指缩放<br/>1 斜视 · 2 正面 · 3 侧面 · 4 俯视 · 5 平视</div>
  <div id="controls" class="panel">
    <button data-cam="angle" class="active">斜视</button>
    <button data-cam="front">正面</button>
    <button data-cam="side">侧面</button>
    <button data-cam="top">俯视</button>
    <button data-cam="eye">平视</button>
    <button id="btn-light">光照：白天</button>
    <button id="btn-grid">网格：关</button>
    <button id="btn-spin">自动旋转：关</button>
    <button id="btn-play" hidden>动作：播放中</button>
  </div>
  <div id="status">正在加载 3D 模型…</div>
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
const wrap = document.getElementById('wrap');
const statusEl = document.getElementById('status');
const renderer = new THREE.WebGLRenderer({ antialias: true, logarithmicDepthBuffer: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.setSize(wrap.clientWidth, wrap.clientHeight);
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
wrap.appendChild(renderer.domElement);

const scene = new THREE.Scene();
scene.background = new THREE.Color(0xc5d8ee);
const camera = new THREE.PerspectiveCamera(40, wrap.clientWidth / wrap.clientHeight, 0.01, 1000);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.dampingFactor = 0.08;

const hemi = new THREE.HemisphereLight(0xdcebff, 0x5c5346, 0.9);
scene.add(hemi);
const sun = new THREE.DirectionalLight(0xffffff, 2.2);
sun.castShadow = true;
sun.shadow.mapSize.set(2048, 2048);
sun.shadow.bias = -0.0004;
scene.add(sun);
scene.add(sun.target);
const fill = new THREE.DirectionalLight(0xb8d0f0, 0.5);
scene.add(fill);
let grid = null;

const center = new THREE.Vector3();
const size = new THREE.Vector3(1, 1, 1);
let radius = 1;
let floorY = 0;

// Views match the sketch sheets: the game's +Z front is glTF -Z here, so "front" looks from there.
const VIEWS = {
  angle: [0.62, 0.42, -0.66], front: [0, 0.0001, -1], side: [1, 0.0001, 0], top: [0, 1, -0.0001],
};
function setView(mode) {
  document.querySelectorAll('button[data-cam]').forEach(b => b.classList.toggle('active', b.dataset.cam === mode));
  controls.enableDamping = false; controls.update(); controls.enableDamping = true;
  const half = camera.fov * Math.PI / 360;
  const fit = Math.min(half, Math.atan(Math.tan(half) * camera.aspect));
  const distance = radius * 1.08 / Math.sin(fit);
  controls.target.copy(center);
  if (mode === 'eye') {
    const eye = floorY + Math.min(1.6, size.y * 0.5);
    controls.target.set(center.x, eye, center.z);
    camera.position.set(center.x, eye, center.z - distance);
  } else {
    camera.position.copy(center).addScaledVector(new THREE.Vector3(...VIEWS[mode]).normalize(), distance);
  }
  camera.near = Math.max(0.001, radius * 0.001);
  camera.far = distance * 10 + radius * 10;
  controls.maxDistance = camera.far * 0.8;
  camera.updateProjectionMatrix();
  controls.update();
}

const LIGHTS = [
  { name: '白天', bg: 0xc5d8ee, sun: 0xffffff, sunI: 2.2, hemiI: 0.9, exp: 1.0 },
  { name: '阴天', bg: 0xd5dce4, sun: 0xf4f7fb, sunI: 1.2, hemiI: 1.2, exp: 1.0 },
  { name: '傍晚', bg: 0x2a3346, sun: 0xffb27a, sunI: 1.0, hemiI: 0.5, exp: 0.95 },
  { name: '夜晚', bg: 0x0d1420, sun: 0x9db4ff, sunI: 0.35, hemiI: 0.25, exp: 0.9 },
];
let light = 0;
function applyLight() {
  const m = LIGHTS[light];
  scene.background.setHex(m.bg); sun.color.setHex(m.sun); sun.intensity = m.sunI; hemi.intensity = m.hemiI;
  renderer.toneMappingExposure = m.exp;
  document.getElementById('btn-light').textContent = `光照：${m.name}`;
}
document.querySelectorAll('button[data-cam]').forEach(b => b.addEventListener('click', () => setView(b.dataset.cam)));
document.getElementById('btn-light').addEventListener('click', () => { light = (light + 1) % LIGHTS.length; applyLight(); });
document.getElementById('btn-grid').addEventListener('click', e => {
  if (!grid) return;
  grid.visible = !grid.visible; e.target.textContent = `网格：${grid.visible ? '开' : '关'}`;
  e.target.classList.toggle('active', grid.visible);
});
document.getElementById('btn-spin').addEventListener('click', e => {
  controls.autoRotate = !controls.autoRotate; controls.autoRotateSpeed = 1.2;
  e.target.textContent = `自动旋转：${controls.autoRotate ? '开' : '关'}`;
  e.target.classList.toggle('active', controls.autoRotate);
});
window.addEventListener('keydown', e => {
  const keys = { '1': 'angle', '2': 'front', '3': 'side', '4': 'top', '5': 'eye', r: 'angle', R: 'angle' };
  if (keys[e.key]) setView(keys[e.key]);
});

// Moving groups replay the same path waypoints that are written into the level: offsets from the start
// position and rotations from the start rotation (game Euler, z then x then y), each reached in its seconds.
const MOTIONS = __MOTIONS__;
const players = [];
let playing = true, clock = 0, last = performance.now();
const RAD = Math.PI / 180;
function gameQuaternion(sample, r) {  // the game frame mirrored on Z: x and y angles flip
  const e = sample.rotation.clone();
  e.set(-r[0] * RAD, -r[1] * RAD, r[2] * RAD, 'YXZ');
  return sample.quaternion.clone().setFromEuler(e);
}
function pose(play, t) {
  const pts = [{ position_m: [0, 0, 0], rotation_deg: [0, 0, 0] }, ...play.steps];
  const total = play.steps.reduce((a, s) => a + s.seconds, 0);
  let k = t;
  if (play.loop === 'once') k = Math.min(t, total);
  else if (play.loop === 'restart') k = t % total;
  else { k = t % (2 * total); if (k > total) k = 2 * total - k; }
  for (let i = 1; i < pts.length; i++) {
    const d = play.steps[i - 1].seconds;
    if (k <= d || i === pts.length - 1) {
      const f = Math.max(0, Math.min(1, k / d));
      const mix = key => pts[i - 1][key].map((v, j) => v + (pts[i][key][j] - v) * f);
      return [mix('position_m'), mix('rotation_deg')];
    }
    k -= d;
  }
}
function animateMotions(dt) {
  if (!playing) return;
  clock += dt;
  for (const p of players) {
    const [offset, turn] = pose(p.play, clock);
    p.node.position.set(p.base.x + offset[0], p.base.y + offset[1], p.base.z - offset[2]);
    p.node.quaternion.copy(p.start).multiply(gameQuaternion(p.node, turn));
  }
}

function loaded(gltf) {
  const root = gltf.scene;
  for (const play of MOTIONS) {
    const node = root.getObjectByName(play.node);
    if (!node) continue;
    const start = gameQuaternion(node, play.rotation);
    node.quaternion.copy(start);
    players.push({ node, play, start, base: node.position.clone() });
  }
  if (players.length) {
    const b = document.getElementById('btn-play');
    b.hidden = false;
    b.addEventListener('click', () => {
      playing = !playing;
      b.textContent = playing ? '动作：播放中' : '动作：暂停';
      b.classList.toggle('active', !playing);
    });
  }
  root.traverse(o => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; } });
  scene.add(root);
  const box = new THREE.Box3();
  for (const child of root.children) if (child.name !== 'ground') box.expandByObject(child);
  if (box.isEmpty()) box.setFromObject(root);
  box.getCenter(center); box.getSize(size);
  const sphere = new THREE.Sphere(); box.getBoundingSphere(sphere);
  radius = Math.max(sphere.radius, 0.01);
  floorY = box.min.y;
  // Grid in one-metre cells under the model.
  const span = Math.max(2, Math.ceil(Math.max(size.x, size.z) * 1.4));
  grid = new THREE.GridHelper(span, span, 0x667788, 0x445566);
  grid.position.set(center.x, floorY, center.z); grid.visible = false;
  scene.add(grid);
  sun.position.set(center.x + radius * 1.2, center.y + radius * 2, center.z - radius * 1.4);
  sun.target.position.copy(center);
  const s = radius * 1.3;
  Object.assign(sun.shadow.camera, { left: -s, right: s, top: s, bottom: -s, near: radius * 0.1, far: radius * 6 });
  sun.shadow.camera.updateProjectionMatrix();
  fill.position.set(center.x - radius, center.y + radius, center.z + radius);
  setView('angle');
  applyLight();
  statusEl.style.display = 'none';
}
try {
  const raw = atob("__GLB_BASE64__");
  const bytes = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  new GLTFLoader().parse(bytes.buffer, '', loaded, err => { statusEl.textContent = '加载失败：' + err; });
} catch (err) { statusEl.textContent = '加载失败：' + err; }

window.addEventListener('resize', () => {
  camera.aspect = wrap.clientWidth / wrap.clientHeight; camera.updateProjectionMatrix();
  renderer.setSize(wrap.clientWidth, wrap.clientHeight);
});
(function frame(now) {
  requestAnimationFrame(frame);
  if (now !== undefined) { animateMotions(Math.min(0.1, (now - last) / 1000)); last = now; }
  controls.update(); renderer.render(scene, camera);
})();
</script>
</body>
</html>
"""
