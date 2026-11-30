/* JEWELFORGE INDUSTRIAL - browser application.
 * Real geometry only: the viewer loads the GLB produced by the CAD kernel.
 * Every control is wired to a real operation; nothing is a decorative button.
 */
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { OBJLoader } from 'three/addons/loaders/OBJLoader.js';
import { STLLoader } from 'three/addons/loaders/STLLoader.js';

const API = '';
const state = {
  projectId: null,
  version: null,
  model: null,
  components: new Map(),
  mode: 'material',
  bboxHelpers: [],
  measureMode: false,
  measurePts: [],
  measureLine: null,
  clipPlane: null,
  lastBuild: null,
};

const $ = (id) => document.getElementById(id);
const el = (tag, attrs = {}, ...kids) => {
  const n = document.createElement(tag);
  Object.entries(attrs).forEach(([k, v]) => {
    if (k === 'class') n.className = v;
    else if (k === 'html') n.innerHTML = v;
    else if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
    else n.setAttribute(k, v);
  });
  kids.forEach((k) => n.append(k instanceof Node ? k : document.createTextNode(String(k))));
  return n;
};

function status(msg, sticky = false) {
  const s = $('status');
  s.style.display = 'block';
  s.textContent = msg;
  if (!sticky) clearTimeout(status._t), (status._t = setTimeout(() => { s.style.display = 'none'; }, 9000));
}
function fail(err) {
  console.error(err);
  status(`ERROR: ${err.message || err}`, true);
}

async function api(path, opts = {}) {
  const res = await fetch(API + path, opts);
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch (e) { /* text */ }
    throw new Error(`${path} -> ${res.status}: ${detail}`);
  }
  return res.headers.get('content-type')?.includes('application/json') ? res.json() : res;
}

/* ------------------------------------------------------------------ viewer */
const host = $('canvasHost');
const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.setSize(host.clientWidth, host.clientHeight);
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.05;
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
host.appendChild(renderer.domElement);

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x0a0c0f);
const pmrem = new THREE.PMREMGenerator(renderer);
scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
scene.environmentIntensity = 1.1;

const camera = new THREE.PerspectiveCamera(32, host.clientWidth / host.clientHeight, 0.5, 4000);
camera.position.set(38, 30, 42);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.dampingFactor = 0.08;
controls.target.set(0, 0, 2);

const key = new THREE.DirectionalLight(0xfff3e0, 2.6);
key.position.set(40, 70, 60);
key.castShadow = true;
key.shadow.mapSize.set(2048, 2048);
key.shadow.camera.near = 1; key.shadow.camera.far = 400;
key.shadow.camera.left = -60; key.shadow.camera.right = 60;
key.shadow.camera.top = 60; key.shadow.camera.bottom = -60;
key.shadow.bias = -0.0008;
scene.add(key);
const fill = new THREE.DirectionalLight(0xcfe3ff, 0.9); fill.position.set(-50, 20, 30); scene.add(fill);
const rim = new THREE.DirectionalLight(0xffe6c0, 1.1); rim.position.set(-10, -40, -50); scene.add(rim);

const ground = new THREE.Mesh(
  new THREE.CircleGeometry(90, 64),
  new THREE.MeshStandardMaterial({ color: 0x14171b, roughness: 0.85, metalness: 0.0 })
);
ground.rotation.x = -Math.PI / 2;
ground.position.y = -0.02;
ground.receiveShadow = true;
scene.add(ground);

const modelRoot = new THREE.Group();
scene.add(modelRoot);

/* studio softbox geometry is provided by the RoomEnvironment PMREM above; the
   additional lights exist for shadow direction and key contrast. */

function frameObject(obj) {
  const box = new THREE.Box3().setFromObject(obj);
  if (box.isEmpty()) return;
  const size = box.getSize(new THREE.Vector3());
  const center = box.getCenter(new THREE.Vector3());
  controls.target.copy(center);
  const maxDim = Math.max(size.x, size.y, size.z);
  const dist = maxDim / (2 * Math.tan((camera.fov * Math.PI) / 360)) * 1.9;
  camera.position.set(center.x + dist * 0.62, center.y + dist * 0.45, center.z + dist * 0.72);
  camera.near = Math.max(0.1, maxDim / 200);
  camera.far = maxDim * 60;
  camera.updateProjectionMatrix();
  controls.update();
}

function clearModel() {
  while (modelRoot.children.length) modelRoot.remove(modelRoot.children[0]);
  state.components.clear();
  state.bboxHelpers.forEach((h) => scene.remove(h));
  state.bboxHelpers = [];
  if (state.measureLine) { scene.remove(state.measureLine); state.measureLine = null; }
  state.measurePts = [];
  $('componentList').innerHTML = '';
}

function loadGLB(url) {
  return new Promise((resolve, reject) => {
    new GLTFLoader().load(url, (gltf) => {
      clearModel();
      state.model = gltf.scene;
      gltf.scene.traverse((o) => {
        if (o.isMesh) {
          o.castShadow = true;
          o.receiveShadow = true;
          if (o.material && o.material.transmission !== undefined) {
            o.material.envMapIntensity = 1.35;
            o.material.ior = o.material.ior || 1.52;
            if (o.material.transmission > 0) {
              o.material.thickness = 2.2;
              o.material.attenuationDistance = 14;
              o.material.specularIntensity = 1.0;
            }
          }
          state.components.set(o.name || `mesh_${state.components.size}`, o);
        }
      });
      modelRoot.add(gltf.scene);
      buildComponentList();
      frameObject(gltf.scene);
      applyMode(state.mode);
      updateHud();
      resolve(gltf);
    }, undefined, reject);
  });
}

function buildComponentList() {
  const host = $('componentList');
  if (!state.components.size) { host.textContent = 'No components in this file.'; return; }
  host.innerHTML = '';
  state.components.forEach((mesh, name) => {
    const extras = mesh.userData || {};
    const mat = mesh.material;
    const colour = mat && mat.color ? `#${mat.color.getHexString()}` : '#888';
    const prov = extras.provenance ? `<span class="pill ${extras.provenance}">${extras.provenance}</span>` : '';
    const row = el('div', { class: 'comp' },
      el('input', { type: 'checkbox', checked: 'checked',
        onchange: (e) => { mesh.visible = e.target.checked; } }),
      el('span', { class: 'swatch' }),
      el('span', {}, name.replace(/_/g, ' ')),
      prov);
    row.querySelector('.swatch').style.background = colour;
    row.addEventListener('click', (e) => {
      if (e.target.tagName === 'INPUT') return;
      selectComponent(mesh);
    });
    host.append(row);
  });
}

let selected = null;
function selectComponent(mesh) {
  if (selected && selected.material) {
    if (Array.isArray(selected.material)) selected.material.forEach((m) => m.emissive?.setHex(0x000000));
    else selected.material.emissive?.setHex(0x000000);
  }
  selected = mesh;
  if (!mesh) return;
  const m = Array.isArray(mesh.material) ? mesh.material[0] : mesh.material;
  m.emissive?.setHex(0x2a1f08);
  const b = new THREE.Box3().setFromObject(mesh);
  const s = b.getSize(new THREE.Vector3());
  status(`Component "${mesh.name}"  size ${s.x.toFixed(2)} x ${s.y.toFixed(2)} x ${s.z.toFixed(2)} mm  ` +
         `kind=${mesh.userData?.kind || '?'} material=${mesh.userData?.material_id || '?'}`);
}

function applyMode(mode) {
  state.mode = mode;
  state.components.forEach((mesh) => {
    const m = mesh.material;
    const mats = Array.isArray(m) ? m : [m];
    mats.forEach((mm) => {
      if (!mm) return;
      if (mode === 'wireframe') { mm.wireframe = true; mm.transmission = 0; mm.opacity = 1; mm.transparent = false; }
      else if (mode === 'solid') { mm.wireframe = false; mm.transmission = 0; mm.transparent = false; }
      else { mm.wireframe = false; mm.transmission = mesh.userData?.material_type === 'gem' ? 1 : (mm.transmission || 0); }
      mm.needsUpdate = true;
    });
  });
}

function updateHud() {
  const box = new THREE.Box3().setFromObject(modelRoot);
  const hud = $('hud');
  if (box.isEmpty()) { hud.style.display = 'none'; return; }
  const s = box.getSize(new THREE.Vector3());
  hud.style.display = 'block';
  hud.innerHTML = `bounding box (mm)<br><b>${s.x.toFixed(2)} &times; ${s.y.toFixed(2)} &times; ${s.z.toFixed(2)}</b>` +
    `<br>components: ${state.components.size}`;
}

const VIEWS = {
  front: [0, 0, 1], back: [0, 0, -1], left: [-1, 0, 0], right: [1, 0, 0],
  top: [0, 1, 0], bottom: [0, -1, 0], iso: [0.62, 0.45, 0.72],
};
function setView(name) {
  const box = new THREE.Box3().setFromObject(modelRoot);
  if (box.isEmpty()) return;
  const center = box.getCenter(new THREE.Vector3());
  const size = box.getSize(new THREE.Vector3());
  const maxDim = Math.max(size.x, size.y, size.z);
  const dist = maxDim / (2 * Math.tan((camera.fov * Math.PI) / 360)) * 2.0;
  const dir = new THREE.Vector3(...(VIEWS[name] || VIEWS.iso)).normalize();
  camera.position.copy(center.clone().add(dir.multiplyScalar(dist)));
  camera.up.set(0, 1, 0);
  if (name === 'top') camera.up.set(0, 0, -1);
  if (name === 'bottom') camera.up.set(0, 0, 1);
  controls.target.copy(center);
  camera.lookAt(center);
  controls.update();
}

/* ---------------------------------------------------------------- measure */
const raycaster = new THREE.Raycaster();
const pointer = new THREE.Vector2();
renderer.domElement.addEventListener('click', (ev) => {
  if (!state.measureMode) return;
  const rect = renderer.domElement.getBoundingClientRect();
  pointer.x = ((ev.clientX - rect.left) / rect.width) * 2 - 1;
  pointer.y = -((ev.clientY - rect.top) / rect.height) * 2 + 1;
  raycaster.setFromCamera(pointer, camera);
  const hits = raycaster.intersectObject(modelRoot, true);
  if (!hits.length) return;
  const p = hits[0].point.clone();
  state.measurePts.push(p);
  if (state.measurePts.length === 2) {
    const [a, b] = state.measurePts;
    const d = a.distanceTo(b);
    if (state.measureLine) scene.remove(state.measureLine);
    const geo = new THREE.BufferGeometry().setFromPoints([a, b]);
    state.measureLine = new THREE.Line(geo, new THREE.LineBasicMaterial({ color: 0xffcc55 }));
    scene.add(state.measureLine);
    status(`Measurement: ${d.toFixed(3)} mm   (${a.toArray().map((v) => v.toFixed(2))} → ${b.toArray().map((v) => v.toFixed(2))})`, true);
    state.measurePts = [];
  } else {
    status('Measure: pick the second point');
  }
});

/* ------------------------------------------------------------------ UI wiring */
function setBusy(btn, busy, label) {
  btn.disabled = busy;
  if (label) btn.dataset.label = btn.dataset.label || btn.textContent;
  btn.textContent = busy ? 'Working…' : (btn.dataset.label || btn.textContent);
}

async function init() {
  const health = await api('/api/health');
  $('capabilityBadge').textContent = health.capabilities.occt_brep ? 'OCCT B-rep' : 'mesh only';
  $('capabilityBadge').title = JSON.stringify(health.capabilities, null, 2);
  const mats = await api('/api/materials');
  const metalSel = $('metalSelect');
  mats.metals.forEach((m) => metalSel.append(el('option', { value: m.id }, `${m.name}`)));
  metalSel.value = 'gold_18k_yellow';
  const gemSel = $('gemSelect');
  mats.gemstones.forEach((g) => gemSel.append(el('option', { value: g.id }, g.name)));
  gemSel.value = 'diamond';
  const cuts = await api('/api/gems/cuts');
  const cutSel = $('cutSelect');
  cuts.cuts.forEach((c) => cutSel.append(el('option', { value: c.id },
    `${c.name}${c.confidence === 'low' ? ' (low conf.)' : ''}`)));
  cutSel.value = 'round_brilliant';
  const profs = await api('/api/manufacturing/profiles');
  const mfg = $('mfgProfile');
  profs.profiles.forEach((p) => mfg.append(el('option', { value: p.id }, p.name)));
  await refreshProjects();
  status(`Engine ready: OCCT=${health.capabilities.occt_brep}, materials ${health.material_dataset_version}`);
}

async function refreshProjects() {
  const list = await api('/api/projects');
  const sel = $('projectList');
  sel.innerHTML = '';
  list.projects.forEach((p) => sel.append(el('option', { value: p.id },
    `${p.name} · v${p.versions} · ${p.id}`)));
  if (list.projects.length && !state.projectId) {
    sel.value = list.projects[0].id;
    await selectProject(list.projects[0].id);
  }
}

async function selectProject(pid) {
  state.projectId = pid;
  const meta = await api(`/api/projects/${pid}`);
  state.version = meta.current_version;
  state.imageCount = (meta.images || []).length;
  $('projectMeta').textContent = `${meta.id} · ${meta.versions.length} version(s) · updated ${meta.updated_at}`;
  renderHistory(meta.history);
  ['btnUpload', 'btnAnalyse'].forEach((b) => ($(b).disabled = false));
  if (meta.current_version) {
    enableModelButtons(true);
    await loadVersion(meta.current_version);
  }
}

function enableModelButtons(on) {
  const veil = document.getElementById('btnOpenwork');
  if (veil) veil.disabled = !on;
  ['btnBuild', 'btnResize', 'btnValidate', 'btnRepair', 'btnPhysics',
   'btnManufacture', 'btnExport', 'btnFamily'].forEach((b) => ($(b).disabled = !on));
}

async function loadVersion(v) {
  state.version = v;
  await loadGLB(`/api/projects/${state.projectId}/glb/${v}`);
  const rep = await api(`/api/projects/${state.projectId}/report/${v}`);
  const reports = rep.reports || {};
  if (reports['quality_control.json']) renderQC(reports['quality_control.json']);
  if (reports['engineering.json']) renderEngineering(reports['engineering.json']);
  const man = Object.keys(reports).filter((k) => k.startsWith('manufacturing_'));
  if (man.length) renderManufacturing(man.map((k) => reports[k]));
  status(`Loaded version v${v} (${state.components.size} components)`);
}

function specFromForm() {
  return {
    size_system: $('sizeSystem').value,
    size_value: $('sizeValue').value,
    band_profile: $('bandProfile').value,
    band_width_mm: parseFloat($('bandWidth').value),
    band_thickness_mm: parseFloat($('bandThick').value),
    metal_id: $('metalSelect').value,
    head: $('headStyle').value,
    gem_cut: $('cutSelect').value,
    gem_id: $('gemSelect').value,
    carat: parseFloat($('carat').value) || null,
    prong_count: parseInt($('prongCount').value, 10),
  };
}

/* ------------------------------------------------------------------ actions */
$('btnCreate').addEventListener('click', async () => {
  try {
    const meta = await api('/api/projects', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: $('projectName').value || 'Untitled' }),
    });
    await refreshProjects();
    $('projectList').value = meta.id;
    await selectProject(meta.id);
    status(`Project ${meta.id} created`);
  } catch (e) { fail(e); }
});

$('btnRefresh').addEventListener('click', () => refreshProjects().catch(fail));
$('projectList').addEventListener('change', (e) => selectProject(e.target.value).catch(fail));

$('btnUpload').addEventListener('click', async () => {
  const files = $('fileInput').files;
  if (!files.length) { status('Choose one or more photographs first'); return; }
  try {
    for (const f of files) {
      const fd = new FormData();
      fd.append('file', f);
      await api(`/api/projects/${state.projectId}/images`, { method: 'POST', body: fd });
    }
    status(`${files.length} image(s) uploaded and hashed`);
  } catch (e) { fail(e); }
});

$('btnAnalyse').addEventListener('click', async () => {
  const btn = $('btnAnalyse');
  setBusy(btn, true);
  try {
    const out = await api(`/api/projects/${state.projectId}/analyse`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        ring_size_system: $('refSizeSystem').value,
        ring_size_value: $('refSizeValue').value,
        images: null,
      }),
    });
    renderAnalysis(out);
  } catch (e) { fail(e); } finally { setBusy(btn, false); }
});

$('btnBuild').addEventListener('click', async () => {
  const btn = $('btnBuild');
  setBusy(btn, true);
  try {
    const out = await api(`/api/projects/${state.projectId}/model`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ spec: specFromForm() }),
    });
    state.lastBuild = out;
    enableModelButtons(true);
    renderModelSummary(out);
    await loadVersion(out.version);
    status(`Built v${out.version} in ${out.summary.build_seconds}s · ` +
           `${out.summary.components} components · ${out.summary.mass_g} g`);
  } catch (e) { fail(e); } finally { setBusy(btn, false); }
});

/* openwork veil: a different family - pierced sheet, built from the photo's
   measured bell aspect + the declared size. Real geometry, not a texture. */
$('btnOpenwork').addEventListener('click', async () => {
  const btn = $('btnOpenwork');
  const pid = state.projectId;
  if (!pid) return;
  setBusy(btn, true, 'Building veil...');
  try {
    const out = await api(`/api/projects/${pid}/openwork`, {
      method: 'POST',
      body: JSON.stringify({
        from_photo: (state.imageCount || 0) > 0,
        size_system: $('sizeSystem').value,
        size_value: $('sizeValue').value,
        params: { mesh_quality: 'standard' },
      }),
    });
    state.lastBuild = out;
    enableModelButtons(true);
    renderModelSummary(out);
    if (out.derivation) renderDerivation(out.derivation);
    await loadVersion(out.version);
    status(`Veil v${out.version}: ${out.summary.mass_g} g in ${out.summary.build_seconds}s` +
           (out.derivation ? ` · bell aspect ${out.derivation.from_photograph.bell_aspect}` : ''));
  } catch (e) { fail(e); } finally { setBusy(btn, false); }
});

function renderDerivation(d) {
  const rows = [];
  for (const [k, v] of Object.entries(d.from_photograph || {})) rows.push([`photo · ${k}`, v]);
  for (const [k, v] of Object.entries(d.computed || {})) rows.push([`derived · ${k}`, v]);
  for (const [k, v] of Object.entries(d.from_declared_assumption || {})) rows.push([`assumed · ${k}`, v]);
  const host = $('provenance');
  if (!host) return;
  host.innerHTML = `<h4>Where the numbers came from</h4>` +
    rows.map(([k, v]) => `<div class="kv"><span>${k}</span><b>${String(v)}</b></div>`).join('') +
    `<p class="hint">Only the bell aspect ratio comes from the photograph. Everything
     else is a declared choice and is listed as such.</p>`;
}

$('btnResize').addEventListener('click', async () => {
  const btn = $('btnResize');
  setBusy(btn, true);
  try {
    const out = await api(`/api/projects/${state.projectId}/resize`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        version: state.version, size_system: $('sizeSystem').value,
        size_value: $('sizeValue').value,
      }),
    });
    await loadVersion(out.version);
    $('qcReport').innerHTML = '';
    $('qcReport').append(renderResize(out.resize));
    status(`Resized to ${JSON.stringify(out.resize.to)} in v${out.version} · mass change ` +
           `${out.resize.mass_delta_g} g`);
  } catch (e) { fail(e); } finally { setBusy(btn, false); }
});

$('btnFamily').addEventListener('click', async () => {
  try {
    const out = await api(`/api/projects/${state.projectId}/family`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ version: state.version, system: 'us', values: [4, 5, 6, 7, 8, 9, 10],
        build_geometry: false }),
    });
    const t = el('table', {}, el('tr', {}, el('th', {}, 'US'), el('th', {}, 'Ø mm'),
      el('th', {}, 'circ mm'), el('th', {}, 'UK'), el('th', {}, 'EU')));
    out.family.forEach((r) => t.append(el('tr', {},
      el('td', {}, String(r.us)), el('td', {}, r.inner_diameter_mm.toFixed(2)),
      el('td', {}, r.inner_circumference_mm.toFixed(2)), el('td', {}, String(r.uk)),
      el('td', {}, String(r.eu)))));
    $('qcReport').innerHTML = '';
    $('qcReport').append(el('div', { class: 'hint' }, 'One design, seven sizes (parametric rebuild):'), t);
  } catch (e) { fail(e); }
});

$('btnValidate').addEventListener('click', async () => {
  const btn = $('btnValidate');
  setBusy(btn, true);
  try {
    const out = await api(`/api/projects/${state.projectId}/validate`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ version: state.version, min_wall_mm: 0.4 }),
    });
    renderQC(out.qc);
    status(`QC verdict: ${out.qc.verdict} (${out.qc.summary.pass}/${out.qc.summary.total} checks pass)`);
  } catch (e) { fail(e); } finally { setBusy(btn, false); }
});

$('btnRepair').addEventListener('click', async () => {
  const btn = $('btnRepair');
  setBusy(btn, true);
  try {
    const out = await api(`/api/projects/${state.projectId}/repair`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ version: state.version, target: 'metal' }),
    });
    const r = out.repair;
    $('qcReport').innerHTML = '';
    $('qcReport').append(el('div', { class: 'hint' },
      `${r.repairs.length} repair(s) applied · remaining failures: ` +
      `${(r.revalidation.failing || []).join(', ') || 'none'}`));
    const t = el('table', {}, el('tr', {}, el('th', {}, 'defect'), el('th', {}, 'method'),
      el('th', {}, 'removed'), el('th', {}, 'added')));
    r.repairs.forEach((x) => t.append(el('tr', {}, el('td', {}, x.defect),
      el('td', {}, x.method), el('td', {}, String(x.removed_faces)),
      el('td', {}, String(x.added_faces)))));
    $('qcReport').append(t);
    status('Repair session recorded (model version not overwritten)');
  } catch (e) { fail(e); } finally { setBusy(btn, false); }
});

$('btnPhysics').addEventListener('click', async () => {
  const btn = $('btnPhysics');
  setBusy(btn, true);
  try {
    const out = await api(`/api/projects/${state.projectId}/physics`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ version: state.version }),
    });
    renderEngineering({ engineering: out.engineering });
    status('Engineering report computed (closed-form screening, no FEA)');
  } catch (e) { fail(e); } finally { setBusy(btn, false); }
});

$('btnManufacture').addEventListener('click', async () => {
  const btn = $('btnManufacture');
  setBusy(btn, true);
  try {
    const out = await api(`/api/projects/${state.projectId}/manufacture`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ version: state.version, profile: $('mfgProfile').value }),
    });
    renderManufacturing([out.assessment]);
    status(`Manufacturing verdict: ${out.assessment.verdict}`);
  } catch (e) { fail(e); } finally { setBusy(btn, false); }
});

$('btnExport').addEventListener('click', async () => {
  const btn = $('btnExport');
  setBusy(btn, true);
  status('Exporting, verifying every file with an independent reader…', true);
  try {
    const out = await api(`/api/projects/${state.projectId}/export`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ version: state.version, render: true }),
    });
    renderExport(out);
    renderQC(out.quality_control_full || { summary: out.quality_control, verdict: out.qc_verdict,
      checks: {}, blocking_issues: [] });
    status(`Export complete · QC ${out.qc_verdict} · release level ` +
           `${out.release_level.current_level}/5 · package ${(out.package.bytes / 1024).toFixed(0)} KB`);
  } catch (e) { fail(e); } finally { setBusy(btn, false); }
});

$('btnCompare').addEventListener('click', async () => {
  try {
    const meta = await api(`/api/projects/${state.projectId}`);
    if (meta.versions.length < 2) { status('Need at least two versions to compare'); return; }
    const a = meta.versions[meta.versions.length - 2].version;
    const b = meta.versions[meta.versions.length - 1].version;
    const out = await api(`/api/projects/${state.projectId}/compare/${a}/${b}`);
    const t = el('table', {}, el('tr', {}, el('th', {}, 'key'), el('th', {}, `v${a}`),
      el('th', {}, `v${b}`)));
    Object.entries(out.changed).forEach(([k, v]) => t.append(el('tr', {},
      el('td', {}, k), el('td', { class: 'mono' }, JSON.stringify(v.a)),
      el('td', { class: 'mono' }, JSON.stringify(v.b)))));
    $('qcReport').innerHTML = '';
    $('qcReport').append(el('div', { class: 'hint' },
      `mass delta ${out.mass_delta_g} g between v${a} and v${b}`), t);
  } catch (e) { fail(e); }
});

/* ------------------------------------------------------------------ renderers */
function renderAnalysis(out) {
  const spec = out.spec;
  const host = $('analysisOut');
  host.innerHTML = '';
  const q = spec.images[0]?.segmentation_quality || {};
  const rows = [
    ['category', `${spec.category} (conf ${spec.category_confidence.toFixed(2)})`],
    ['scale', spec.scale.mm_per_px ? `${spec.scale.mm_per_px} mm/px` : 'UNKNOWN'],
    ['segmentation', `${(q.foreground_fraction * 100).toFixed(1)}% foreground, score ${q.score}`],
  ];
  const kv = el('div', { class: 'kv' });
  rows.forEach(([k, v]) => { kv.append(el('div', {}, k), el('div', {}, v)); });
  host.append(kv);
  const t = el('table', {}, el('tr', {}, el('th', {}, 'measurement'), el('th', {}, 'value'),
    el('th', {}, 'provenance')));
  spec.measurements.slice(0, 9).forEach((m) => t.append(el('tr', {},
    el('td', {}, m.name), el('td', { class: 'mono' }, `${m.value} ${m.units}`),
    el('td', {}, el('span', { class: `pill ${m.provenance}` }, m.provenance)))));
  host.append(el('h2', {}, 'Extracted measurements'), t);
  if (spec.unknowns.length) {
    host.append(el('h2', {}, 'Unknown / not measurable'),
      el('div', { class: 'hint' }, spec.unknowns.slice(0, 4).map((u) => `• ${u}`).join('\n')));
  }
  host.append(el('div', { class: 'hint' },
    `Derived: ${out.ring_conversion.derived.join('; ') || 'nothing'}`));
  // prefill the form from the reconstruction
  const rs = out.ring_conversion.ring_spec;
  if (rs.size_system) $('sizeSystem').value = rs.size_system === 'mm_diameter' ? 'mm_diameter' : rs.size_system;
  if (rs.size_value !== undefined) $('sizeValue').value = rs.size_value;
  if (rs.gem_width_mm) {
    status(`Reconstruction suggests a ${rs.gem_width_mm} mm centre stone and size ` +
           `${rs.size_value} ${rs.size_system}`);
  }
}

function renderModelSummary(out) {
  const s = out.summary;
  const kv = el('div', { class: 'kv' });
  Object.entries({
    version: `v${out.version}`, build: `${s.build_seconds}s`, components: s.components,
    mass: `${s.mass_g} g`, 'metal fuse': s.fuse_ok ? 'single solid' : 'FAILED (see warnings)',
    size: `${s.size.inner_diameter_mm.toFixed(2)} mm Ø (US ${s.size.us}, EU ${s.size.eu})`,
  }).forEach(([k, v]) => kv.append(el('div', {}, k), el('div', {}, String(v))));
  $('modelSummary').innerHTML = '';
  $('modelSummary').append(kv);
  if (s.warnings?.length) {
    $('modelSummary').append(el('div', { class: 'hint', html: s.warnings.map((w) => `⚠ ${w}`).join('<br>') }));
  }
}

function renderQC(qc) {
  const host = $('qcReport');
  host.innerHTML = '';
  const sum = qc.summary;
  host.append(el('div', {},
    el('span', { class: `pill ${qc.verdict}` }, qc.verdict),
    ` ${sum.pass}/${sum.total} pass · ${sum.fail} fail · ${sum.blocking_failures} blocking`));
  if (qc.blocking_issues?.length) {
    host.append(el('div', { class: 'hint', html: qc.blocking_issues.map((b) => `⛔ ${b}`).join('<br>') }));
  }
  const t = el('table', {}, el('tr', {}, el('th', {}, 'check'), el('th', {}, 'value'),
    el('th', {}, 'status')));
  Object.entries(qc.checks || {}).forEach(([body, rows]) => {
    rows.forEach((r) => {
      if (r.status === 'PASS' && !['watertight', 'wall_thickness', 'self_intersection',
        'single_solid_fuse', 'gem_metal_interference'].includes(r.id)) return;
      const val = typeof r.measured === 'number' ? r.measured : JSON.stringify(r.measured)?.slice(0, 28);
      t.append(el('tr', {}, el('td', {}, `${r.id}`), el('td', { class: 'mono' }, String(val)),
        el('td', {}, el('span', { class: `pill ${r.status}` }, r.status))));
    });
  });
  host.append(t);
  const th = (qc.checks?.metal || []).find((r) => r.id === 'wall_thickness');
  if (th?.evidence?.available) {
    host.append(el('div', { class: 'hint' },
      `wall thickness: min ${th.evidence.min_mm} mm · p05 ${th.evidence.p05_mm} mm · ` +
      `median ${th.evidence.median_mm} mm (ray cast, ${th.evidence.samples} samples)`));
  }
}

function renderResize(r) {
  const host = el('div', {});
  host.append(el('div', { class: 'hint' },
    `Resize ${JSON.stringify(r.from)} → ${JSON.stringify(r.to)} (${r.method})`));
  host.append(el('div', { class: 'hint', html:
    `<b>preserved:</b> ${r.unchanged.join(', ') || '—'}<br>` +
    `<b>changed:</b> ${r.changed.join(', ') || '—'}<br>` +
    `<b>mass:</b> ${r.mass_g_before} → ${r.mass_g_after} g (${r.mass_delta_g >= 0 ? '+' : ''}${r.mass_delta_g} g)` }));
  return host;
}

function renderManufacturing(list) {
  const host = $('mfgReport');
  host.innerHTML = '';
  list.forEach((a) => {
    host.append(el('div', { style: 'margin-bottom:10px' },
      el('div', {}, el('span', { class: `pill ${a.verdict}` }, a.verdict), ' ',
        el('b', {}, a.profile?.name || a.profile?.id || '')),
      el('div', { class: 'hint' }, a.profile?.source || '')));
    const t = el('table', {}, el('tr', {}, el('th', {}, 'check'), el('th', {}, 'measured'),
      el('th', {}, 'limit'), el('th', {}, 'status')));
    (a.checks || []).forEach((c) => t.append(el('tr', {},
      el('td', {}, c.check),
      el('td', { class: 'mono' }, typeof c.measured === 'number' ? c.measured.toFixed(3)
        : JSON.stringify(c.measured)?.slice(0, 20)),
      el('td', { class: 'mono' }, typeof c.limit === 'number' ? c.limit : String(c.limit ?? '—')),
      el('td', {}, el('span', { class: `pill ${c.status}` }, c.status)))));
    host.append(t);
  });
}

function renderEngineering(rep) {
  const e = rep.engineering || rep;
  const host = $('engReport');
  host.innerHTML = '';
  const mp = e.mass_properties || {};
  const band = e.band_screening || {};
  const prong = e.prong_screening || {};
  const rows = {
    'metal volume': `${mp.metal_volume_mm3} mm³`,
    'metal mass': `${mp.metal_mass_g} g`,
    'total carat': mp.total_carat,
    'band stress': `${band.max_stress_mpa} MPa (SF ${band.safety_factor_vs_yield})`,
    'prong stress': `${prong.max_stress_mpa} MPa`,
    'stone retention': `${((e.stone_retention || {}).coverage_fraction || 0) * 100}% girdle coverage`,
    'thermal ΔØ (30 K)': `${(e.thermal || {}).delta_diameter_mm} mm`,
    FEA: (e.fea || {}).status,
  };
  const kv = el('div', { class: 'kv' });
  Object.entries(rows).forEach(([k, v]) => kv.append(el('div', {}, k), el('div', {}, String(v))));
  host.append(kv, el('div', { class: 'hint' }, 'Closed-form screening only. No FEA was run.'));
}

function renderExport(out) {
  const host = $('filesReport');
  host.innerHTML = '';
  host.append(el('div', {}, el('span', { class: `pill ${out.qc_verdict}` }, out.qc_verdict),
    ` release level ${out.release_level.current_level}/5`));
  const t = el('table', {}, el('tr', {}, el('th', {}, 'file'), el('th', {}, 'format'),
    el('th', {}, 'verified'), el('th', {}, 'size')));
  out.manifest.forEach((f) => {
    const v = f.verification || {};
    const ok = v.ok === undefined ? '—' : (v.ok ? 'YES' : 'NO');
    t.append(el('tr', {},
      el('td', {}, f.download ? el('a', { href: f.download, download: '' }, f.name)
        : f.name),
      el('td', {}, f.format || f.kind || ''),
      el('td', {}, el('span', { class: `pill ${ok === 'YES' ? 'PASS' : ok === 'NO' ? 'FAIL' : 'NA'}` }, ok)),
      el('td', { class: 'mono' }, `${(f.bytes / 1024).toFixed(0)} KB`)));
  });
  host.append(t);
  host.append(el('div', { class: 'hint', html:
    `package: <a href="${out.package.download}">${out.package.download.split('/').pop()}</a> ` +
    `(${(out.package.bytes / 1024).toFixed(0)} KB)` }));
  const man = out.manufacturing || {};
  const lines = Object.entries(man).map(([k, v]) =>
    `${k}: ${v.verdict} (${v.checks.map((c) => c[0] + '=' + c[1]).join(', ')})`);
  host.append(el('div', { class: 'hint', html: lines.join('<br>') }));
  host.append(el('div', { class: 'hint' }, out.release_level.statement));
}

function renderHistory(history) {
  $('history').innerHTML = (history || []).slice(-14).reverse()
    .map((h) => `<div class="mono">${h.at.slice(11, 19)} ${h.action} ${h.detail || ''}</div>`).join('');
}

/* ---------------------------------------------------------------- view bar */
document.querySelectorAll('#viewbar [data-view]').forEach((b) =>
  b.addEventListener('click', () => setView(b.dataset.view)));
$('btnReset').addEventListener('click', () => { frameObject(modelRoot); updateHud(); });
$('btnWire').addEventListener('click', () => applyMode(state.mode === 'wireframe' ? 'material' : 'wireframe'));
$('btnMaterial').addEventListener('click', () => applyMode('material'));
$('btnBBox').addEventListener('click', () => {
  state.bboxHelpers.forEach((h) => scene.remove(h));
  state.bboxHelpers = [];
  const box = new THREE.Box3().setFromObject(modelRoot);
  if (box.isEmpty()) return;
  const helper = new THREE.Box3Helper(box, 0xd8b25e);
  scene.add(helper);
  state.bboxHelpers.push(helper);
  const s = box.getSize(new THREE.Vector3());
  status(`Bounding box: ${s.x.toFixed(2)} × ${s.y.toFixed(2)} × ${s.z.toFixed(2)} mm`, true);
});
$('btnMeasure').addEventListener('click', () => {
  state.measureMode = !state.measureMode;
  $('btnMeasure').style.color = state.measureMode ? '#d8b25e' : '';
  status(state.measureMode ? 'Measure mode ON: click two surface points' : 'Measure mode OFF');
});
$('btnShot').addEventListener('click', () => {
  renderer.render(scene, camera);
  const a = document.createElement('a');
  a.href = renderer.domElement.toDataURL('image/png');
  a.download = `jewelforge_${state.projectId || 'model'}_v${state.version || 0}.png`;
  a.click();
  status('Screenshot saved from the live WebGL canvas');
});
$('btnFull').addEventListener('click', () => {
  if (!document.fullscreenElement) $('viewport').requestFullscreen();
  else document.exitFullscreen();
});
$('clipSlider').addEventListener('input', (e) => {
  const v = Number(e.target.value);
  if (v >= 100) {
    renderer.clippingPlanes = [];
    state.components.forEach((m) => { m.material.clippingPlanes = []; m.material.needsUpdate = true; });
    return;
  }
  const box = new THREE.Box3().setFromObject(modelRoot);
  const center = box.getCenter(new THREE.Vector3());
  const size = box.getSize(new THREE.Vector3());
  const pos = box.min.z + (size.z * v) / 100;
  state.clipPlane = new THREE.Plane(new THREE.Vector3(0, 0, -1), pos);
  renderer.clippingPlanes = [state.clipPlane];
  renderer.localClippingEnabled = true;
  status(`Cross-section at z=${pos.toFixed(2)} mm (clipping plane, not a real cut solid)`);
});
$('btnImport').addEventListener('click', () => $('importInput').click());
$('importInput').addEventListener('change', async (e) => {
  const f = e.target.files[0];
  if (!f) return;
  try {
    clearModel();
    const buf = await f.arrayBuffer();
    if (f.name.endsWith('.glb') || f.name.endsWith('.gltf')) {
      await new Promise((res, rej) => new GLTFLoader().parse(buf, '', (g) => {
        g.scene.traverse((o) => { if (o.isMesh) { o.castShadow = true; state.components.set(o.name, o); } });
        modelRoot.add(g.scene); res();
      }, rej));
    } else if (f.name.endsWith('.obj')) {
      const g = new OBJLoader().parse(new TextDecoder().decode(buf));
      g.traverse((o) => { if (o.isMesh) { o.material = new THREE.MeshStandardMaterial({ color: 0xd8b25e, metalness: 1, roughness: 0.2 }); o.castShadow = true; state.components.set(o.name || `obj_${state.components.size}`, o); } });
      modelRoot.add(g);
    } else if (f.name.endsWith('.stl')) {
      const geo = new STLLoader().parse(buf);
      const m = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color: 0xd8b25e, metalness: 1, roughness: 0.25 }));
      m.name = 'imported_stl'; m.castShadow = true;
      state.components.set('imported_stl', m); modelRoot.add(m);
    }
    buildComponentList(); frameObject(modelRoot); updateHud();
    status(`Imported ${f.name} (${state.components.size} meshes). STL carries no materials.`);
  } catch (err) { fail(err); }
});

function onResize() {
  renderer.setSize(host.clientWidth, host.clientHeight);
  camera.aspect = host.clientWidth / host.clientHeight;
  camera.updateProjectionMatrix();
}
window.addEventListener('resize', onResize);

function animate() {
  requestAnimationFrame(animate);
  controls.update();
  renderer.render(scene, camera);
}
animate();
init().catch(fail);
