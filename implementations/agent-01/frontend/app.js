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
  displayMode: 'pbr',
  showBBox: false,
  sectionEnabled: false,
  measureMode: false,
  measurePoints: [],
  autoSpin: true,
};

const statusHud = document.getElementById('viewerStatusHud');
function setHud(text, show = true) {
  statusHud.textContent = text;
  statusHud.style.display = show ? 'block' : 'none';
}

// ---------------- DRAWERS ----------------
function closeAllDrawers() {
  document.querySelectorAll('.drawer').forEach((d) => d.classList.remove('open'));
  document.querySelectorAll('.btn-nav[data-drawer]').forEach((b) => b.classList.remove('active'));
}
document.querySelectorAll('.btn-nav[data-drawer]').forEach((btn) => {
  btn.addEventListener('click', () => {
    const id = btn.dataset.drawer;
    const el = document.getElementById(id);
    const wasOpen = el.classList.contains('open');
    closeAllDrawers();
    if (!wasOpen) {
      el.classList.add('open');
      btn.classList.add('active');
    }
  });
});
document.querySelectorAll('.drawer-close').forEach((b) => b.addEventListener('click', closeAllDrawers));

// ---------------- THREE.JS STUDIO SETUP ----------------
const container = document.getElementById('threeContainer');
let renderer, scene, camera, controls;
const modelGroup = new THREE.Group();
const measureGroup = new THREE.Group();
let bboxHelper = null;
let pedestal = null;
const clipPlane = new THREE.Plane(new THREE.Vector3(0, -1, 0), 0);
const raycaster = new THREE.Raycaster();
const pointer = new THREE.Vector2();

function initThree() {
  renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.2;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.localClippingEnabled = true;
  container.appendChild(renderer.domElement);

  scene = new THREE.Scene();

  try {
    const pmrem = new THREE.PMREMGenerator(renderer);
    scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.035).texture;
  } catch (err) {
    console.warn('PMREM environment fallback:', err);
  }

  camera = new THREE.PerspectiveCamera(36, 1, 0.1, 1000);
  camera.position.set(24, 18, 30);

  controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.dampingFactor = 0.06;
  controls.minDistance = 4;
  controls.maxDistance = 240;
  controls.autoRotate = state.autoSpin;
  controls.autoRotateSpeed = 1.3;
  controls.addEventListener('start', () => {
    if (state.autoSpin) {
      state.autoSpin = false;
      controls.autoRotate = false;
      document.getElementById('btnSpin').classList.remove('active');
    }
  });

  // Strong multi-point studio lighting (ensures crisp gold reflections even if PMREM is unavailable)
  scene.add(new THREE.HemisphereLight(0xfff8ec, 0x222938, 1.35));
  const keyLight = new THREE.DirectionalLight(0xfff5e0, 2.8);
  keyLight.position.set(25, 42, 30);
  scene.add(keyLight);

  const fillLight = new THREE.DirectionalLight(0xdbe8ff, 1.5);
  fillLight.position.set(-28, 20, -16);
  scene.add(fillLight);

  const rimLight = new THREE.DirectionalLight(0xffe8b8, 1.7);
  rimLight.position.set(0, -18, -32);
  scene.add(rimLight);

  pedestal = new THREE.Mesh(
    new THREE.CircleGeometry(28, 64),
    new THREE.MeshBasicMaterial({ color: 0x0b0e14, transparent: true, opacity: 0.25 })
  );
  pedestal.rotation.x = -Math.PI / 2;
  pedestal.position.y = -14;
  scene.add(pedestal);

  scene.add(modelGroup);
  scene.add(measureGroup);

  const resizeViewer = () => {
    const w = Math.max(container.clientWidth || 0, 100);
    const h = Math.max(container.clientHeight || 0, 100);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    renderer.setSize(w, h, false);
  };
  new ResizeObserver(resizeViewer).observe(container);
  window.addEventListener('resize', resizeViewer);
  resizeViewer();

  const animate = () => {
    requestAnimationFrame(animate);
    controls.update();
    renderer.render(scene, camera);
  };
  animate();
}

try {
  initThree();
} catch (err) {
  setHud(`WebGL unavailable in this browser: ${err.message}`, true);
}

// ---------------- MATERIAL UPGRADES ----------------
function findMetal(id) {
  return state.materials.metals.find((m) => m.id === id) || state.materials.metals[0];
}
function findGem(id) {
  return state.materials.gemstones.find((g) => g.id === id) || state.materials.gemstones[0];
}

function makeStudioMaterialForNode(nodeName, design) {
  const isGem =
    nodeName.includes('gem') ||
    nodeName.startsWith('stud_gem') ||
    nodeName.startsWith('drop_gem') ||
    nodeName.startsWith('tennis_gem') ||
    nodeName.startsWith('brooch_gem') ||
    nodeName.startsWith('pendant_gem');

  if (state.displayMode === 'solid') {
    return new THREE.MeshStandardMaterial({
      color: isGem ? 0x67c8ff : 0xcfd4dc,
      metalness: 0.15,
      roughness: 0.42,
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

  if (isGem && design && state.materials.gemstones.length > 0) {
    const gem = findGem(design.gemstone_id);
    return new THREE.MeshPhysicalMaterial({
      color: new THREE.Color(gem.color_hex),
      metalness: 0.0,
      roughness: gem.roughness,
      transmission: gem.transmission,
      ior: Math.min(2.333, gem.refractive_index),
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

  if (design && state.materials.metals.length > 0) {
    const isHead = nodeName.includes('head') || nodeName.includes('stud_setting');
    const metalId = isHead && design.secondary_metal_id ? design.secondary_metal_id : design.metal_id;
    const metal = findMetal(metalId);
    let rough = design.metal_finish === 'brushed' ? metal.default_roughness_brushed : metal.default_roughness_polished;
    let color = new THREE.Color(metal.base_color_hex);
    if (design.metal_finish === 'blackened') {
      color = new THREE.Color('#303036');
      rough = 0.24;
    }
    return new THREE.MeshStandardMaterial({
      color,
      metalness: 0.96,
      roughness: Math.max(0.08, rough),
      envMapIntensity: 1.7,
      clippingPlanes: state.sectionEnabled ? [clipPlane] : [],
      clipShadows: true,
    });
  }

  return new THREE.MeshStandardMaterial({ color: 0xe5b84b, metalness: 0.96, roughness: 0.12, envMapIntensity: 1.7 });
}

function refreshMaterials() {
  const design = state.lastBuild ? state.lastBuild.design : null;
  modelGroup.traverse((obj) => {
    if (obj.isMesh) {
      obj.material = makeStudioMaterialForNode(obj.name || '', design);
    }
  });
}

function fitCameraToModel(dir = new THREE.Vector3(-0.55, 0.72, 0.78)) {
  if (!camera || !controls) return;
  const box = new THREE.Box3().setFromObject(modelGroup);
  if (box.isEmpty()) return;
  const size = box.getSize(new THREE.Vector3());
  const center = box.getCenter(new THREE.Vector3());
  const maxDim = Math.max(size.x, size.y, size.z, 1);
  const dist = maxDim * 1.95;
  camera.position.copy(center).addScaledVector(dir.clone().normalize(), dist);
  controls.target.copy(center);
  controls.update();

  if (pedestal) pedestal.position.y = box.min.y - 1.5;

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
  setHud('Loading 3D model...', true);
  const loader = new GLTFLoader();
  return new Promise((resolve, reject) => {
    loader.load(
      url,
      (gltf) => {
        clearModel();
        modelGroup.add(gltf.scene);
        refreshMaterials();
        fitCameraToModel();
        setHud('', false);
        resolve(gltf.scene);
      },
      undefined,
      (err) => {
        setHud(`Failed to load 3D model: ${err?.message || err}`, true);
        reject(err);
      }
    );
  });
}

// ---------------- VIEWER CONTROLS ----------------
document.querySelectorAll('.vbtn[data-view]').forEach((btn) => {
  btn.addEventListener('click', () => {
    const v = btn.dataset.view;
    const dirs = {
      reset: new THREE.Vector3(-0.55, 0.72, 0.78),
      top: new THREE.Vector3(0, 1, 0.001),
      front: new THREE.Vector3(0, 0, 1),
      side: new THREE.Vector3(1, 0, 0),
    };
    fitCameraToModel(dirs[v] || dirs.reset);
  });
});

document.getElementById('btnSpin').addEventListener('click', (e) => {
  state.autoSpin = !state.autoSpin;
  if (controls) controls.autoRotate = state.autoSpin;
  e.target.classList.toggle('active', state.autoSpin);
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
  if (camera && controls) fitCameraToModel(camera.position.clone().sub(controls.target));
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
  document.getElementById('measureHud').style.display = state.measureMode ? 'flex' : 'none';
  if (!state.measureMode) {
    state.measurePoints = [];
    while (measureGroup.children.length) measureGroup.remove(measureGroup.children[0]);
    document.getElementById('lblMeasureDist').textContent = '';
  }
});

if (renderer) {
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
      document.getElementById('lblMeasureDist').textContent = `${dist.toFixed(3)} mm`;
    }
  });
}

document.getElementById('btnScreenshot').addEventListener('click', () => {
  if (!renderer) return;
  renderer.render(scene, camera);
  const url = renderer.domElement.toDataURL('image/png');
  const a = document.createElement('a');
  a.href = url;
  a.download = `jewelforge_${Date.now()}.png`;
  a.click();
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
      closeAllDrawers();
    });
  } else if (ext === 'stl') {
    const geo = new STLLoader().parse(buf);
    const mesh = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color: 0xe5b84b, metalness: 0.96, roughness: 0.12 }));
    modelGroup.add(mesh);
    fitCameraToModel();
    closeAllDrawers();
  } else if (ext === 'obj') {
    const text = new TextDecoder().decode(buf);
    const obj = new OBJLoader().parse(text);
    modelGroup.add(obj);
    refreshMaterials();
    fitCameraToModel();
    closeAllDrawers();
  }
});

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
  if (d.metal_finish) document.getElementById('selFinish').value = d.metal_finish;
  if (d.gemstone_id) document.getElementById('selGemstone').value = d.gemstone_id;
  if (d.gemstone_cut) document.getElementById('selCut').value = d.gemstone_cut;
  if (d.ring_size_system) document.getElementById('selSizeSystem').value = d.ring_size_system;
  if (d.ring_size_value) document.getElementById('inpSizeValue').value = d.ring_size_value;
  if (d.band_width_mm) document.getElementById('inpBandWidth').value = d.band_width_mm;
  if (d.band_thickness_mm) document.getElementById('inpBandThick').value = d.band_thickness_mm;
  if (d.stone_diameter_mm) document.getElementById('inpStoneDia').value = d.stone_diameter_mm;
  if (d.ring_profile) document.getElementById('selProfile').value = d.ring_profile;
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

  const gb = document.getElementById('gateBadge');
  gb.className = `gate-badge gate-${m.release_gate_level}`;
  gb.textContent = `GATE L${m.release_gate_level}`;

  const metalLabel = findMetal(data.design.metal_id)?.name || data.design.metal_id;
  document.getElementById('summaryPill').textContent =
    `${metalLabel} · ${mech.total_metal_mass_g.toFixed(2)} g · ${v.is_watertight ? 'Watertight' : 'Check'}`;

  document.getElementById('validationCard').innerHTML = `
    <div class="micro-title">Geometry Inspection &amp; Critic (${crit.verdict})</div>
    ${kvRow('Watertight / Manifold', `${v.is_watertight} / ${v.is_manifold} ${pill(v.passed_geometry_gate ? 'PASS' : 'FAIL')}`)}
    ${kvRow('Open / Non-Manifold Edges', `${v.open_boundary_edges} / ${v.non_manifold_edges}`)}
    ${kvRow('Metal Volume', `${v.signed_volume_mm3.toFixed(2)} mm³`)}
    ${kvRow('Wall Thickness (min / p5 / med)', `${v.min_wall_thickness_mm ?? '—'} / ${v.p5_wall_thickness_mm ?? '—'} / ${v.median_wall_thickness_mm ?? '—'} mm`)}
    ${crit.dimension_check_mm?.inner_diameter_error_mm !== undefined ? kvRow('Ring Bore Error', `${crit.dimension_check_mm.inner_diameter_error_mm} mm`) : ''}
  `;

  let mfgHtml = `<div class="micro-title">DFM Profile: ${m.profile_name}</div>`;
  for (const c of m.checks) {
    mfgHtml += kvRow(c.name, `${c.measured_value ?? ''} ${c.unit || ''} ${pill(c.status)}`);
  }
  document.getElementById('manufacturingCard').innerHTML = mfgHtml;

  let phyHtml = `
    <div class="micro-title">Mass &amp; Casting (${therm.epistemic_status})</div>
    ${kvRow('Metal Mass / Volume', `${mech.total_metal_mass_g.toFixed(3)} g (${mech.total_metal_volume_mm3.toFixed(1)} mm³)`)}
    ${kvRow('Gem Mass / Carats', `${mech.total_gem_mass_g.toFixed(3)} g (${mech.total_gem_carats.toFixed(3)} ct)`)}
    ${kvRow('Solidus / Liquidus', `${therm.solidus_c}°C / ${therm.liquidus_c}°C`)}
    ${kvRow('Wax Scale / Shrinkage', `${therm.wax_compensation_scale_factor}× (${therm.linear_shrinkage_pct}%)`)}
    ${kvRow('Chvorinov Hot-Spot Risk', therm.hot_spot_risk)}
    ${kvRow('RI / Critical Angle (TIR)', `${opt.refractive_index} / ${opt.critical_angle_tir_deg}°`)}
  `;
  document.getElementById('physicsCard').innerHTML = phyHtml;

  const tree = document.getElementById('componentTree');
  tree.innerHTML = '';
  for (const c of data.components) {
    const row = document.createElement('div');
    row.className = 'comp-row';
    row.innerHTML = `
      <label style="display:flex;align-items:center;gap:6px;cursor:pointer;">
        <input type="checkbox" checked data-comp="${c.component_id}" />
        <span><b>${c.component_id}</b></span>
      </label>
      <span style="color:var(--muted)">${c.volume_mm3.toFixed(1)} mm³</span>
    `;
    const chk = row.querySelector('input');
    chk.addEventListener('change', () => {
      modelGroup.traverse((obj) => {
        if (obj.name === c.component_id) obj.visible = chk.checked;
      });
    });
    tree.appendChild(row);
  }

  const exp = document.getElementById('exportLinks');
  exp.innerHTML = '';
  for (const [fmt, url] of Object.entries(data.exports.urls)) {
    const ok = data.exports.verifications[fmt]?.valid;
    const a = document.createElement('a');
    a.className = 'export-link';
    a.href = url;
    a.download = '';
    a.textContent = `${fmt.toUpperCase()} ${ok === false ? '!' : '✓'}`;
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
    tag.textContent = a.scale_calibrated ? 'CALIBRATED' : 'INFERRED';
    tag.className = `pill ${a.scale_calibrated ? 'pill-PASS' : 'pill-WARN'}`;
    document.getElementById('refPhotoMeta').textContent =
      `${a.inferred_category.replaceAll('_', ' ')} (${Math.round(a.category_confidence * 100)}%)`;
    card.style.display = 'block';

    out.style.display = 'block';
    out.innerHTML = `
      <div class="micro-title">Photo Analysis (${a.image_count} photo)</div>
      ${kvRow('Category', `${a.inferred_category} (${Math.round(a.category_confidence * 100)}%)`)}
      ${kvRow('Metal Guess', `${a.dominant_metal_guess} (${Math.round(a.metal_confidence * 100)}%)`)}
      ${kvRow('Scale Calibrated', a.scale_calibrated ? `YES (${a.mm_per_pixel} mm/px)` : 'NO (INFERRED)')}
      <div style="margin-top:6px;color:var(--warn);font-size:11px;">${a.warnings.join('<br/>')}</div>
      <div style="margin-top:6px;color:var(--muted);font-size:10.5px;"><b>UNKNOWN:</b> ${a.unknown_dimensions.join(', ') || 'None'}</div>
    `;
  } else {
    card.style.display = 'none';
    out.style.display = 'none';
  }
}

document.getElementById('btnToggleRefPhoto').addEventListener('click', () => {
  document.getElementById('refPhotoCard').style.display = 'none';
});

async function refreshHistoryAndPhotoOnly() {
  if (!state.projectId) return;
  const meta = await apiJson(`/api/projects/${state.projectId}`);
  document.getElementById('versionHistory').innerHTML = meta.versions
    .slice()
    .reverse()
    .map((v) => kvRow(`v${v.version} (${v.category})`, `${v.ring_size} · ${v.note}`))
    .join('');
  renderPhotoAnalysisCard(meta);
}

async function refreshProjectMeta() {
  if (!state.projectId) return false;
  const meta = await apiJson(`/api/projects/${state.projectId}`);
  document.getElementById('versionHistory').innerHTML = meta.versions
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
    return true;
  }
  return false;
}

async function triggerBuild(note = 'Studio build', customDesign = null) {
  const st = document.getElementById('buildStatus');
  st.textContent = 'Building 3D geometry & exports...';
  setHud('Building 3D model...', true);
  try {
    const data = await apiJson(`/api/projects/${state.projectId}/build`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        design: customDesign || readDesignForm(),
        manufacturing_profile_id: document.getElementById('selMfgProfile').value,
        note,
      }),
    });
    renderBuildPanels(data);
    await loadGLBFromUrl(data.exports.urls.glb);
    await refreshHistoryAndPhotoOnly();
    st.textContent = `Built v${data.version} (Verified ✓)`;
  } catch (err) {
    st.textContent = `Error: ${err.message}`;
    setHud(`Build error: ${err.message}`, true);
  }
}

document.getElementById('btnBuild').addEventListener('click', () => triggerBuild());

document.getElementById('btnResize').addEventListener('click', async () => {
  const out = document.getElementById('sizingResults');
  out.style.display = 'block';
  out.textContent = 'Resizing shank...';
  try {
    const data = await apiJson(`/api/projects/${state.projectId}/resize`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        design: readDesignForm(),
        target_system: document.getElementById('selSizeSystem').value,
        target_value: document.getElementById('inpSizeValue').value.trim(),
        family_values: ['5', '6', '7', '8', '9'],
        manufacturing_profile_id: document.getElementById('selMfgProfile').value,
      }),
    });
    renderBuildPanels(data);
    await loadGLBFromUrl(data.exports.urls.glb);
    await refreshHistoryAndPhotoOnly();
    const rc = data.resize_comparison;
    out.innerHTML = `
      ${kvRow('Target Size', `${rc.target_size.input_system} ${rc.target_size.input_value} (${rc.target_size.inner_diameter_mm} mm)`)}
      ${kvRow('Volume Delta', `${rc.metal_volume_before_mm3} -> ${rc.metal_volume_after_mm3} mm³ (${rc.metal_volume_delta_pct}%)`)}
    `;
  } catch (err) {
    out.textContent = `Resize error: ${err.message}`;
  }
});

document.getElementById('btnAnalyzePhoto').addEventListener('click', async () => {
  const files = document.getElementById('inpPhotos').files;
  const out = document.getElementById('photoResults');
  if (!files || files.length === 0) {
    out.style.display = 'block';
    out.textContent = 'Select a JPEG, PNG, or WebP photograph.';
    return;
  }
  out.style.display = 'block';
  out.textContent = 'Analyzing photo & reconstructing 3D ring...';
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
    if (a.reconstructable === false) {
      await refreshHistoryAndPhotoOnly();
      out.style.display = 'block';
      out.innerHTML = `<div class="micro-title" style="color:var(--fail);">Cannot Reconstruct Jewelry</div>
        <div style="color:var(--warn);font-size:11.5px;line-height:1.45;">${a.rejection_reason}</div>`;
      setHud('Photo rejected: non-jewelry / cluttered hand-held scene (no fabricated model generated).', true);
      return;
    }
    applyDesignToForm(a.recommended_spec);
    await triggerBuild('Reconstructed from uploaded photo', a.recommended_spec);
  } catch (err) {
    out.textContent = `Photo analysis error: ${err.message}`;
  }
});

document.getElementById('btnApproveReview').addEventListener('click', async () => {
  const name = document.getElementById('inpReviewerName').value.trim();
  if (!name) return alert('Enter engineer name.');
  await apiJson(`/api/projects/${state.projectId}/review`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      reviewer_name: name,
      reviewer_role: 'Jewelry Manufacturing Engineer',
      approved: true,
      notes: document.getElementById('inpReviewerNotes').value.trim() || 'Approved',
    }),
  });
  await triggerBuild(`Level 5 Sign-Off by ${name}`);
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
    opt.textContent = p.name;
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
  fillSel('selMetal', mats.metals, (m) => m.name, (m) => m.id);
  fillSel('selSecondaryMetal', mats.metals, (m) => m.name, (m) => m.id);
  fillSel('selGemstone', mats.gemstones, (g) => g.name, (g) => g.id);
  fillSel('selCut', cats.gemstone_cuts, (x) => x.replaceAll('_', ' ').toUpperCase());
  fillSel('selProfile', cats.ring_profiles, (x) => x.replaceAll('_', ' ').toUpperCase());
  fillSel('selMfgProfile', cats.manufacturing_profiles, (p) => p.name, (p) => p.id);

  const loadedExisting = await loadProjects();
  if (!loadedExisting) {
    await triggerBuild('Initial startup build');
  }
}

init().catch((err) => {
  setHud(`Init error: ${err.message}`, true);
});
