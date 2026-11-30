import * as THREE from '/vendor/three-bundle.js';
import {
  OrbitControls,
  GLTFLoader,
  OBJLoader,
  STLLoader,
  RoomEnvironment,
} from '/vendor/three-bundle.js';

// ---------------------------------------------------------------------------
// Application State
// ---------------------------------------------------------------------------
const state = {
  catalog: null,
  materialsById: {},
  projects: [],
  activeProjectId: null,
  activeVersion: null,
  displayMode: 'pbr',
  selectedCompId: null,
  measureMode: false,
  measurePoints: [],
  turntable: false,
  showBBox: false,
};

// ---------------------------------------------------------------------------
// Three.js PBR Studio Viewport Setup
// ---------------------------------------------------------------------------
const container = document.getElementById('viewerContainer');
const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.setSize(container.clientWidth, container.clientHeight);
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.25;
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.localClippingEnabled = true;
container.appendChild(renderer.domElement);

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x131720);

// High-dynamic-range studio softbox environment for realistic gold/platinum/gemstone reflections
const pmrem = new THREE.PMREMGenerator(renderer);
const envScene = new RoomEnvironment();
// Add bright jewelry-studio overhead & side softbox panels to RoomEnvironment
const softboxMat = new THREE.MeshBasicMaterial({ color: new THREE.Color(4.5, 4.4, 4.1) });
const warmSoftbox = new THREE.MeshBasicMaterial({ color: new THREE.Color(3.6, 3.1, 2.5) });
const coolSoftbox = new THREE.MeshBasicMaterial({ color: new THREE.Color(2.6, 3.1, 4.0) });

const topPanel = new THREE.Mesh(new THREE.PlaneGeometry(14, 14), softboxMat);
topPanel.position.set(0, 8, 0);
topPanel.rotation.x = Math.PI / 2;
envScene.add(topPanel);

const leftPanel = new THREE.Mesh(new THREE.PlaneGeometry(8, 6), warmSoftbox);
leftPanel.position.set(-9, 3, 4);
leftPanel.lookAt(0, 0, 0);
envScene.add(leftPanel);

const rightPanel = new THREE.Mesh(new THREE.PlaneGeometry(8, 6), coolSoftbox);
rightPanel.position.set(9, 4, -3);
rightPanel.lookAt(0, 0, 0);
envScene.add(rightPanel);

const studioEnvRT = pmrem.fromScene(envScene, 0.03);
scene.environment = studioEnvRT.texture;
envScene.dispose();

const camera = new THREE.PerspectiveCamera(36, container.clientWidth / container.clientHeight, 0.1, 1000);
camera.position.set(24, 18, 32);

const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.dampingFactor = 0.07;

// Studio key, fill, rim lights + shadow ground plane
const keyLight = new THREE.DirectionalLight(0xfff8ee, 2.2);
keyLight.position.set(18, 32, 22);
keyLight.castShadow = true;
keyLight.shadow.mapSize.set(1024, 1024);
keyLight.shadow.camera.near = 2;
keyLight.shadow.camera.far = 100;
const dCam = 25;
keyLight.shadow.camera.left = -dCam;
keyLight.shadow.camera.right = dCam;
keyLight.shadow.camera.top = dCam;
keyLight.shadow.camera.bottom = -dCam;
scene.add(keyLight);

const rimLight = new THREE.DirectionalLight(0xdbe8ff, 1.1);
rimLight.position.set(-20, 14, -18);
scene.add(rimLight);

const groundPlane = new THREE.Mesh(
  new THREE.CircleGeometry(45, 64),
  new THREE.MeshStandardMaterial({ color: 0x181d28, roughness: 0.72, metalness: 0.08 })
);
groundPlane.rotation.x = -Math.PI / 2;
groundPlane.position.y = -12;
groundPlane.receiveShadow = true;
scene.add(groundPlane);

const gridHelper = new THREE.GridHelper(60, 30, 0x2f3a4f, 0x1e2534);
gridHelper.position.y = -11.98;
scene.add(gridHelper);

// Dynamic groups
const modelRoot = new THREE.Group();
scene.add(modelRoot);

let bboxHelper = null;
const measureGroup = new THREE.Group();
scene.add(measureGroup);

// Interactive cross-section clipping plane
const clipPlane = new THREE.Plane(new THREE.Vector3(-1, 0, 0), 0);
let activeClipPlanes = [];

const raycaster = new THREE.Raycaster();
const pointer = new THREE.Vector2();
const gltfLoader = new GLTFLoader();
const objLoader = new OBJLoader();
const stlLoader = new STLLoader();

const componentMeshMap = new Map(); // component_id -> Mesh
const originalMaterials = new Map(); // Mesh -> Material

function resizeViewer() {
  const w = container.clientWidth;
  const h = container.clientHeight;
  if (w <= 0 || h <= 0) return;
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
  renderer.setSize(w, h);
}
window.addEventListener('resize', resizeViewer);

function animate() {
  requestAnimationFrame(animate);
  if (state.turntable) {
    modelRoot.rotation.y += 0.008;
  }
  controls.update();
  renderer.render(scene, camera);
}
animate();

// ---------------------------------------------------------------------------
// Material Construction (Verified Metals & Physical Gemstones)
// ---------------------------------------------------------------------------
function makeThreeMaterial(matId) {
  const spec = state.materialsById[matId];
  if (!spec) {
    return new THREE.MeshStandardMaterial({
      color: 0xe5be5c, metalness: 1.0, roughness: 0.14, envMapIntensity: 1.5, clippingPlanes: activeClipPlanes,
    });
  }
  if (spec.category === 'metal') {
    return new THREE.MeshPhysicalMaterial({
      color: new THREE.Color(spec.color_hex),
      metalness: spec.metalness,
      roughness: spec.roughness,
      clearcoat: spec.clearcoat || 0.12,
      clearcoatRoughness: 0.08,
      envMapIntensity: 1.65,
      clippingPlanes: activeClipPlanes,
      side: THREE.DoubleSide,
    });
  }
  // Gemstone: crisp flat-shaded faceted optics (IOR, transmission, dispersion, specular)
  const isOpaque = spec.transmission < 0.05;
  return new THREE.MeshPhysicalMaterial({
    color: new THREE.Color(spec.color_hex),
    attenuationColor: new THREE.Color(spec.attenuation_hex || spec.color_hex),
    attenuationDistance: 4.5,
    metalness: 0.0,
    roughness: spec.roughness,
    ior: Math.min(2.333, spec.ior), // WebGL MeshPhysicalMaterial IOR clamp 1.0..2.333
    transmission: isOpaque ? 0.0 : spec.transmission,
    thickness: isOpaque ? 0.0 : 5.5,
    reflectivity: 1.0,
    specularIntensity: 1.0,
    dispersion: spec.dispersion ? Math.min(4.0, spec.dispersion * 45.0) : 0.0,
    iridescence: spec.id === 'opal' || spec.id === 'pearl' ? 0.8 : 0.18,
    envMapIntensity: 2.3,
    flatShading: spec.id !== 'pearl' && spec.id !== 'opal',
    clippingPlanes: activeClipPlanes,
    side: THREE.DoubleSide,
  });
}

function applyDisplayMode() {
  for (const [mesh, origMat] of originalMaterials.entries()) {
    if (state.displayMode === 'pbr') {
      origMat.wireframe = false;
      origMat.clippingPlanes = activeClipPlanes;
      mesh.material = origMat;
    } else if (state.displayMode === 'wireframe') {
      origMat.wireframe = true;
      origMat.clippingPlanes = activeClipPlanes;
      mesh.material = origMat;
    } else if (state.displayMode === 'solid') {
      mesh.material = new THREE.MeshStandardMaterial({
        color: 0xbac4d4,
        roughness: 0.55,
        metalness: 0.05,
        clippingPlanes: activeClipPlanes,
        side: THREE.DoubleSide,
      });
    }
  }
}

function clearModel() {
  while (modelRoot.children.length > 0) modelRoot.remove(modelRoot.children[0]);
  modelRoot.rotation.set(0, 0, 0);
  componentMeshMap.clear();
  originalMaterials.clear();
  if (bboxHelper) {
    scene.remove(bboxHelper);
    bboxHelper = null;
  }
  clearMeasurements();
}

function fitCameraToModel(view = 'iso') {
  const box = new THREE.Box3().setFromObject(modelRoot);
  if (box.isEmpty()) return;
  const center = box.getCenter(new THREE.Vector3());
  const size = box.getSize(new THREE.Vector3());
  const maxDim = Math.max(size.x, size.y, size.z, 5);
  const dist = maxDim * 2.15;

  // Position ground plane just beneath the model
  groundPlane.position.y = box.min.y - 0.15;
  gridHelper.position.y = box.min.y - 0.14;

  const dirs = {
    iso: [0.65, 0.52, 0.88],
    front: [0, 0.08, 1],
    back: [0, 0.08, -1],
    left: [-1, 0.08, 0],
    right: [1, 0.08, 0],
    top: [0, 1, 0.02],
    bottom: [0, -1, 0.02],
  };
  const d = new THREE.Vector3(...(dirs[view] || dirs.iso)).normalize();
  camera.position.copy(center).addScaledVector(d, dist);
  controls.target.copy(center);
  controls.update();

  document.getElementById('hudDimensions').textContent =
    `Extents (mm): X=${size.x.toFixed(2)}  Y=${size.y.toFixed(2)}  Z=${size.z.toFixed(2)}`;

  if (bboxHelper) scene.remove(bboxHelper);
  bboxHelper = new THREE.Box3Helper(box, 0xe5be5c);
  bboxHelper.visible = state.showBBox;
  scene.add(bboxHelper);
}

async function loadGLBIntoViewer(url, assemblyMeta) {
  clearModel();
  const compById = {};
  if (assemblyMeta && assemblyMeta.components) {
    for (const c of assemblyMeta.components) compById[c.component_id] = c;
  }

  return new Promise((resolve, reject) => {
    gltfLoader.load(
      url,
      (gltf) => {
        const root = gltf.scene;
        root.traverse((obj) => {
          if (obj.isMesh) {
            obj.castShadow = true;
            obj.receiveShadow = true;
            // Match component metadata by node name or parent name
            const cid = compById[obj.name]
              ? obj.name
              : (obj.parent && compById[obj.parent.name] ? obj.parent.name : obj.name);
            const meta = compById[cid];
            const matId = meta ? meta.material_id : (obj.material && obj.material.name);
            const physMat = makeThreeMaterial(matId);
            obj.material = physMat;
            obj.userData.componentId = cid;
            componentMeshMap.set(cid, obj);
            originalMaterials.set(obj, physMat);
          }
        });
        modelRoot.add(root);
        applyDisplayMode();
        fitCameraToModel('iso');
        resolve();
      },
      undefined,
      (err) => reject(err)
    );
  });
}

// ---------------------------------------------------------------------------
// 3D Measurement & Selection via Raycaster
// ---------------------------------------------------------------------------
function clearMeasurements() {
  state.measurePoints = [];
  while (measureGroup.children.length > 0) measureGroup.remove(measureGroup.children[0]);
  document.getElementById('hudMeasure').textContent = state.measureMode
    ? 'Measure Mode: Click 2 points on geometry'
    : '';
}

renderer.domElement.addEventListener('pointerdown', (ev) => {
  if (ev.button !== 0) return;
  const rect = renderer.domElement.getBoundingClientRect();
  pointer.x = ((ev.clientX - rect.left) / rect.width) * 2 - 1;
  pointer.y = -((ev.clientY - rect.top) / rect.height) * 2 + 1;
  raycaster.setFromCamera(pointer, camera);

  const meshes = Array.from(componentMeshMap.values()).filter((m) => m.visible);
  const hits = raycaster.intersectObjects(meshes, false);
  if (hits.length === 0) return;

  if (state.measureMode) {
    const pt = hits[0].point.clone();
    if (state.measurePoints.length >= 2) clearMeasurements();
    state.measurePoints.push(pt);
    const dot = new THREE.Mesh(
      new THREE.SphereGeometry(0.28, 12, 12),
      new THREE.MeshBasicMaterial({ color: 0x2ecc71 })
    );
    dot.position.copy(pt);
    measureGroup.add(dot);

    if (state.measurePoints.length === 2) {
      const [a, b] = state.measurePoints;
      const dist = a.distanceTo(b);
      const lineGeo = new THREE.BufferGeometry().setFromPoints([a, b]);
      const line = new THREE.Line(lineGeo, new THREE.LineBasicMaterial({ color: 0x2ecc71 }));
      measureGroup.add(line);
      document.getElementById('hudMeasure').textContent = `Measured Distance: ${dist.toFixed(3)} mm`;
    } else {
      document.getElementById('hudMeasure').textContent = 'Point 1 set — click Point 2 on model';
    }
    return;
  }

  const cid = hits[0].object.userData.componentId;
  if (cid) selectComponent(cid);
});

function selectComponent(cid) {
  state.selectedCompId = cid;
  for (const [id, mesh] of componentMeshMap.entries()) {
    const mat = originalMaterials.get(mesh);
    if (mat && mat.emissive) {
      mat.emissive.setHex(id === cid ? 0x33280a : 0x000000);
    }
  }
  document.querySelectorAll('.comp-row').forEach((row) => {
    row.classList.toggle('selected', row.dataset.cid === cid);
  });
}

// ---------------------------------------------------------------------------
// API Helpers & UI Population
// ---------------------------------------------------------------------------
function setLoading(show, text = 'Building CAD Geometry…') {
  const el = document.getElementById('loadingOverlay');
  el.textContent = text;
  el.classList.toggle('hidden', !show);
}

async function apiFetch(url, opts = {}) {
  const res = await fetch(url, opts);
  if (!res.ok) {
    let msg = res.statusText;
    try { const j = await res.json(); msg = j.detail || msg; } catch {}
    throw new Error(msg);
  }
  return res.json();
}

function populateSelect(id, items, valKey, labelFn, preserveFirst = false) {
  const el = document.getElementById(id);
  const firstOpt = preserveFirst && el.options.length > 0 ? el.options[0].outerHTML : '';
  el.innerHTML = firstOpt + items.map((it) => `<option value="${it[valKey]}">${labelFn(it)}</option>`).join('');
}

function renderVersionUI(ver) {
  state.activeVersion = ver;
  const pid = ver.project_id;
  const vnum = ver.version;

  document.getElementById('versionBadge').textContent = `v${String(vnum).padStart(3, '0')} · ${ver.jewelry_type}`;
  const gate = ver.release_gate;
  const gb = document.getElementById('gateBadge');
  gb.textContent = `L${gate.gate_level}: ${gate.status_label.split('—')[1]?.trim() || gate.status_label}`;
  gb.className = 'badge ' + (gate.gate_level === 5 ? 'badge-ok' : gate.gate_level >= 3 ? 'badge-warn' : 'badge-fail');

  // Load actual GLB into Three.js viewer
  const glbName = ver.exports.exports.GLB.filename;
  const glbUrl = `/api/projects/${pid}/versions/${vnum}/files/${glbName}`;
  loadGLBIntoViewer(glbUrl, ver.assembly).catch(console.error);

  // Component tree
  const tree = document.getElementById('componentTree');
  tree.innerHTML = ver.assembly.components.map((c) => `
    <div class="comp-row" data-cid="${c.component_id}">
      <span class="comp-name" title="${c.name} (${c.material_id})">${c.name}</span>
      <span class="muted">${c.volume_mm3.toFixed(1)} mm³</span>
      <button class="comp-eye" data-eye="${c.component_id}" title="Toggle Visibility">👁</button>
    </div>
  `).join('');

  tree.querySelectorAll('.comp-row').forEach((row) => {
    row.addEventListener('click', (e) => {
      if (e.target.dataset.eye) return;
      selectComponent(row.dataset.cid);
    });
  });
  tree.querySelectorAll('.comp-eye').forEach((btn) => {
    btn.addEventListener('click', () => {
      const m = componentMeshMap.get(btn.dataset.eye);
      if (m) {
        m.visible = !m.visible;
        btn.style.opacity = m.visible ? '1' : '0.35';
      }
    });
  });

  // QC Summary
  const cr = ver.validation.castable_metal_report;
  const wt = cr.wall_thickness_mm || {};
  document.getElementById('qcSummary').innerHTML = `
    <div style="margin-bottom:6px">
      <span class="badge ${ver.validation.overall_passed ? 'badge-ok' : 'badge-fail'}">
        ${ver.validation.overall_passed ? 'GEOMETRY QC PASSED' : 'DEFECTS DETECTED'}
      </span>
    </div>
    <table class="kv-table">
      <tr><td>Watertight / Manifold</td><td>${cr.is_watertight ? 'YES' : 'NO'} / ${cr.manifold3d_status}</td></tr>
      <tr><td>Castable Faces</td><td>${cr.faces.toLocaleString()}</td></tr>
      <tr><td>Open / Non-Manifold Edges</td><td>${cr.open_boundary_edges} / ${cr.non_manifold_edges}</td></tr>
      <tr><td>Wall Thickness (p5 / med / p95)</td><td>${wt.p5_mm ?? '—'} / ${wt.median_mm ?? '—'} / ${wt.p95_mm ?? '—'} mm</td></tr>
      <tr><td>Castable Volume</td><td>${cr.volume_mm3.toFixed(2)} mm³</td></tr>
      <tr><td>Euler Characteristic</td><td>${cr.euler_characteristic}</td></tr>
    </table>
  `;

  // Export links (all verified)
  const exps = ver.exports.exports;
  document.getElementById('exportLinks').innerHTML = Object.values(exps).map((ex) => {
    const href = `/api/projects/${pid}/versions/${vnum}/files/${ex.filename}`;
    return `
      <a class="export-btn" href="${href}" download="${ex.filename}" title="SHA-256: ${ex.sha256}">
        <strong>${ex.format} ${ex.verified ? '✓' : '⚠'}</strong>
        <span class="muted">${(ex.bytes / 1024).toFixed(1)} KB</span>
      </a>
    `;
  }).join('');

  // Multi-view Inspection Sheet PNG
  const ip = document.getElementById('inspectionPreview');
  if (ver.inspection_render && ver.inspection_render.filename) {
    const src = `/api/projects/${pid}/versions/${vnum}/files/${ver.inspection_render.filename}`;
    ip.innerHTML = `<a href="${src}" target="_blank"><img src="${src}" alt="Engineering 4-view inspection render" /></a>`;
  } else {
    ip.innerHTML = '<span class="muted">No inspection sheet rendered for this version.</span>';
  }

  // Engineering & Manufacturing Panel
  renderEngineeringTab(ver);
  refreshProjectListAndHistory(pid);
}

function renderEngineeringTab(ver) {
  const g = ver.release_gate;
  document.getElementById('releaseGateCard').innerHTML = `
    <h4>Industrial Release Gate</h4>
    <div style="margin-bottom:4px">
      <span class="badge ${g.gate_level === 5 ? 'badge-ok' : g.gate_level >= 3 ? 'badge-warn' : 'badge-fail'}">${g.status_label}</span>
    </div>
    <ul style="margin:4px 0 0 14px; padding:0; font-size:11px; color:var(--muted)">
      ${g.reasons.map((r) => `<li>${r}</li>`).join('')}
    </ul>
  `;

  const mass = ver.physics.mass_and_inertia;
  const mech = ver.physics.structural_mechanics;
  const therm = ver.physics.thermal_and_casting;
  const fea = ver.physics.fea_adapter;

  let mechRows = '';
  if (mech.ring_shank_analysis) {
    const r = mech.ring_shank_analysis;
    mechRows += `<tr><td>Shank Bending SF (30N)</td><td>${r.safety_factor_vs_yield}x (${r.assessment})</td></tr>`;
    mechRows += `<tr><td>Shank Pinch Deflection</td><td>${r.diametral_deflection_mm} mm</td></tr>`;
  }
  if (mech.prong_cantilever_analysis) {
    const p = mech.prong_cantilever_analysis;
    mechRows += `<tr><td>Prong Snag SF (5N)</td><td>${p.safety_factor_vs_yield}x (${p.assessment})</td></tr>`;
  }
  if (mech.articulation_clearance_analysis) {
    const a = mech.articulation_clearance_analysis;
    mechRows += `<tr><td>Link Clearance</td><td>${a.min_inter_link_surface_distance_mm} mm (${a.assessment})</td></tr>`;
  }

  document.getElementById('physicsCard').innerHTML = `
    <h4>Physics &amp; Mass (Exact Vol + Approx Analytical)</h4>
    <table class="kv-table">
      <tr><td>Metal Mass (Deduplicated)</td><td><strong>${mass.metal_mass_g.toFixed(3)} g</strong></td></tr>
      <tr><td>Gemstone Weight</td><td>${mass.gemstone_total_carats.toFixed(3)} ct (${mass.gemstone_mass_g.toFixed(3)} g)</td></tr>
      <tr><td>Total Piece Mass</td><td>${mass.total_assembly_mass_g.toFixed(3)} g</td></tr>
      ${mechRows}
      <tr><td>Casting Shrinkage Scale</td><td>${therm.recommended_pattern_scale_compensation}x</td></tr>
      <tr><td>Recommended Main Sprue</td><td>Ø ${therm.recommended_main_sprue_diameter_mm} mm</td></tr>
      <tr><td>CalculiX FEA Solver</td><td>${fea.solver_installed_in_environment ? 'Installed' : 'Deck Ready (No ccx)'}</td></tr>
    </table>
  `;

  const mfg = ver.manufacturing;
  const statusCls = (s) => (s === 'PASS' ? 'badge-ok' : s === 'FAIL' ? 'badge-fail' : s === 'WARN' ? 'badge-warn' : 'badge-info');
  document.getElementById('mfgCard').innerHTML = `
    <h4>Manufacturing: ${mfg.profile_id}</h4>
    <div class="muted" style="margin-bottom:5px">${mfg.profile_name}</div>
    ${mfg.checks.map((ck) => `
      <div class="check-row">
        <div class="check-head">
          <strong>${ck.title}</strong>
          <span class="badge ${statusCls(ck.status)}">${ck.status}</span>
        </div>
        <div class="muted">${ck.measured} (limit: ${ck.limit}) — ${ck.detail}</div>
      </div>
    `).join('')}
  `;
}

async function refreshProjectListAndHistory(activeId) {
  const data = await apiFetch('/api/projects');
  state.projects = data.projects;
  const sel = document.getElementById('projectSelect');
  sel.innerHTML = state.projects.map((p) =>
    `<option value="${p.project_id}" ${p.project_id === activeId ? 'selected' : ''}>${p.name} (v${p.latest_version})</option>`
  ).join('');

  if (!activeId) return;
  const proj = state.projects.find((p) => p.project_id === activeId);
  if (!proj) return;
  const vlist = document.getElementById('versionList');
  vlist.innerHTML = [...proj.versions].reverse().map((v) => `
    <div class="version-item" data-ver="${v.version}">
      <div class="check-head">
        <strong>v${String(v.version).padStart(3, '0')} · ${v.action}</strong>
        <span class="badge ${v.gate_level === 5 ? 'badge-ok' : 'badge-warn'}">L${v.gate_level}</span>
      </div>
      <div class="muted">${v.jewelry_type} · ${v.metal_mass_g.toFixed(2)} g · ${v.created_at}</div>
    </div>
  `).join('');

  vlist.querySelectorAll('.version-item').forEach((el) => {
    el.addEventListener('click', async () => {
      const rec = await apiFetch(`/api/projects/${activeId}/versions/${el.dataset.ver}`);
      renderVersionUI(rec);
    });
  });
}

// ---------------------------------------------------------------------------
// Event Wiring
// ---------------------------------------------------------------------------
document.querySelectorAll('.tab').forEach((btn) => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('.tab').forEach((b) => b.classList.remove('active'));
    document.querySelectorAll('.tab-panel').forEach((p) => p.classList.remove('active'));
    btn.classList.add('active');
    document.getElementById(`tab-${btn.dataset.tab}`).classList.add('active');
  });
});

document.querySelectorAll('[data-cam]').forEach((btn) => {
  btn.addEventListener('click', () => fitCameraToModel(btn.dataset.cam));
});
document.getElementById('btnResetCam').addEventListener('click', () => fitCameraToModel('iso'));

document.querySelectorAll('[data-mode]').forEach((btn) => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('[data-mode]').forEach((b) => b.classList.remove('active'));
    btn.classList.add('active');
    state.displayMode = btn.dataset.mode;
    applyDisplayMode();
  });
});

document.getElementById('btnBBox').addEventListener('click', (e) => {
  state.showBBox = !state.showBBox;
  e.target.classList.toggle('active', state.showBBox);
  if (bboxHelper) bboxHelper.visible = state.showBBox;
});

document.getElementById('btnTurntable').addEventListener('click', (e) => {
  state.turntable = !state.turntable;
  e.target.classList.toggle('active', state.turntable);
});

document.getElementById('btnMeasure').addEventListener('click', (e) => {
  state.measureMode = !state.measureMode;
  e.target.classList.toggle('active', state.measureMode);
  clearMeasurements();
});

document.getElementById('btnScreenshot').addEventListener('click', () => {
  renderer.render(scene, camera);
  const url = renderer.domElement.toDataURL('image/png');
  const a = document.createElement('a');
  a.href = url;
  a.download = `jewelforge_${state.activeVersion?.jewelry_type || 'viewport'}.png`;
  a.click();
});

document.getElementById('btnFullscreen').addEventListener('click', () => {
  if (!document.fullscreenElement) container.requestFullscreen();
  else document.exitFullscreen();
});

document.getElementById('sliderExposure').addEventListener('input', (e) => {
  renderer.toneMappingExposure = parseFloat(e.target.value);
});

function updateClipPlane() {
  const axis = document.getElementById('clipAxis').value;
  const val = parseFloat(document.getElementById('clipPos').value);
  if (axis === 'none') {
    activeClipPlanes = [];
  } else {
    if (axis === 'x') clipPlane.set(new THREE.Vector3(-1, 0, 0), val);
    if (axis === 'y') clipPlane.set(new THREE.Vector3(0, -1, 0), val);
    if (axis === 'z') clipPlane.set(new THREE.Vector3(0, 0, -1), val);
    activeClipPlanes = [clipPlane];
  }
  applyDisplayMode();
}
document.getElementById('clipAxis').addEventListener('change', updateClipPlane);
document.getElementById('clipPos').addEventListener('input', updateClipPlane);

// Local 3D file import (GLB, GLTF, OBJ, STL)
document.getElementById('localModelInput').addEventListener('change', (e) => {
  const file = e.target.files[0];
  if (!file) return;
  const ext = file.name.split('.').pop().toLowerCase();
  const url = URL.createObjectURL(file);
  clearModel();
  if (ext === 'glb' || ext === 'gltf') {
    gltfLoader.load(url, (gltf) => {
      gltf.scene.traverse((o) => {
        if (o.isMesh) {
          originalMaterials.set(o, o.material);
          componentMeshMap.set(o.name || 'imported', o);
        }
      });
      modelRoot.add(gltf.scene);
      fitCameraToModel('iso');
    });
  } else if (ext === 'stl') {
    stlLoader.load(url, (geo) => {
      geo.computeVertexNormals();
      const mat = makeThreeMaterial('gold_18k_yellow_polished');
      const m = new THREE.Mesh(geo, mat);
      originalMaterials.set(m, mat);
      componentMeshMap.set('stl_import', m);
      modelRoot.add(m);
      fitCameraToModel('iso');
    });
  } else if (ext === 'obj') {
    objLoader.load(url, (grp) => {
      grp.traverse((o) => {
        if (o.isMesh) {
          const mat = makeThreeMaterial('gold_18k_yellow_polished');
          o.material = mat;
          originalMaterials.set(o, mat);
          componentMeshMap.set(o.name || 'obj_mesh', o);
        }
      });
      modelRoot.add(grp);
      fitCameraToModel('iso');
    });
  }
});

// Project switching & creation
document.getElementById('projectSelect').addEventListener('change', async (e) => {
  state.activeProjectId = e.target.value;
  const detail = await apiFetch(`/api/projects/${state.activeProjectId}`);
  if (detail.latest_version_detail) renderVersionUI(detail.latest_version_detail);
});

document.getElementById('btnNewProject').addEventListener('click', async () => {
  const name = prompt('New Jewelry Project Name:', 'Custom Engagement Ring');
  if (!name) return;
  const proj = await apiFetch('/api/projects', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name }),
  });
  state.activeProjectId = proj.project_id;
  await refreshProjectListAndHistory(proj.project_id);
});

// Generate Parametric CAD
document.getElementById('btnGenerate').addEventListener('click', async () => {
  setLoading(true, 'Building Parametric Solid, Running QC & Physics…');
  try {
    const jtype = document.getElementById('cadType').value;
    const params = {
      metal_material: document.getElementById('cadMetal').value,
      gemstone_material: document.getElementById('cadGem').value,
      profile: document.getElementById('cadProfile').value,
      gemstone_cut: document.getElementById('cadCut').value,
      size_system: document.getElementById('cadSizeSys').value,
      size_value: document.getElementById('cadSizeVal').value,
      band_width_mm: parseFloat(document.getElementById('cadBandWidth').value),
      band_thickness_mm: parseFloat(document.getElementById('cadBandThick').value),
      stone_diameter_mm: parseFloat(document.getElementById('cadStoneDiam').value),
      prong_count: parseInt(document.getElementById('cadProngCount').value, 10),
      prong_diameter_mm: parseFloat(document.getElementById('cadProngDiam').value),
    };
    const ver = await apiFetch(`/api/projects/${state.activeProjectId}/generate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        jewelry_type: jtype,
        parameters: params,
        manufacturing_profile: document.getElementById('cadMfgProfile').value,
        include_step: true,
        render_inspection: true,
      }),
    });
    document.getElementById('cadStatusCard').innerHTML =
      `<strong>Built ${ver.jewelry_type} (v${ver.version})</strong><br/>` +
      `All exports verified: ${ver.exports.all_verified ? 'YES' : 'NO'} · Metal: ${ver.physics.mass_and_inertia.metal_mass_g.toFixed(2)} g`;
    renderVersionUI(ver);
  } catch (err) {
    alert(`CAD Generation Error: ${err.message}`);
  } finally {
    setLoading(false);
  }
});

// Photo Reconstruction
document.getElementById('btnReconstruct').addEventListener('click', async () => {
  const files = document.getElementById('reconFiles').files;
  if (!files || files.length === 0) return alert('Select at least one jewelry photograph.');
  setLoading(true, 'Analyzing Photograph(s) & Synthesizing Parametric CAD…');
  try {
    const fd = new FormData();
    for (const f of files) fd.append('files', f);
    fd.append('view_labels', document.getElementById('reconLabels').value);
    fd.append('jewelry_type', document.getElementById('reconType').value);
    fd.append('ring_size_value', document.getElementById('reconSizeVal').value);
    const rw = document.getElementById('reconRefWidth').value;
    if (rw) fd.append('reference_width_mm', rw);
    fd.append('metal_material', document.getElementById('reconMetal').value);

    const ver = await apiFetch(`/api/projects/${state.activeProjectId}/reconstruct`, {
      method: 'POST',
      body: fd,
    });
    const sp = ver.reconstruction;
    const provRows = Object.entries(sp.parameters_with_provenance).map(([k, v]) =>
      `<tr><td>${k}</td><td>${v.value} <span class="badge ${v.status === 'USER_SUPPLIED' || v.status === 'MEASURED' ? 'badge-ok' : 'badge-warn'}">${v.status}</span></td></tr>`
    ).join('');
    document.getElementById('reconReport').innerHTML = `
      <strong>${sp.reconstruction_mode}</strong>
      <table class="kv-table">${provRows}</table>
      <div class="muted" style="margin-top:5px">${sp.assumptions.join(' ')}</div>
    `;
    renderVersionUI(ver);
  } catch (err) {
    alert(`Reconstruction Error: ${err.message}`);
  } finally {
    setLoading(false);
  }
});

// Non-Uniform Ring Resize
document.getElementById('btnResize').addEventListener('click', async () => {
  setLoading(true, 'Rebuilding Parametric Shank (Non-Uniform Resize)…');
  try {
    const ver = await apiFetch(`/api/projects/${state.activeProjectId}/resize`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        target_system: document.getElementById('resizeSystem').value,
        target_value: document.getElementById('resizeValue').value,
        manufacturing_profile: document.getElementById('cadMfgProfile').value,
      }),
    });
    const r = ver.resize_report;
    document.getElementById('resizeReport').innerHTML = `
      <strong>US ${r.original.us_size} → US ${r.target.us_size} (EU ${r.target.eu_iso_size}, UK ${r.target.uk_size})</strong>
      <table class="kv-table">
        <tr><td>Inner Diameter</td><td>${r.original.inner_diameter_mm} → ${r.target.inner_diameter_mm} mm</td></tr>
        <tr><td>Measured Delta Error</td><td>${r.diameter_delta_error_mm} mm</td></tr>
        <tr><td>Gemstone Preserved Exact</td><td>${r.gemstone_preserved_exact ?? 'N/A'}</td></tr>
      </table>
    `;
    renderVersionUI(ver);
  } catch (err) {
    alert(`Resize Error: ${err.message}`);
  } finally {
    setLoading(false);
  }
});

// Size Family
document.getElementById('btnSizeFamily').addEventListener('click', async () => {
  setLoading(true, 'Generating Ring Size Family…');
  try {
    const sizes = document.getElementById('familySizes').value
      .split(',').map((s) => parseFloat(s.trim())).filter((n) => !Number.isNaN(n));
    const res = await apiFetch(`/api/projects/${state.activeProjectId}/size-family`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ size_system: 'us', sizes }),
    });
    document.getElementById('familyReport').innerHTML = `
      <strong>${res.count} Sizes Generated (${res.jewelry_type})</strong>
      <table class="kv-table">
        ${res.family.map((f) => `
          <tr>
            <td>US ${f.size_value} (EU ${f.ring_size.eu_iso_size.toFixed(0)} / ${f.ring_size.uk_size})</td>
            <td>Ø${f.ring_size.inner_diameter_mm.toFixed(2)}mm · ${f.metal_volume_mm3.toFixed(1)}mm³ · err ${f.diameter_delta_error_mm}mm</td>
          </tr>
        `).join('')}
      </table>
    `;
  } catch (err) {
    alert(`Size Family Error: ${err.message}`);
  } finally {
    setLoading(false);
  }
});

// Apply Materials
document.getElementById('btnApplyMaterials').addEventListener('click', async () => {
  setLoading(true, 'Updating Alloys & Recalculating Mass/Physics…');
  try {
    const ver = await apiFetch(`/api/projects/${state.activeProjectId}/material`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        metal_material: document.getElementById('matMetal').value,
        head_metal_material: document.getElementById('matHeadMetal').value || '',
        gemstone_material: document.getElementById('matGem').value,
      }),
    });
    const mSpec = state.materialsById[document.getElementById('matMetal').value];
    document.getElementById('materialSpecCard').innerHTML = `
      <strong>${mSpec.name}</strong><br/>
      Alloy: ${mSpec.alloy_grade} (${mSpec.nominal_composition})<br/>
      Density: ${mSpec.density_g_cm3} g/cm³ · Yield: ${mSpec.yield_strength_mpa} MPa<br/>
      <span class="muted">${mSpec.composition_note}</span>
    `;
    renderVersionUI(ver);
  } catch (err) {
    alert(`Material Error: ${err.message}`);
  } finally {
    setLoading(false);
  }
});

// Assess Manufacturing Profile
document.getElementById('btnAssess').addEventListener('click', async () => {
  setLoading(true, 'Running Manufacturing Process Assessment…');
  try {
    const ver = await apiFetch(`/api/projects/${state.activeProjectId}/assess`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        manufacturing_profile: document.getElementById('assessProfile').value,
      }),
    });
    renderVersionUI(ver);
  } catch (err) {
    alert(`Assessment Error: ${err.message}`);
  } finally {
    setLoading(false);
  }
});

// Qualified Human Level 5 Approval
document.getElementById('btnApprove').addEventListener('click', async () => {
  const reviewer = document.getElementById('reviewerName').value.trim();
  if (!reviewer) return alert('Enter the qualified reviewer name.');
  const ver = await apiFetch(`/api/projects/${state.activeProjectId}/approve`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      reviewer_name: reviewer,
      notes: document.getElementById('reviewerNotes').value,
    }),
  });
  renderVersionUI(ver);
});

// ---------------------------------------------------------------------------
// Bootstrap
// ---------------------------------------------------------------------------
async function init() {
  state.catalog = await apiFetch('/api/catalog');
  const metals = state.catalog.materials.metals;
  const gems = state.catalog.materials.gemstones;
  for (const m of [...metals, ...gems]) state.materialsById[m.id] = m;

  populateSelect('cadMetal', metals, 'id', (m) => m.name);
  populateSelect('matMetal', metals, 'id', (m) => m.name);
  populateSelect('matHeadMetal', metals, 'id', (m) => m.name, true);
  populateSelect('reconMetal', metals, 'id', (m) => m.name, true);
  document.getElementById('cadMetal').value = 'gold_18k_yellow_polished';
  document.getElementById('matMetal').value = 'gold_18k_yellow_polished';

  populateSelect('cadGem', gems, 'id', (g) => g.name);
  populateSelect('matGem', gems, 'id', (g) => g.name);

  const profs = Object.entries(state.catalog.ring_profiles).map(([id, v]) => ({ id, name: v.name }));
  populateSelect('cadProfile', profs, 'id', (p) => p.name);
  document.getElementById('cadProfile').value = 'cathedral';

  const cuts = state.catalog.materials.supported_cuts.map((id) => ({ id, name: id.replaceAll('_', ' ') }));
  populateSelect('cadCut', cuts, 'id', (c) => c.name);

  populateSelect('cadMfgProfile', state.catalog.manufacturing_profiles, 'id', (p) => p.name);
  populateSelect('assessProfile', state.catalog.manufacturing_profiles, 'id', (p) => p.name);

  // Load existing project or create default demo project with a real Solitaire Ring!
  const pdata = await apiFetch('/api/projects');
  if (pdata.projects.length === 0) {
    const proj = await apiFetch('/api/projects', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name: 'Flagship Solitaire Ring',
        description: 'Default industrial verification project — 18K Yellow Gold 6-Prong Cathedral Solitaire',
      }),
    });
    state.activeProjectId = proj.project_id;
    setLoading(true, 'Generating Initial Verified 18K Gold Diamond Solitaire…');
    const ver = await apiFetch(`/api/projects/${proj.project_id}/generate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        jewelry_type: 'solitaire_ring',
        parameters: {
          size_system: 'us',
          size_value: 7.0,
          profile: 'cathedral',
          metal_material: 'gold_18k_yellow_polished',
          gemstone_material: 'diamond',
          gemstone_cut: 'round_brilliant',
          stone_diameter_mm: 6.5,
          prong_count: 6,
          prong_diameter_mm: 0.95,
        },
        manufacturing_profile: 'castable_wax_40',
      }),
    });
    setLoading(false);
    renderVersionUI(ver);
  } else {
    state.activeProjectId = pdata.projects[0].project_id;
    const detail = await apiFetch(`/api/projects/${state.activeProjectId}`);
    if (detail.latest_version_detail) renderVersionUI(detail.latest_version_detail);
    else await refreshProjectListAndHistory(state.activeProjectId);
  }
}

init().catch((err) => {
  setLoading(false);
  console.error(err);
  alert(`Initialization error: ${err.message}`);
});
