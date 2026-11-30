// JEWELFORGE viewer + workflow app (agent-01)
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { OBJLoader } from 'three/addons/loaders/OBJLoader.js';
import { STLLoader } from 'three/addons/loaders/STLLoader.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

const $ = (id) => document.getElementById(id);
const api = (path, opts) => fetch('/api' + path, opts).then(async r => {
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
  return r.json();
});

let PROJECT = null;
let scene, camera, renderer, controls, modelRoot, pmrem;
let wireOn = false, sectionOn = false, bboxHelper = null;
let clipPlane = new THREE.Plane(new THREE.Vector3(0, -1, 0), 0);
const metalMeshes = [], gemMeshes = [];

// ---------------------------------------------------------------- viewer
function initViewer() {
  const canvas = $('view');
  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.15;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.localClippingEnabled = true;

  scene = new THREE.Scene();
  scene.background = new THREE.Color(0x0e0f12);

  camera = new THREE.PerspectiveCamera(35, 1, 0.1, 2000);
  camera.position.set(40, -55, 30);

  controls = new OrbitControls(camera, canvas);
  controls.enableDamping = true;
  controls.dampingFactor = 0.08;

  // image-based lighting from procedural room environment (HDR-like)
  pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;

  // key/fill/rim lights + softbox planes for jewelry specular streaks
  const key = new THREE.DirectionalLight(0xffffff, 2.4);
  key.position.set(35, -45, 60);
  key.castShadow = true;
  scene.add(key);
  const fill = new THREE.DirectionalLight(0xbfd4ff, 0.8);
  fill.position.set(-40, -20, 25);
  scene.add(fill);
  const rim = new THREE.DirectionalLight(0xfff2d8, 1.4);
  rim.position.set(10, 40, -30);
  scene.add(rim);
  scene.add(new THREE.AmbientLight(0xffffff, 0.15));
  // area-light-like softboxes (emissive planes, visible in reflections)
  for (const [x, y, z, w, h] of [[0, -30, 70, 60, 24], [-60, -10, 30, 30, 50], [50, 30, -40, 40, 30]]) {
    const p = new THREE.Mesh(
      new THREE.PlaneGeometry(w, h),
      new THREE.MeshBasicMaterial({ color: 0xffffff }));
    p.position.set(x, y, z);
    p.lookAt(0, 0, 0);
    scene.add(p);
  }

  // ground shadow catcher
  const ground = new THREE.Mesh(
    new THREE.CircleGeometry(90, 48),
    new THREE.ShadowMaterial({ opacity: 0.42 }));
  ground.rotation.x = Math.PI / 2;
  ground.position.z = -18;
  ground.receiveShadow = true;
  scene.add(ground);

  modelRoot = new THREE.Group();
  scene.add(modelRoot);

  window.addEventListener('resize', onResize);
  onResize();
  animate();
}

function onResize() {
  const c = $('view');
  const w = c.clientWidth, h = c.clientHeight;
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
}

function animate() {
  requestAnimationFrame(animate);
  controls.update();
  renderer.render(scene, camera);
}

// ---------------------------------------------------------------- materials
function metalMaterial(key) {
  // PBR values from the server-side material DB (f0-derived color)
  const table = {
    gold_24k: { c: 0xffd700, m: 1, r: 0.08 },
    gold_22k: { c: 0xf5c542, m: 1, r: 0.09 },
    gold_18k_yellow: { c: 0xe8b923, m: 1, r: 0.10 },
    gold_18k_rose: { c: 0xd9a08c, m: 1, r: 0.11 },
    gold_18k_white: { c: 0xe3e4e6, m: 1, r: 0.10 },
    gold_14k_yellow: { c: 0xd9a72c, m: 1, r: 0.12 },
    gold_10k_yellow: { c: 0xc99a3b, m: 1, r: 0.14 },
    platinum_950: { c: 0xe5e4e2, m: 1, r: 0.10 },
    palladium_950: { c: 0xd8d8da, m: 1, r: 0.11 },
    silver_925: { c: 0xf1f2f3, m: 1, r: 0.06 },
    silver_fine: { c: 0xf4f5f6, m: 1, r: 0.05 },
    rhodium_plate: { c: 0xf5f6f7, m: 1, r: 0.05 },
    blackened_silver: { c: 0x3a3a3c, m: 0.85, r: 0.35 },
  };
  const t = table[key] || table.gold_18k_yellow;
  return new THREE.MeshStandardMaterial({
    color: t.c, metalness: t.m, roughness: t.r,
    envMapIntensity: 1.35,
  });
}

function gemMaterial(key) {
  const table = {
    diamond: { c: 0xffffff, r: 0.0, o: 0.0, m: 0.0 },
    ruby: { c: 0x9b111e, r: 0.02, o: 0.55, m: 0.0 },
    sapphire: { c: 0x0f52ba, r: 0.02, o: 0.55, m: 0.0 },
    emerald: { c: 0x50c878, r: 0.03, o: 0.5, m: 0.0 },
    moissanite: { c: 0xffffff, r: 0.0, o: 0.0, m: 0.0 },
    cubic_zirconia: { c: 0xffffff, r: 0.0, o: 0.0, m: 0.0 },
    amethyst: { c: 0x9966cc, r: 0.03, o: 0.45, m: 0.0 },
    pearl: { c: 0xf3ecdd, r: 0.25, o: 0.15, m: 0.1 },
  };
  const t = table[key] || table.diamond;
  // real-time PBR approximation of gem optics (NOT path-traced refraction)
  return new THREE.MeshPhysicalMaterial({
    color: t.c, metalness: t.m, roughness: t.r,
    transmission: t.o > 0.3 ? Math.min(t.o, 0.85) : 0.0,
    thickness: 2.5, ior: key === 'diamond' ? 2.417 :
      key === 'moissanite' ? 2.65 : key === 'cubic_zirconia' ? 2.16 : 1.7,
    transparent: t.o > 0.3, opacity: t.o > 0.3 ? 1.0 : 0.96,
    envMapIntensity: 1.6, clearcoat: 1.0, clearcoatRoughness: 0.03,
    specularIntensity: 1.0,
    side: THREE.DoubleSide,
  });
}

const GEM_KEYS = new Set(['diamond','ruby','sapphire','emerald','aquamarine',
  'amethyst','topaz','tanzanite','moissanite','cubic_zirconia','opal','pearl']);

// ---------------------------------------------------------------- model load
function clearModel() {
  while (modelRoot.children.length) {
    const o = modelRoot.children.pop();
    o.traverse(n => {
      if (n.geometry) n.geometry.dispose();
      if (n.material) {
        (Array.isArray(n.material) ? n.material : [n.material])
          .forEach(m => m.dispose());
      }
    });
  }
  metalMeshes.length = 0;
  gemMeshes.length = 0;
  if (bboxHelper) { scene.remove(bboxHelper); bboxHelper = null; }
}

function addMesh(geometry, materialKey, kind) {
  const mat = kind === 'gem' ? gemMaterial(materialKey) : metalMaterial(materialKey);
  const mesh = new THREE.Mesh(geometry, mat);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  mesh.userData.kind = kind;
  mesh.userData.materialKey = materialKey;
  modelRoot.add(mesh);
  (kind === 'gem' ? gemMeshes : metalMeshes).push(mesh);
  return mesh;
}

/** Load a mesh generated server-side by posting verts/faces is heavy;
 *  instead the server exports GLB and we fetch it. For generate() we
 *  build via a temporary GLB download. */
async function loadGLB(url) {
  const gltf = await new GLTFLoader().loadAsync(url);
  clearModel();
  gltf.scene.traverse(n => {
    if (n.isMesh) {
      n.castShadow = true; n.receiveShadow = true;
      // keep PBR material from export (already carries metal info)
      modelRoot.add(n);
      const mk = n.material;
      const isGem = mk && (
        (mk.transmission && mk.transmission > 0.05) ||
        (mk.name && GEM_KEYS.has(mk.name)));
      (isGem ? gemMeshes : metalMeshes).push(n);
      n.userData.kind = isGem ? 'gem' : 'metal';
    }
  });
  finalizeModel();
}

async function loadAnyFile(file) {
  const name = file.name.toLowerCase();
  const buf = await file.arrayBuffer();
  clearModel();
  let root;
  if (name.endsWith('.glb') || name.endsWith('.gltf')) {
    const gltf = await new GLTFLoader().parseAsync(buf, '');
    root = gltf.scene;
  } else if (name.endsWith('.stl')) {
    const geo = new STLLoader().parse(buf);
    geo.computeVertexNormals();
    root = new THREE.Group();
    root.add(new THREE.Mesh(geo, metalMaterial('gold_18k_yellow')));
  } else if (name.endsWith('.obj')) {
    const txt = new TextDecoder().decode(buf);
    root = new OBJLoader().parse(txt);
    root.traverse(n => { if (n.isMesh && !n.material) n.material = metalMaterial('gold_18k_yellow'); });
  } else throw new Error('unsupported file type: ' + file.name);
  root.traverse(n => {
    if (n.isMesh) {
      n.castShadow = true; n.receiveShadow = true;
      modelRoot.add(n);
      n.userData.kind = 'metal';
      metalMeshes.push(n);
    }
  });
  finalizeModel();
}

function finalizeModel() {
  // center + fit camera
  const box = new THREE.Box3().setFromObject(modelRoot);
  if (box.isEmpty()) return;
  const size = box.getSize(new THREE.Vector3());
  const center = box.getCenter(new THREE.Vector3());
  modelRoot.position.sub(center);
  const maxDim = Math.max(size.x, size.y, size.z) || 1;
  const dist = maxDim * 2.6;
  camera.position.set(dist * 0.55, -dist * 0.75, dist * 0.45);
  controls.target.set(0, 0, 0);
  controls.update();
  // ground plane under model
  const g = scene.children.find(c => c.material && c.material.isShadowMaterial);
  if (g) g.position.z = box.min.z - center.z - maxDim * 0.15;
  // bbox helper
  if (bboxHelper) scene.remove(bboxHelper);
  bboxHelper = new THREE.Box3Helper(new THREE.Box3().setFromObject(modelRoot), 0x4da3ff);
  bboxHelper.visible = false;
  scene.add(bboxHelper);
  // info
  let tris = 0;
  modelRoot.traverse(n => { if (n.isMesh && n.geometry) tris += (n.geometry.index ? n.geometry.index.count : n.geometry.attributes.position.count) / 3; });
  $('mesh-info').textContent =
    `${Math.round(tris)} tris · ${size.x.toFixed(1)}×${size.y.toFixed(1)}×${size.z.toFixed(1)} mm`;
  $('drop-hint').style.display = 'none';
}

// ---------------------------------------------------------------- views
const VIEWS = {
  iso: [0.55, -0.75, 0.45], front: [0, -1, 0.02], back: [0, 1, 0.02],
  left: [-1, 0, 0.02], right: [1, 0, 0.02],
  top: [0.02, 0, 1], bottom: [0.02, 0, -1],
};
function setView(v) {
  const box = new THREE.Box3().setFromObject(modelRoot);
  if (box.isEmpty()) return;
  const size = box.getSize(new THREE.Vector3());
  const maxDim = Math.max(size.x, size.y, size.z) || 1;
  const d = VIEWS[v] || VIEWS.iso;
  const dist = maxDim * 2.6;
  camera.position.set(d[0] * dist, d[1] * dist, d[2] * dist);
  if (v === 'top' || v === 'bottom') camera.up.set(0, 1, 0);
  else camera.up.set(0, 0, 1);
  controls.target.set(0, 0, 0);
  controls.update();
}

// ---------------------------------------------------------------- workflow
async function refreshProjects() {
  const { projects } = await api('/projects');
  const sel = $('proj-list');
  sel.innerHTML = '';
  for (const p of projects) {
    const o = document.createElement('option');
    o.value = p.project_id;
    o.textContent = `${p.project_id} · ${p.name} · G${p.release_gate}`;
    sel.appendChild(o);
  }
  if (PROJECT) sel.value = PROJECT.project_id;
}

function setGate(g) {
  const el = $('gate');
  el.className = 'gate gate-' + g;
  el.textContent = 'GATE ' + g + (g >= 4 ? ' · REVIEW' : '');
}

async function ensureProject() {
  if (PROJECT) return PROJECT;
  const name = $('proj-name').value || 'Untitled';
  PROJECT = await api('/projects', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name }),
  });
  await refreshProjects();
  return PROJECT;
}

function categoryChanged() {
  const c = $('category').value;
  for (const [id, cat] of [['ring-opts', 'ring'], ['chain-opts', 'chain'],
    ['pendant-opts', 'pendant'], ['earring-opts', 'earrings'],
    ['bracelet-opts', 'bracelet']]) {
    $(id).classList.toggle('hidden',
      !(cat === c || (cat === 'ring' && c === 'band')));
  }
  $('setting-label').style.display = (c === 'ring') ? '' : 'none';
}

async function generate() {
  const p = await ensureProject();
  const c = $('category').value;
  const body = {
    category: c,
    size_system: $('size-system').value,
    size_value: parseFloat($('size-value').value),
    shank_width_mm: parseFloat($('shank-w').value),
    shank_thickness_mm: parseFloat($('shank-t').value),
    shank_profile: $('shank-profile').value,
    setting: $('setting').value,
    stone_cut: $('stone-cut').value,
    stone_diameter_mm: parseFloat($('stone-d').value),
    stone_material: 'diamond',
    prong_count: parseInt($('prong-count').value),
    prong_diameter_mm: 0.9,
    metal: $('metal').value,
    cathedral: $('cathedral').checked,
    accent_stones: 0,
    chain_style: $('chain-style').value,
    link_count: parseInt($('link-count').value),
    wire_diameter_mm: parseFloat($('wire-d').value),
    pendant_shape: $('pendant-shape').value,
    pendant_size_mm: parseFloat($('pendant-size').value),
    earring_style: $('earring-style').value,
    bracelet_style: $('bracelet-style').value,
    bracelet_inner_diameter_mm: parseFloat($('bracelet-id').value),
  };
  if (c === 'pendant' && $('pendant-gem').value) {
    body.stone_cut = $('pendant-gem').value;
  }
  $('gen-status').textContent = 'generating…';
  try {
    const res = await api(`/projects/${p.project_id}/generate`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    $('gen-status').textContent =
      `✔ ${res.components} components · gate ${res.release_gate}\n` +
      `bbox ${res.mesh_summary.bounding_box_mm.join('×')} mm · ` +
      `${res.mesh_summary.faces} faces · watertight=${res.mesh_summary.watertight}`;
    setGate(res.release_gate);
    // render server-side PNGs then load GLB for interactive view
    await api(`/projects/${p.project_id}/render`, { method: 'POST' });
    await loadModelForProject(p.project_id);
    $('hud').style.display = 'block';
    $('hud').textContent = 'interactive GLB loaded · orbit/zoom/pan enabled';
  } catch (e) {
    $('gen-status').textContent = '✘ ' + e.message;
  }
}

async function loadModelForProject(pid) {
  // ask server for GLB via export endpoint (glb only) then fetch it
  const r = await api(`/projects/${pid}/export?formats=glb`, { method: 'POST' });
  const glb = r.exports.find(x => x.format === 'glb');
  if (!glb || !glb.verified) throw new Error('GLB export failed: ' + (glb?.verify_detail || ''));
  const fname = glb.path.split('/').pop();
  await loadGLB(`/api/projects/${pid}/download/${fname}`);
}

// ---------------------------------------------------------------- buttons
function wireUI() {
  $('btn-create').onclick = async () => {
    const name = $('proj-name').value || 'Untitled';
    PROJECT = await api('/projects', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name }),
    });
    await refreshProjects();
    $('gen-status').textContent = 'created ' + PROJECT.project_id;
  };
  $('proj-list').onchange = async (e) => {
    const pid = e.target.value;
    if (!pid) return;
    PROJECT = await api('/projects/' + pid);
    setGate(PROJECT.release_gate || 0);
    $('proj-name').value = PROJECT.name;
    try { await loadModelForProject(pid); } catch { /* no model yet */ }
  };

  $('file-img').onchange = async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    const p = await ensureProject();
    const fd = new FormData();
    fd.append('file', f);
    const r = await fetch(`/api/projects/${p.project_id}/images`, { method: 'POST', body: fd });
    $('analysis').textContent = r.ok ? 'uploaded ' + f.name : 'upload failed';
  };

  $('btn-analyze').onclick = async () => {
    if (!PROJECT) throw new Error('create a project first');
    const len = parseFloat($('ref-len').value) || null;
    const r = await api(`/projects/${PROJECT.project_id}/analyze`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ known_length_mm: len }),
    });
    $('analysis').textContent = r.analysis.map(a =>
      `${a.path.split('/').pop()}\n  category: ${a.suggested_category} (${a.category_confidence})\n` +
      `  silhouette: ${a.silhouette_area_px}px bbox=${a.silhouette_bbox}\n` +
      `  scale: ${a.scale ? a.scale.px_per_mm + ' px/mm' : 'UNKNOWN'}\n` +
      `  provenance: ${JSON.stringify(a.provenance)}\n` +
      `  ${a.notes.join('\n  ')}`).join('\n\n');
  };

  $('btn-generate').onclick = generate;
  $('category').onchange = categoryChanged;

  $('btn-validate').onclick = async () => {
    if (!PROJECT) return;
    $('eng-status').textContent = 'validating…';
    try {
      const r = await api(`/projects/${PROJECT.project_id}/validate`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ min_wall_mm: 0.4, do_repair: true }),
      });
      const f = r.combined.final.results.filter(x => x.severity === 'FAIL');
      $('eng-status').textContent =
        `combined: ${r.passed ? 'PASS' : 'FAIL'} (gate ${PROJECT.release_gate})\n` +
        (f.length ? 'failures:\n' + f.map(x => ` - ${x.check}: ${x.detail}`).join('\n') : 'no failures') +
        (r.repair ? `\nrepair steps: ${r.repair.steps.length}` : '');
      const p = await api('/projects/' + PROJECT.project_id);
      setGate(p.release_gate);
      PROJECT = p;
    } catch (e) { $('eng-status').textContent = '✘ ' + e.message; }
  };

  $('btn-mfg').onclick = async () => {
    if (!PROJECT) return;
    try {
      const r = await api(`/projects/${PROJECT.project_id}/manufacturing`, { method: 'POST' });
      $('eng-status').textContent = Object.entries(r).map(([k, v]) => {
        const fails = v.results.filter(x => x.severity === 'FAIL');
        const skips = v.results.filter(x => x.severity === 'SKIP');
        return `${k}: ${v.passed ? 'PASS' : 'FAIL'}` +
          (fails.length ? ' ← ' + fails.map(f => f.check).join(', ') : '') +
          (skips.length ? ` (${skips.length} skipped)` : '');
      }).join('\n');
      const p = await api('/projects/' + PROJECT.project_id);
      setGate(p.release_gate); PROJECT = p;
    } catch (e) { $('eng-status').textContent = '✘ ' + e.message; }
  };

  $('btn-physics').onclick = async () => {
    if (!PROJECT) return;
    try {
      const r = await api(`/projects/${PROJECT.project_id}/physics`, { method: 'POST' });
      const m = r.mass_properties;
      $('eng-status').textContent =
        `mass ${m.total_mass_g} g · vol ${m.total_volume_mm3} mm³\n` +
        `COM (${m.center_of_mass_mm.map(x => x.toFixed(2)).join(', ')}) mm\n` +
        `surface ${m.surface_area_mm2} mm² · bbox ${m.bounding_box_mm.join('×')}\n` +
        `materials: ${Object.entries(m.by_material).map(([k, v]) => `${k}=${v.mass_g}g`).join(', ')}\n` +
        `collisions: ${r.collisions.passed ? 'none' : r.collisions.collisions.length + ' real'}` +
        ` (${r.collisions.contacts?.length || 0} setting contacts)`;
    } catch (e) { $('eng-status').textContent = '✘ ' + e.message; }
  };

  $('btn-render').onclick = async () => {
    if (!PROJECT) return;
    $('eng-status').textContent = 'rendering…';
    try {
      const r = await api(`/projects/${PROJECT.project_id}/render`, { method: 'POST' });
      $('eng-status').textContent = 'renders:\n' + r.renders.join('\n');
    } catch (e) { $('eng-status').textContent = '✘ ' + e.message; }
  };

  $('btn-resize').onclick = async () => {
    if (!PROJECT) return;
    try {
      const r = await api(`/projects/${PROJECT.project_id}/resize`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          size_system: $('size-system').value,
          size_value: parseFloat($('resize-to').value),
        }),
      });
      const z = r.resize;
      $('eng-status').textContent =
        `resized ${z.from_size.us}→${z.to_size.us || '?'} (Ø ${z.inner_diameter_before_mm}→${z.inner_diameter_after_mm} mm)\n` +
        `scale factor: ${z.scale_factor_applied} (MUST be 1.0 — no uniform scaling)\n` +
        `stone kept: ${z.stone_diameter_before_mm}→${z.stone_diameter_after_mm} mm\n` +
        `prong kept: ${z.prong_diameter_before_mm}→${z.prong_diameter_after_mm} mm\n` +
        `gate ${r.release_gate}`;
      await loadModelForProject(PROJECT.project_id);
      const p = await api('/projects/' + PROJECT.project_id);
      setGate(p.release_gate); PROJECT = p;
    } catch (e) { $('eng-status').textContent = '✘ ' + e.message; }
  };

  for (const b of document.querySelectorAll('[data-fmt]')) {
    b.onclick = () => exportFmt(b.dataset.fmt);
  }
  $('btn-export-all').onclick = () =>
    exportFmt('stl,obj,glb,gltf,3mf,step');

  // toolbar
  for (const b of document.querySelectorAll('[data-view]'))
    b.onclick = () => setView(b.dataset.view);
  $('tb-wire').onclick = () => {
    wireOn = !wireOn;
    modelRoot.traverse(n => { if (n.isMesh) n.material.wireframe = wireOn; });
  };
  $('tb-bbox').onclick = () => {
    if (bboxHelper) bboxHelper.visible = !bboxHelper.visible;
  };
  $('tb-section').onclick = () => {
    sectionOn = !sectionOn;
    modelRoot.traverse(n => {
      if (n.isMesh) {
        n.material.clippingPlanes = sectionOn ? [clipPlane] : null;
        n.material.clipShadows = true;
        n.material.needsUpdate = true;
      }
    });
  };
  $('tb-reset').onclick = () => setView('iso');
  $('tb-shot').onclick = () => {
    renderer.render(scene, camera);
    const a = document.createElement('a');
    a.href = renderer.domElement.toDataURL('image/png');
    a.download = 'jewelforge_view.png';
    a.click();
  };
  $('tb-gems').onchange = (e) => gemMeshes.forEach(m => m.visible = e.target.checked);
  $('tb-metal').onchange = (e) => metalMeshes.forEach(m => m.visible = e.target.checked);

  // drag & drop
  const stage = $('stage');
  stage.addEventListener('dragover', e => e.preventDefault());
  stage.addEventListener('drop', async e => {
    e.preventDefault();
    const f = e.dataTransfer.files[0];
    if (f) {
      try { await loadAnyFile(f); } catch (err) { alert(err.message); }
    }
  });
}

async function exportFmt(fmt) {
  if (!PROJECT) return;
  $('export-status').textContent = 'exporting ' + fmt + '…';
  try {
    const r = await api(`/projects/${PROJECT.project_id}/export?formats=${fmt}`,
      { method: 'POST' });
    $('export-status').textContent = r.exports.map(x =>
      `${x.format}: ${x.verified ? '✔' : '✘'} ${x.bytes}B ` +
      `sha=${(x.sha256 || '').slice(0, 12)}…\n  ${x.verify_detail}`).join('\n');
    const p = await api('/projects/' + PROJECT.project_id);
    setGate(p.release_gate); PROJECT = p;
  } catch (e) { $('export-status').textContent = '✘ ' + e.message; }
}

// ---------------------------------------------------------------- boot
async function boot() {
  initViewer();
  wireUI();
  categoryChanged();
  try {
    const h = await api('/health');
    $('ver').textContent = h.version;
  } catch { $('ver').textContent = '?'; }
  // material dropdowns
  try {
    const m = await api('/materials');
    for (const selId of ['metal', 'metal2', 'metal3', 'metal4', 'metal5']) {
      const sel = $(selId);
      sel.innerHTML = '';
      for (const k of m.metals) {
        const o = document.createElement('option');
        o.value = k.key; o.textContent = k.display_name;
        sel.appendChild(o);
      }
      sel.value = 'gold_18k_yellow';
    }
  } catch { /* offline */ }
  await refreshProjects();
}
boot();
