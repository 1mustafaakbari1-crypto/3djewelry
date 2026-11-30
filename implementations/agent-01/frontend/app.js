import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { STLLoader } from 'three/addons/loaders/STLLoader.js';
import { OBJLoader } from 'three/addons/loaders/OBJLoader.js';

const state = {
  projectId: null,
  materials: { metals: [], gemstones: [] },
  categories: null,
  lastBuild: null,
  lastAnalysis: null,
  displayMode: 'pbr', // pbr | solid | wire
  showBBox: false,
  sectionEnabled: false,
  measureMode: false,
  measurePoints: [],
  selectedComponent: null,
};

// ---------------- THREE.JS STUDIO SETUP ----------------
const container = document.getElementById('threeContainer');
const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true, powerPreference: 'high-performance' });
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.12;
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.localClippingEnabled = true;
container.appendChild(renderer.domElement);

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x0d1016);

const pmrem = new THREE.PMREMGenerator(renderer);
const studioEnv = pmrem.fromScene(new RoomEnvironment(), 0.035).texture;
scene.environment = studioEnv;

const camera = new THREE.PerspectiveCamera(36, 1, 0.1, 1000);
camera.position.set(22, 18, 32);

const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.dampingFactor = 0.06;
controls.minDistance = 4;
controls.maxDistance = 240;

// Softbox Studio Lighting
const keyLight = new THREE.DirectionalLight(0xfff7ea, 2.4);
keyLight.position.set(25, 40, 28);
keyLight.castShadow = true;
keyLight.shadow.mapSize.set(1024, 1024);
scene.add(keyLight);

const fillLight = new THREE.DirectionalLight(0xdce8ff, 1.1);
fillLight.position.set(-28, 18, -18);
scene.add(fillLight);

const rimLight = new THREE.DirectionalLight(0xffffff, 1.4);
rimLight.position.set(0, -20, -30);
scene.add(rimLight);

// Ground shadow pedestal
const pedestalGeo = new THREE.CircleGeometry(35, 64);
const pedestalMat = new THREE.ShadowMaterial({ opacity: 0.32 });
const pedestal = new THREE.Mesh(pedestalGeo, pedestalMat);
pedestal.rotation.x = -Math.PI / 2;
pedestal.position.y = -15;
pedestal.receiveShadow = true;
scene.add(pedestal);

const modelGroup = new THREE.Group();
scene.add(modelGroup);

let bboxHelper = null;
const clipPlane = new THREE.Plane(new THREE.Vector3(0, -1, 0), 0);
const measureGroup = new THREE.Group();
scene.add(measureGroup);

const raycaster = new THREE.Raycaster();
const pointer = new THREE.Vector2();

function resizeViewer() {
  const w = container.clientWidth || 640;
  const h = container.clientHeight || 480;
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
  renderer.setSize(w, h);
}
window.addEventListener('resize', resizeViewer);
resizeViewer();

function animate() {
  requestAnimationFrame(animate);
  controls.update();
  renderer.render(scene, camera);
}
animate();

// ---------------- MATERIAL UPGRADES ----------------
function findMetal(id) {
  return state.materials.metals.find((m) => m.id === id) || state.materials.metals[0];
}
function findGem(id) {
  return state.materials.gemstones.find((g) => g.id === id) || state.materials.gemstones[0];
}

function makeStudioMaterialForNode(nodeName, design) {
  const isGem = nodeName.includes('gem') || nodeName.startsWith('stud_gem') || nodeName.startsWith('drop_gem') || nodeName.startsWith('tennis_gem') || nodeName.startsWith('brooch_gem') || nodeName.startsWith('pendant_gem');
  if (state.displayMode === 'solid') {
    return new THREE.MeshStandardMaterial({
      color: isGem ? 0x67c8ff : 0xc8cdd6,
      metalness: 0.15,
      roughness: 0.45,
      flatShading: isGem,
      clippingPlanes: state.sectionEnabled ? [clipPlane] : [],
      clipShadows: true,
    });
  }
  if (state.displayMode === 'wire') {
    return new THREE.MeshBasicMaterial({
      color: isGem ? 0x55d0ff : 0xe5b84b,
      wireframe: true,
      clippingPlanes: state.sectionEnabled ? [clipPlane] : [],
    });
  }

  if (isGem && design) {
    const gem = findGem(design.gemstone_id);
    return new THREE.MeshPhysicalMaterial({
      color: new THREE.Color(gem.color_hex),
      metalness: 0.0,
      roughness: gem.roughness,
      transmission: gem.transmission,
      ior: Math.min(2.333, gem.refractive_index), // Three.js standard IOR cap note: 2.333 in shader uniform clamp on some GPUs, preserves high brilliance
      dispersion: gem.threejs_dispersion,
      thickness: 2.5,
      attenuationColor: new THREE.Color(gem.attenuation_color_hex),
      attenuationDistance: gem.attenuation_distance_mm,
      clearcoat: 1.0,
      clearcoatRoughness: 0.02,
      envMapIntensity: 2.3,
      flatShading: true,
      clippingPlanes: state.sectionEnabled ? [clipPlane] : [],
      clipShadows: true,
    });
  }

  if (design) {
    const isHead = nodeName.includes('head') || nodeName.includes('stud_setting');
    const metalId = (isHead && design.secondary_metal_id) ? design.secondary_metal_id : design.metal_id;
    const metal = findMetal(metalId);
    let rough = design.metal_finish === 'brushed' ? metal.default_roughness_brushed : metal.default_roughness_polished;
    let color = new THREE.Color(metal.base_color_hex);
    if (design.metal_finish === 'blackened') {
      color = new THREE.Color('#303036');
      rough = 0.24;
    }
    return new THREE.MeshStandardMaterial({
      color,
      metalness: 1.0,
      roughness: rough,
      envMapIntensity: 1.55,
      clippingPlanes: state.sectionEnabled ? [clipPlane] : [],
      clipShadows: true,
    });
  }

  return new THREE.MeshStandardMaterial({ color: 0xe5b84b, metalness: 1.0, roughness: 0.1, envMapIntensity: 1.5 });
}

function refreshMaterials() {
  const design = state.lastBuild ? state.lastBuild.design : null;
  modelGroup.traverse((obj) => {
    if (obj.isMesh) {
      obj.material = makeStudioMaterialForNode(obj.name || '', design);
      obj.castShadow = true;
      obj.receiveShadow = true;
    }
  });
}

function fitCameraToModel(dir = new THREE.Vector3(0.65, 0.45, 0.9)) {
  const box = new THREE.Box3().setFromObject(modelGroup);
  if (box.isEmpty()) return;
  const size = box.getSize(new THREE.Vector3());
  const center = box.getCenter(new THREE.Vector3());
  const maxDim = Math.max(size.x, size.y, size.z, 1);
  const dist = maxDim * 2.15;
  const nDir = dir.clone().normalize();
  camera.position.copy(center).addScaledVector(nDir, dist);
  controls.target.copy(center);
  controls.update();

  pedestal.position.y = box.min.y - 1.5;
  document.getElementById('lblDimsOverlay').textContent =
    `Dims: ${size.x.toFixed(2)} × ${size.y.toFixed(2)} × ${size.z.toFixed(2)} mm`;

  if (bboxHelper) {
    scene.remove(bboxHelper);
    bboxHelper = null;
  }
  if (state.showBBox) {
    bboxHelper = new THREE.Box3Helper(box, 0xe5b84b);
    scene.add(bboxHelper);
  }
}

function clearModel() {
  while (modelGroup.children.length > 0) {
    modelGroup.remove(modelGroup.children[0]);
  }
  if (bboxHelper) {
    scene.remove(bboxHelper);
    bboxHelper = null;
  }
}

async function loadGLBFromUrl(url) {
  const loader = new GLTFLoader();
  return new Promise((resolve, reject) => {
    loader.load(
      url,
      (gltf) => {
        clearModel();
        modelGroup.add(gltf.scene);
        refreshMaterials();
        fitCameraToModel();
        resolve(gltf.scene);
      },
      undefined,
      (err) => reject(err)
    );
  });
}

// ---------------- VIEWER CONTROLS ----------------
document.querySelectorAll('.vbtn[data-view]').forEach((btn) => {
  btn.addEventListener('click', () => {
    const v = btn.dataset.view;
    const dirs = {
      reset: new THREE.Vector3(0.65, 0.45, 0.9),
      front: new THREE.Vector3(0, 0, 1),
      back: new THREE.Vector3(0, 0, -1),
      left: new THREE.Vector3(-1, 0, 0),
      right: new THREE.Vector3(1, 0, 0),
      top: new THREE.Vector3(0, 1, 0.001),
      bottom: new THREE.Vector3(0, -1, 0.001),
    };
    fitCameraToModel(dirs[v] || dirs.reset);
  });
});

function setDisplayMode(mode) {
  state.displayMode = mode;
  ['btnModePBR', 'btnModeSolid', 'btnModeWire'].forEach((id) => document.getElementById(id).classList.remove('active'));
  if (mode === 'pbr') document.getElementById('btnModePBR').classList.add('active');
  if (mode === 'solid') document.getElementById('btnModeSolid').classList.add('active');
  if (mode === 'wire') document.getElementById('btnModeWire').classList.add('active');
  refreshMaterials();
}
document.getElementById('btnModePBR').addEventListener('click', () => setDisplayMode('pbr'));
document.getElementById('btnModeSolid').addEventListener('click', () => setDisplayMode('solid'));
document.getElementById('btnModeWire').addEventListener('click', () => setDisplayMode('wire'));

document.getElementById('btnBBox').addEventListener('click', (e) => {
  state.showBBox = !state.showBBox;
  e.target.classList.toggle('active', state.showBBox);
  fitCameraToModel(camera.position.clone().sub(controls.target));
});

document.getElementById('btnSection').addEventListener('click', (e) => {
  state.sectionEnabled = !state.sectionEnabled;
  e.target.classList.toggle('active', state.sectionEnabled);
  document.getElementById('sectionBar').style.display = state.sectionEnabled ? 'flex' : 'none';
  refreshMaterials();
});
document.getElementById('inpSectionSlider').addEventListener('input', (e) => {
  const val = parseFloat(e.target.value);
  clipPlane.constant = val;
  document.getElementById('lblSectionVal').textContent = `${val.toFixed(1)} mm`;
});

document.getElementById('btnMeasure').addEventListener('click', (e) => {
  state.measureMode = !state.measureMode;
  e.target.classList.toggle('active', state.measureMode);
  document.getElementById('measureHud').style.display = state.measureMode ? 'block' : 'none';
  if (!state.measureMode) {
    state.measurePoints = [];
    while (measureGroup.children.length) measureGroup.remove(measureGroup.children[0]);
    document.getElementById('lblMeasureDist').textContent = '';
  }
});

renderer.domElement.addEventListener('pointerdown', (ev) => {
  if (!state.measureMode) return;
  const rect = renderer.domElement.getBoundingClientRect();
  pointer.x = ((ev.clientX - rect.left) / rect.width) * 2 - 1;
  pointer.y = -((ev.clientY - rect.top) / rect.height) * 2 + 1;
  raycaster.setFromCamera(pointer, camera);
  const hits = raycaster.intersectObjects(modelGroup.children, true);
  if (hits.length === 0) return;

  const pt = hits[0].point.clone();
  if (state.measurePoints.length >= 2) {
    state.measurePoints = [];
    while (measureGroup.children.length) measureGroup.remove(measureGroup.children[0]);
  }
  state.measurePoints.push(pt);
  const marker = new THREE.Mesh(
    new THREE.SphereGeometry(0.28, 12, 12),
    new THREE.MeshBasicMaterial({ color: 0xff4444 })
  );
  marker.position.copy(pt);
  measureGroup.add(marker);

  if (state.measurePoints.length === 2) {
    const [a, b] = state.measurePoints;
    const dist = a.distanceTo(b);
    const lineGeo = new THREE.BufferGeometry().setFromPoints([a, b]);
    const line = new THREE.Line(lineGeo, new THREE.LineBasicMaterial({ color: 0xff4444 }));
    measureGroup.add(line);
    document.getElementById('lblMeasureDist').textContent = `Measured Distance: ${dist.toFixed(3)} mm`;
  }
});

document.getElementById('btnScreenshot').addEventListener('click', () => {
  renderer.render(scene, camera);
  const url = renderer.domElement.toDataURL('image/png');
  const a = document.createElement('a');
  a.href = url;
  a.download = `jewelforge_render_${Date.now()}.png`;
  a.click();
});

document.getElementById('btnFullscreen').addEventListener('click', () => {
  const el = document.getElementById('viewportWrap');
  if (!document.fullscreenElement) el.requestFullscreen?.();
  else document.exitFullscreen?.();
});

document.getElementById('inpImportModel').addEventListener('change', async (ev) => {
  const file = ev.target.files?.[0];
  if (!file) return;
  const ext = file.name.split('.').pop().toLowerCase();
  const buf = await file.arrayBuffer();
  clearModel();
  if (ext === 'glb' || ext === 'gltf') {
    new GLTFLoader().parse(buf, '', (gltf) => {
      modelGroup.add(gltf.scene);
      fitCameraToModel();
    });
  } else if (ext === 'stl') {
    const geo = new STLLoader().parse(buf);
    const mesh = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color: 0xe5b84b, metalness: 1.0, roughness: 0.12 }));
    mesh.name = 'imported_stl';
    modelGroup.add(mesh);
    fitCameraToModel();
  } else if (ext === 'obj') {
    const text = new TextDecoder().decode(buf);
    const obj = new OBJLoader().parse(text);
    modelGroup.add(obj);
    refreshMaterials();
    fitCameraToModel();
  }
});

// ---------------- TABS ----------------
function wireTabs(navId) {
  const nav = document.getElementById(navId);
  nav.querySelectorAll('.tab').forEach((btn) => {
    btn.addEventListener('click', () => {
      nav.querySelectorAll('.tab').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      const parent = nav.parentElement;
      parent.querySelectorAll('.tab-content').forEach((sec) => sec.classList.remove('active'));
      parent.querySelector(`#${btn.dataset.tab}`).classList.add('active');
    });
  });
}
wireTabs('leftTabs');
wireTabs('rightTabs');

// ---------------- API HELPERS & STATE SYNC ----------------
async function apiJson(url, opts = {}) {
  const res = await fetch(url, opts);
  const data = await res.json();
  if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
  return data;
}

function readDesignForm() {
  return {
    category: document.getElementById('selCategory').value,
    metal_id: document.getElementById('selMetal').value,
    secondary_metal_id: document.getElementById('selSecondaryMetal').value || null,
    metal_finish: document.getElementById('selFinish').value,
    gemstone_id: document.getElementById('selGemstone').value,
    gemstone_cut: document.getElementById('selCut').value,
    ring_size_system: document.getElementById('selSizeSystem').value,
    ring_size_value: document.getElementById('inpSizeValue').value.trim() || '7',
    band_width_mm: parseFloat(document.getElementById('inpBandWidth').value),
    band_thickness_mm: parseFloat(document.getElementById('inpBandThick').value),
    ring_profile: document.getElementById('selProfile').value,
    cathedral_shoulder: document.getElementById('chkCathedral').checked,
    split_shank: document.getElementById('chkSplit').checked,
    stone_diameter_mm: parseFloat(document.getElementById('inpStoneDia').value),
    prong_count: parseInt(document.getElementById('inpProngCount').value, 10),
    prong_diameter_mm: parseFloat(document.getElementById('inpProngDia').value),
    gallery_height_mm: parseFloat(document.getElementById('inpGalleryH').value),
    enable_milgrain: document.getElementById('chkMilgrain').checked,
    enable_engraving: document.getElementById('chkEngraving').checked,
    engraving_motif: document.getElementById('selMotif').value,
    engraving_depth_mm: parseFloat(document.getElementById('inpEngraveDepth').value),
  };
}

function applyDesignToForm(d) {
  if (!d) return;
  if (d.category) document.getElementById('selCategory').value = d.category;
  if (d.metal_id) document.getElementById('selMetal').value = d.metal_id;
  if (d.gemstone_id) document.getElementById('selGemstone').value = d.gemstone_id;
  if (d.ring_size_system) document.getElementById('selSizeSystem').value = d.ring_size_system;
  if (d.ring_size_value) document.getElementById('inpSizeValue').value = d.ring_size_value;
  if (d.stone_diameter_mm) document.getElementById('inpStoneDia').value = d.stone_diameter_mm;
}

function kvRow(k, v) {
  return `<div class="kv-row"><span class="kv-k">${k}</span><span class="kv-v">${v}</span></div>`;
}
function pill(status) {
  const cls = status === 'PASS' ? 'PASS' : status === 'WARN' ? 'WARN' : status === 'FAIL' ? 'FAIL' : 'REVIEW';
  return `<span class="pill pill-${cls}">${status}</span>`;
}

function renderBuildPanels(data) {
  state.lastBuild = data;
  const v = data.validation;
  const m = data.manufacturing;
  const mech = data.mechanics;
  const therm = data.thermal_casting;
  const opt = data.optics;
  const crit = data.critic;

  // Release Gate Badge
  const gateNames = {
    0: 'LEVEL 0 — FAILED',
    1: 'LEVEL 1 — VISUAL RECONSTRUCTION',
    2: 'LEVEL 2 — EDITABLE DIGITAL MODEL',
    3: 'LEVEL 3 — GEOMETRICALLY VALID',
    4: 'LEVEL 4 — PROCESS-ASSESSED',
    5: 'LEVEL 5 — ENGINEERING-REVIEWED',
  };
  const gb = document.getElementById('gateBadge');
  gb.className = `gate-badge gate-${m.release_gate_level}`;
  gb.textContent = `GATE: ${gateNames[m.release_gate_level] || m.release_gate_level}`;

  // Validation Card
  document.getElementById('validationCard').innerHTML = `
    <div class="micro-title">Geometry Inspection &amp; Critic (${crit.verdict})</div>
    ${kvRow('Watertight / Manifold', `${v.is_watertight} / ${v.is_manifold} ${pill(v.passed_geometry_gate ? 'PASS' : 'FAIL')}`)}
    ${kvRow('Open / Non-Manifold Edges', `${v.open_boundary_edges} / ${v.non_manifold_edges}`)}
    ${kvRow('Euler Number / Bodies', `${v.euler_number} / ${v.body_count}`)}
    ${kvRow('Metal Volume', `${v.signed_volume_mm3.toFixed(2)} mm³`)}
    ${kvRow('Wall Thickness (min / p5 / med)', `${v.min_wall_thickness_mm ?? '—'} / ${v.p5_wall_thickness_mm ?? '—'} / ${v.median_wall_thickness_mm ?? '—'} mm`)}
    ${crit.dimension_check_mm?.inner_diameter_error_mm !== undefined ? kvRow('Ring Bore Error (ray-measured)', `${crit.dimension_check_mm.inner_diameter_error_mm} mm`) : ''}
    ${crit.silhouette_iou_vs_photo !== null ? kvRow('Photo Silhouette IoU', `${crit.silhouette_iou_vs_photo}`) : ''}
  `;

  // Manufacturing Card
  let mfgHtml = `<div class="micro-title">DFM Profile: ${m.profile_name}</div>`;
  mfgHtml += `<div style="color:var(--muted);font-size:10.5px;margin-bottom:6px;">Source: ${m.source_citation}</div>`;
  for (const c of m.checks) {
    mfgHtml += kvRow(c.name, `${c.measured_value ?? ''} ${c.unit || ''} ${pill(c.status)}`);
  }
  document.getElementById('manufacturingCard').innerHTML = mfgHtml;

  // Physics Card
  let phyHtml = `
    <div class="micro-title">Mass &amp; Inertia (${mech.epistemic_mass})</div>
    ${kvRow('Metal Mass / Volume', `${mech.total_metal_mass_g.toFixed(3)} g (${mech.total_metal_volume_mm3.toFixed(1)} mm³)`)}
    ${kvRow('Gem Mass / Carats', `${mech.total_gem_mass_g.toFixed(3)} g (${mech.total_gem_carats.toFixed(3)} ct)`)}
    ${kvRow('Total Assembly Mass', `${mech.total_assembly_mass_g.toFixed(3)} g`)}
    ${kvRow('Center of Mass (mm)', `[${mech.center_of_mass_mm.join(', ')}]`)}
  `;
  if (mech.shank_pinch_analysis) {
    const s = mech.shank_pinch_analysis;
    phyHtml += `<div class="micro-title" style="margin-top:8px;">Shank Mechanics <span class="pill pill-APPROX">${s.status}</span></div>`;
    phyHtml += kvRow(`Ring Pinch (${s.applied_load_N} N)`, `${s.max_bending_stress_MPa} MPa (SF ${s.safety_factor}, ${s.risk_rating})`);
    phyHtml += kvRow('Radial Deflection', `${s.radial_deflection_mm} mm`);
  }
  if (mech.prong_snag_analysis) {
    const p = mech.prong_snag_analysis;
    phyHtml += `<div class="micro-title" style="margin-top:8px;">Prong Snag <span class="pill pill-APPROX">${p.status}</span></div>`;
    phyHtml += kvRow(`Prong (${p.applied_snag_load_N} N)`, `${p.max_bending_stress_MPa} MPa (SF ${p.safety_factor}, ${p.risk_rating})`);
  }
  phyHtml += `
    <div class="micro-title" style="margin-top:8px;">Thermal &amp; Casting <span class="pill pill-APPROX">${therm.epistemic_status}</span></div>
    ${kvRow('Solidus / Liquidus', `${therm.solidus_c}°C / ${therm.liquidus_c}°C`)}
    ${kvRow('Wax Compensation Factor', `${therm.wax_compensation_scale_factor}× (${therm.linear_shrinkage_pct}% shrink)`)}
    ${kvRow('Chvorinov Hot-Spot Risk', therm.hot_spot_risk)}
    ${kvRow('Rec. Min Sprue Dia', `${therm.recommended_min_sprue_diameter_mm} mm`)}
    <div class="micro-title" style="margin-top:8px;">Optics (Fresnel / TIR / Dispersion)</div>
    ${kvRow('RI / Critical Angle (TIR)', `${opt.refractive_index} / ${opt.critical_angle_tir_deg}°`)}
    ${kvRow('Dispersion (B-G) / R0', `${opt.dispersion_bg} / ${(opt.fresnel_normal_reflectance_r0 * 100).toFixed(1)}%`)}
  `;
  document.getElementById('physicsCard').innerHTML = phyHtml;

  // Component Tree
  const tree = document.getElementById('componentTree');
  tree.innerHTML = '';
  for (const c of data.components) {
    const row = document.createElement('div');
    row.className = 'comp-row';
    row.innerHTML = `
      <label style="display:flex;align-items:center;gap:6px;cursor:pointer;">
        <input type="checkbox" checked data-comp="${c.component_id}" />
        <span><b>${c.component_id}</b> <small style="color:var(--muted)">(${c.component_type})</small></span>
      </label>
      <span style="color:var(--muted)">${c.volume_mm3.toFixed(1)} mm³</span>
    `;
    const chk = row.querySelector('input');
    chk.addEventListener('change', () => {
      modelGroup.traverse((obj) => {
        if (obj.name === c.component_id) obj.visible = chk.checked;
      });
    });
    row.addEventListener('click', (e) => {
      if (e.target.tagName === 'INPUT') return;
      tree.querySelectorAll('.comp-row').forEach((r) => r.classList.remove('selected'));
      row.classList.add('selected');
      modelGroup.traverse((obj) => {
        if (obj.isMesh && obj.material && obj.material.emissive) {
          obj.material.emissive.setHex(obj.name === c.component_id ? 0x332200 : 0x000000);
        }
      });
    });
    tree.appendChild(row);
  }

  // Exports
  const exp = document.getElementById('exportLinks');
  exp.innerHTML = '';
  for (const [fmt, url] of Object.entries(data.exports.urls)) {
    const ok = data.exports.verifications[fmt]?.valid;
    const a = document.createElement('a');
    a.className = 'export-link';
    a.href = url;
    a.download = '';
    a.textContent = `${fmt.toUpperCase()} ${ok === false ? '!' : '✓'}`;
    a.title = data.exports.sha256[fmt] ? `SHA256: ${data.exports.sha256[fmt]}` : fmt;
    exp.appendChild(a);
  }
}

function renderPhotoAnalysisCard(meta) {
  const card = document.getElementById('refPhotoCard');
  const out = document.getElementById('photoResults');
  if (meta.uploaded_images && meta.uploaded_images.length > 0 && meta.photo_analysis) {
    const a = meta.photo_analysis;
    state.lastAnalysis = a;
    const imgUrl = `/api/projects/${meta.project_id}/uploads/${encodeURIComponent(meta.uploaded_images[0])}`;
    document.getElementById('refPhotoImg').src = imgUrl;
    const tag = document.getElementById('refPhotoTag');
    tag.textContent = a.scale_calibrated ? 'CALIBRATED' : 'INFERRED SCALE';
    tag.className = `pill ${a.scale_calibrated ? 'pill-PASS' : 'pill-WARN'}`;
    document.getElementById('refPhotoMeta').textContent =
      `Detected: ${a.inferred_category.replaceAll('_', ' ')} (${Math.round(a.category_confidence * 100)}%) · ${a.dominant_metal_guess.replaceAll('_', ' ')}`;
    card.style.display = 'block';

    out.innerHTML = `
      <div class="micro-title">Photo Analysis (${a.image_count} image(s))</div>
      ${kvRow('Inferred Category', `${a.inferred_category} (${Math.round(a.category_confidence * 100)}%)`)}
      ${kvRow('Metal Appearance', `${a.dominant_metal_guess} (${Math.round(a.metal_confidence * 100)}%)`)}
      ${kvRow('Gemstone Guess', `${a.gemstone_guess} (${Math.round(a.gemstone_confidence * 100)}%)`)}
      ${kvRow('Specular Glare', `${a.specular_glare_pct}%`)}
      ${kvRow('Scale Calibrated', a.scale_calibrated ? `YES (${a.mm_per_pixel} mm/px)` : 'NO (INFERRED)')}
      <div style="margin-top:6px;color:var(--warn);font-size:11px;">${a.warnings.join('<br/>')}</div>
      <div style="margin-top:6px;color:var(--muted);font-size:10.5px;"><b>UNKNOWN dimensions:</b> ${a.unknown_dimensions.join(', ') || 'None'}</div>
    `;
    document.getElementById('btnApplyInferred').style.display = 'block';
  } else {
    card.style.display = 'none';
  }
}

document.getElementById('btnToggleRefPhoto').addEventListener('click', () => {
  document.getElementById('refPhotoCard').style.display = 'none';
});

async function refreshProjectMeta() {
  if (!state.projectId) return false;
  const meta = await apiJson(`/api/projects/${state.projectId}`);
  const vh = document.getElementById('versionHistory');
  vh.innerHTML = meta.versions
    .slice()
    .reverse()
    .map((v) => kvRow(`v${v.version} (${v.category})`, `${v.ring_size} · ${v.note}`))
    .join('');

  renderPhotoAnalysisCard(meta);

  const latest = await apiJson(`/api/projects/${state.projectId}/latest-build`);
  if (latest && latest.exports && latest.exports.urls && latest.exports.urls.glb) {
    applyDesignToForm(latest.design);
    if (latest.manufacturing?.profile_id) {
      document.getElementById('selMfgProfile').value = latest.manufacturing.profile_id;
    }
    renderBuildPanels(latest);
    await loadGLBFromUrl(latest.exports.urls.glb);
    document.getElementById('buildStatus').textContent =
      `Loaded v${latest.version} — Exports verified: ${latest.exports.all_verified}`;
    return true;
  }
  return false;
}

async function refreshHistoryAndPhotoOnly() {
  if (!state.projectId) return;
  const meta = await apiJson(`/api/projects/${state.projectId}`);
  const vh = document.getElementById('versionHistory');
  vh.innerHTML = meta.versions
    .slice()
    .reverse()
    .map((v) => kvRow(`v${v.version} (${v.category})`, `${v.ring_size} · ${v.note}`))
    .join('');
  renderPhotoAnalysisCard(meta);
}

async function triggerBuild(note = 'Parametric studio build') {
  const st = document.getElementById('buildStatus');
  st.textContent = 'Building B-Rep/Manifold assembly, running ray-cast checks & exports...';
  try {
    const data = await apiJson(`/api/projects/${state.projectId}/build`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        design: readDesignForm(),
        manufacturing_profile_id: document.getElementById('selMfgProfile').value,
        note,
      }),
    });
    renderBuildPanels(data);
    await loadGLBFromUrl(data.exports.urls.glb);
    await refreshHistoryAndPhotoOnly();
    st.textContent = `Built v${data.version} — Exports verified: ${data.exports.all_verified}`;
  } catch (err) {
    st.textContent = `Error: ${err.message}`;
  }
}

document.getElementById('btnBuild').addEventListener('click', () => triggerBuild());

document.getElementById('btnResize').addEventListener('click', async () => {
  const out = document.getElementById('sizingResults');
  out.textContent = 'Running non-uniform parametric resize & generating size family...';
  try {
    const design = readDesignForm();
    const sys = document.getElementById('selSizeSystem').value;
    const val = document.getElementById('inpSizeValue').value.trim();
    const data = await apiJson(`/api/projects/${state.projectId}/resize`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        design,
        target_system: sys,
        target_value: val,
        family_values: ['5', '6', '7', '8', '9'],
        manufacturing_profile_id: document.getElementById('selMfgProfile').value,
      }),
    });
    renderBuildPanels(data);
    await loadGLBFromUrl(data.exports.urls.glb);
    await refreshHistoryAndPhotoOnly();

    const rc = data.resize_comparison;
    let html = `
      <div class="micro-title">Non-Uniform Resize Result</div>
      ${kvRow('Target Size', `${rc.target_size.input_system} ${rc.target_size.input_value} (EU ${rc.target_size.eu_iso_size}, UK ${rc.target_size.uk_size})`)}
      ${kvRow('Inner Diameter', `${rc.target_size.inner_diameter_mm} mm (Δ ${rc.inner_diameter_delta_mm >= 0 ? '+' : ''}${rc.inner_diameter_delta_mm} mm)`)}
      ${kvRow('Metal Volume Delta', `${rc.metal_volume_before_mm3} -> ${rc.metal_volume_after_mm3} mm³ (${rc.metal_volume_delta_pct}%)`)}
      ${kvRow('Stone Dia Preserved', `${rc.stone_diameter_preserved_mm} mm (Unchanged)`)}
      ${kvRow('Prongs Preserved', `${rc.prong_count_preserved} × ${rc.prong_diameter_preserved_mm} mm`)}
      <div class="micro-title" style="margin-top:8px;">Size Family Matrix</div>
      <table class="mini-table">
        <tr><th>Size</th><th>ID (mm)</th><th>Vol (mm³)</th><th>Watertight</th></tr>
    `;
    for (const row of data.size_family) {
      const c = row.comparison;
      html += `<tr><td>${row.size_label}</td><td>${c.target_size.inner_diameter_mm}</td><td>${c.metal_volume_after_mm3}</td><td>${row.all_watertight ? 'PASS' : 'FAIL'}</td></tr>`;
    }
    html += '</table>';
    out.innerHTML = html;
  } catch (err) {
    out.textContent = `Resize error: ${err.message}`;
  }
});

document.getElementById('btnAnalyzePhoto').addEventListener('click', async () => {
  const files = document.getElementById('inpPhotos').files;
  const out = document.getElementById('photoResults');
  if (!files || files.length === 0) {
    out.textContent = 'Select at least one JPEG, PNG, or WebP photograph.';
    return;
  }
  out.textContent = 'Running foreground segmentation, specular glare analysis & parameter inference...';
  const fd = new FormData();
  for (const f of files) fd.append('files', f);
  const kUs = document.getElementById('inpKnownRingUs').value;
  const kSt = document.getElementById('inpKnownStoneMm').value;
  const kWd = document.getElementById('inpKnownWidthMm').value;
  if (kUs) fd.append('known_ring_size_us', kUs);
  if (kSt) fd.append('known_stone_diameter_mm', kSt);
  if (kWd) fd.append('known_outer_width_mm', kWd);

  try {
    const res = await fetch(`/api/projects/${state.projectId}/upload-photo`, { method: 'POST', body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Upload failed');
    const a = data.analysis;
    state.lastAnalysis = a;
    let html = `
      <div class="micro-title">Photo Analysis (${a.image_count} image(s))</div>
      ${kvRow('Inferred Category', `${a.inferred_category} (${Math.round(a.category_confidence * 100)}%)`)}
      ${kvRow('Metal Appearance', `${a.dominant_metal_guess} (${Math.round(a.metal_confidence * 100)}%)`)}
      ${kvRow('Gemstone Guess', `${a.gemstone_guess} (${Math.round(a.gemstone_confidence * 100)}%)`)}
      ${kvRow('Specular Glare', `${a.specular_glare_pct}%`)}
      ${kvRow('Scale Calibrated', a.scale_calibrated ? `YES (${a.mm_per_pixel} mm/px)` : 'NO (INFERRED)')}
      <div style="margin-top:6px;color:var(--warn);font-size:11px;">${a.warnings.join('<br/>')}</div>
      <div style="margin-top:6px;color:var(--muted);font-size:10.5px;"><b>UNKNOWN dimensions:</b> ${a.unknown_dimensions.join(', ') || 'None'}</div>
    `;
    out.innerHTML = html;
    document.getElementById('btnApplyInferred').style.display = 'block';
  } catch (err) {
    out.textContent = `Photo analysis error: ${err.message}`;
  }
});

document.getElementById('btnApplyInferred').addEventListener('click', () => {
  if (!state.lastAnalysis) return;
  applyDesignToForm(state.lastAnalysis.recommended_spec);
  triggerBuild('Reconstructed from photo analysis');
});

document.getElementById('btnRepair').addEventListener('click', async () => {
  try {
    const res = await apiJson(`/api/projects/${state.projectId}/repair`, { method: 'POST' });
    alert(`Repair complete on v${res.version}: ${res.repairs.length} repair action(s) logged. Post-repair watertight: ${res.after.is_watertight}`);
  } catch (err) {
    alert(`Repair error: ${err.message}`);
  }
});

document.getElementById('btnApproveReview').addEventListener('click', async () => {
  const name = document.getElementById('inpReviewerName').value.trim();
  const notes = document.getElementById('inpReviewerNotes').value.trim();
  if (!name) {
    alert('Enter reviewer name for Level 5 Human Engineering Sign-Off.');
    return;
  }
  await apiJson(`/api/projects/${state.projectId}/review`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ reviewer_name: name, reviewer_role: 'Jewelry Manufacturing Engineer', approved: true, notes: notes || 'Approved for production' }),
  });
  await triggerBuild(`Level 5 Engineering Sign-Off by ${name}`);
});

document.getElementById('btnNewProject').addEventListener('click', async () => {
  const name = prompt('Project Name:', `Jewelry Project ${new Date().toLocaleTimeString()}`);
  if (!name) return;
  const p = await apiJson('/api/projects', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name }),
  });
  await loadProjects(p.project_id);
  await triggerBuild('Initial project build');
});

document.getElementById('projectSelect').addEventListener('change', async (e) => {
  state.projectId = e.target.value;
  await refreshProjectMeta();
});

async function loadProjects(selectId = null) {
  const list = await apiJson('/api/projects');
  let projects = list.projects;
  if (projects.length === 0) {
    const created = await apiJson('/api/projects', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: 'Solitaire Demo Ring' }),
    });
    projects = [created];
  }
  const sel = document.getElementById('projectSelect');
  sel.innerHTML = '';
  for (const p of projects) {
    const opt = document.createElement('option');
    opt.value = p.project_id;
    opt.textContent = `${p.name} (${p.project_id})`;
    sel.appendChild(opt);
  }
  state.projectId = selectId || projects[0].project_id;
  sel.value = state.projectId;
  return await refreshProjectMeta();
}

async function init() {
  const [mats, cats] = await Promise.all([apiJson('/api/materials'), apiJson('/api/categories')]);
  state.materials = mats;
  state.categories = cats;

  const fillSel = (id, items, labelFn = (x) => x, valFn = (x) => x) => {
    const el = document.getElementById(id);
    for (const item of items) {
      const opt = document.createElement('option');
      opt.value = valFn(item);
      opt.textContent = labelFn(item);
      el.appendChild(opt);
    }
  };

  fillSel('selCategory', cats.categories, (x) => x.replaceAll('_', ' ').toUpperCase());
  fillSel('selMetal', mats.metals, (m) => `${m.name} (${m.density_g_cm3} g/cm³)`, (m) => m.id);
  fillSel('selSecondaryMetal', mats.metals, (m) => m.name, (m) => m.id);
  fillSel('selGemstone', mats.gemstones, (g) => `${g.name} (RI ${g.refractive_index})`, (g) => g.id);
  fillSel('selCut', cats.gemstone_cuts, (x) => x.replaceAll('_', ' ').toUpperCase());
  fillSel('selProfile', cats.ring_profiles, (x) => x.replaceAll('_', ' ').toUpperCase());
  fillSel('selMfgProfile', cats.manufacturing_profiles, (p) => p.name, (p) => p.id);

  document.getElementById('selCategory').value = 'ring_solitaire';
  document.getElementById('selMetal').value = 'gold_18k_yellow';
  document.getElementById('selGemstone').value = 'diamond';

  const loadedExisting = await loadProjects();
  if (!loadedExisting) {
    await triggerBuild('Initial startup build');
  }
}

init().catch((err) => {
  document.getElementById('buildStatus').textContent = `Init error: ${err.message}`;
});
