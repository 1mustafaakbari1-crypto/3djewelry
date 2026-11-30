import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { OBJLoader } from 'three/addons/loaders/OBJLoader.js';
import { MTLLoader } from 'three/addons/loaders/MTLLoader.js';
import { STLLoader } from 'three/addons/loaders/STLLoader.js';
import { ThreeMFLoader } from 'three/addons/loaders/3MFLoader.js';
import { GLTFExporter } from 'three/addons/exporters/GLTFExporter.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

// ============================================================================
// STATE
// ============================================================================
let catalog = null;
let currentProject = null;
let currentSnapshot = null;
let shadeMode = 'pbr'; // pbr | solid | wire | normals
let showBBox = true;
let measureMode = false;
let measurePoints = [];
let selectedComponentName = null;

// ============================================================================
// THREE.JS REAL-TIME PBR + REFRACTION/DISPERSION STUDIO SETUP
// ============================================================================
const canvas = document.getElementById('three-canvas');
const shell = document.getElementById('viewport-shell');

const renderer = new THREE.WebGLRenderer({
  canvas,
  antialias: true,
  preserveDrawingBuffer: true, // Required for genuine Screenshot PNG capture
  powerPreference: 'high-performance',
});
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.18;
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.localClippingEnabled = false;

const scene = new THREE.Scene();

// Procedural HDR Jewelry Light-Tent + RoomEnvironment via PMREMGenerator
const pmrem = new THREE.PMREMGenerator(renderer);
const studioEnvScene = new RoomEnvironment();
// Add overhead & rim jewelers' softbox panels inside environment for crisp gold & diamond reflections
const topSoftbox = new THREE.Mesh(
  new THREE.PlaneGeometry(14, 14),
  new THREE.MeshBasicMaterial({ color: new THREE.Color(3.2, 3.15, 3.05), side: THREE.DoubleSide })
);
topSoftbox.position.set(0, 8, 2);
topSoftbox.rotation.x = Math.PI / 2;
studioEnvScene.add(topSoftbox);

const rimStripL = new THREE.Mesh(
  new THREE.PlaneGeometry(3, 12),
  new THREE.MeshBasicMaterial({ color: new THREE.Color(2.4, 2.45, 2.6), side: THREE.DoubleSide })
);
rimStripL.position.set(-9, 3, 4);
rimStripL.lookAt(0, 0, 0);
studioEnvScene.add(rimStripL);

const rimStripR = rimStripL.clone();
rimStripR.position.set(9, 3, 4);
rimStripR.lookAt(0, 0, 0);
studioEnvScene.add(rimStripR);

const envRT = pmrem.fromScene(studioEnvScene, 0.035);
scene.environment = envRT.texture;

const camera = new THREE.PerspectiveCamera(36, 1, 0.1, 1000);
camera.position.set(22, 18, 32);

const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.dampingFactor = 0.06;
controls.autoRotate = false;
controls.autoRotateSpeed = 2.0;

// Key, Fill, Rim Studio Lights + Ground Contact Shadow Plane
const keyLight = new THREE.DirectionalLight(0xfffbf2, 2.2);
keyLight.position.set(16, 32, 22);
keyLight.castShadow = true;
keyLight.shadow.mapSize.set(1024, 1024);
keyLight.shadow.bias = -0.0005;
scene.add(keyLight);

const fillLight = new THREE.DirectionalLight(0xeef4ff, 1.1);
fillLight.position.set(-22, 12, 18);
scene.add(fillLight);

const rimLight = new THREE.DirectionalLight(0xffffff, 1.3);
rimLight.position.set(0, 18, -26);
scene.add(rimLight);

const shadowPlane = new THREE.Mesh(
  new THREE.PlaneGeometry(200, 200),
  new THREE.ShadowMaterial({ opacity: 0.34 })
);
shadowPlane.rotation.x = -Math.PI / 2;
shadowPlane.position.y = -12;
shadowPlane.receiveShadow = true;
scene.add(shadowPlane);

const modelRoot = new THREE.Group();
scene.add(modelRoot);

let bboxHelper = null;
const measureGroup = new THREE.Group();
scene.add(measureGroup);

const clipPlane = new THREE.Plane(new THREE.Vector3(-1, 0, 0), 0);

function resizeViewport() {
  const w = Math.max(100, shell.clientWidth);
  const h = Math.max(100, shell.clientHeight);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
  renderer.setSize(w, h, false);
}
window.addEventListener('resize', resizeViewport);
resizeViewport();

function animate() {
  requestAnimationFrame(animate);
  controls.update();
  renderer.render(scene, camera);
}
animate();

// ============================================================================
// MATERIAL & SHADING MANAGEMENT
// ============================================================================
const solidClayMat = new THREE.MeshStandardMaterial({
  color: 0xb0b8c5,
  roughness: 0.42,
  metalness: 0.08,
});
const normalMat = new THREE.MeshNormalMaterial({ flatShading: false });

function upgradeJewelryMaterials(rootObj) {
  rootObj.traverse((node) => {
    if (!node.isMesh) return;
    node.castShadow = true;
    node.receiveShadow = true;

    const extras = node.userData || {};
    const matExtras = (node.material && node.material.userData) || {};
    const jfMat = matExtras.jewelforge_material || extras.jewelforge_material;

    if (jfMat && (matExtras.is_gemstone || extras.is_gemstone)) {
      node.geometry.computeVertexNormals();
      node.material = new THREE.MeshPhysicalMaterial({
        color: new THREE.Color(jfMat.color_hex || '#ffffff'),
        metalness: 0.0,
        roughness: Number(jfMat.roughness ?? 0.01),
        transmission: Number(jfMat.transmission ?? 0.96),
        ior: Number(jfMat.ior ?? 2.417),
        dispersion: Number(jfMat.dispersion ?? 0.044) * 8.0,
        thickness: 4.8,
        attenuationColor: new THREE.Color(jfMat.attenuation_color_hex || '#ffffff'),
        attenuationDistance: Number(jfMat.attenuation_distance_mm ?? 12.0),
        envMapIntensity: 2.5,
        transparent: true,
        side: THREE.DoubleSide,
      });
    } else if (jfMat) {
      node.material = new THREE.MeshPhysicalMaterial({
        color: new THREE.Color(jfMat.color_hex || '#F4C44E'),
        metalness: Number(jfMat.metalness ?? 1.0),
        roughness: Number(jfMat.roughness ?? 0.06),
        clearcoat: Number(jfMat.clearcoat ?? 0.12),
        envMapIntensity: 1.85,
      });
    } else if (node.material) {
      node.material.envMapIntensity = 1.65;
    }

    if (node.material) {
      node.material.clippingPlanes = [clipPlane];
      node.material.clipShadows = true;
      node.userData.pbrMaterial = node.material;
    }
  });
}

function applyShadingMode() {
  modelRoot.traverse((node) => {
    if (!node.isMesh) return;
    const basePbr = node.userData.pbrMaterial || node.material;
    if (shadeMode === 'pbr') {
      node.material = basePbr;
      node.material.wireframe = false;
    } else if (shadeMode === 'wire') {
      node.material = basePbr;
      node.material.wireframe = true;
    } else if (shadeMode === 'solid') {
      const m = solidClayMat.clone();
      m.clippingPlanes = [clipPlane];
      node.material = m;
    } else if (shadeMode === 'normals') {
      const m = normalMat.clone();
      m.clippingPlanes = [clipPlane];
      node.material = m;
    }
    // Highlight selected component subtly
    if (node.material && node.material.emissive) {
      const compName = node.name || (node.parent && node.parent.name) || '';
      node.material.emissive = new THREE.Color(compName === selectedComponentName ? 0x332400 : 0x000000);
    }
  });
}

function updateSceneBoundsAndCamera(resetCam = true) {
  if (bboxHelper) {
    scene.remove(bboxHelper);
    bboxHelper = null;
  }
  const box = new THREE.Box3().setFromObject(modelRoot);
  if (box.isEmpty()) return;

  const size = new THREE.Vector3();
  const center = new THREE.Vector3();
  box.getSize(size);
  box.getCenter(center);

  shadowPlane.position.y = box.min.y - 0.15;

  if (showBBox) {
    bboxHelper = new THREE.Box3Helper(box, 0xf4c44e);
    scene.add(bboxHelper);
  }

  const maxDim = Math.max(size.x, size.y, size.z, 5);
  document.getElementById('clip-slider').min = (-maxDim * 0.7).toFixed(1);
  document.getElementById('clip-slider').max = (maxDim * 0.7).toFixed(1);

  if (resetCam) {
    controls.target.copy(center);
    camera.position.set(center.x + maxDim * 1.15, center.y + maxDim * 0.85, center.z + maxDim * 1.65);
    camera.near = Math.max(0.05, maxDim * 0.005);
    camera.far = maxDim * 40;
    camera.updateProjectionMatrix();
    controls.update();
  }

  document.getElementById('viewer-hud').textContent =
    `Overall BBox: ${size.x.toFixed(2)} × ${size.y.toFixed(2)} × ${size.z.toFixed(2)} mm | Shading: ${shadeMode.toUpperCase()}`;
  updateDimensionsPanel(size);
}

function updateDimensionsPanel(sizeVec) {
  const boxEl = document.getElementById('dimensions-box');
  let txt = `X Width : ${sizeVec.x.toFixed(3)} mm\nY Height: ${sizeVec.y.toFixed(3)} mm\nZ Depth : ${sizeVec.z.toFixed(3)} mm`;
  if (currentSnapshot && currentSnapshot.spec) {
    txt += `\nInner Bore Ø: ${Number(currentSnapshot.spec.inner_diameter_mm).toFixed(3)} mm (US ${currentSnapshot.spec.ring_size_us})`;
  }
  if (measurePoints.length === 2) {
    const d = measurePoints[0].distanceTo(measurePoints[1]);
    txt += `\n\n[3D Caliper Distance]: ${d.toFixed(3)} mm`;
  } else if (measureMode) {
    txt += `\n\n[3D Caliper Active]: Click ${2 - measurePoints.length} surface point(s)...`;
  }
  boxEl.textContent = txt;
}

// ============================================================================
// LOAD GLB / OBJ+MTL / STL / 3MF / STEP INTO VIEWER
// ============================================================================
const gltfLoader = new GLTFLoader();

async function loadGLBUrl(url, resetCam = true, formatBanner = '') {
  const banner = document.getElementById('format-notice');
  if (formatBanner) {
    banner.textContent = formatBanner;
    banner.hidden = false;
  } else {
    banner.hidden = true;
  }

  return new Promise((resolve, reject) => {
    gltfLoader.load(
      url,
      (gltf) => {
        modelRoot.clear();
        clearMeasurementMarkers();
        upgradeJewelryMaterials(gltf.scene);
        modelRoot.add(gltf.scene);
        applyShadingMode();
        updateSceneBoundsAndCamera(resetCam);
        renderComponentTree();
        resolve(gltf);
      },
      undefined,
      (err) => reject(err)
    );
  });
}

// ============================================================================
// COMPONENT TREE & RAYCAST SELECTION / VISIBILITY
// ============================================================================
function getTopComponentNodes() {
  if (!modelRoot.children.length) return [];
  const rootScene = modelRoot.children[0];
  return rootScene.children.length ? rootScene.children : [rootScene];
}

function renderComponentTree() {
  const container = document.getElementById('component-tree');
  container.innerHTML = '';
  const nodes = getTopComponentNodes();
  nodes.forEach((n) => {
    const row = document.createElement('div');
    row.className = 'comp-row' + (selectedComponentName === n.name ? ' selected' : '');
    const titleSpan = document.createElement('span');
    const disp = (n.userData && n.userData.display_name) || n.name || 'Component';
    titleSpan.textContent = disp;
    titleSpan.style.flex = '1';

    const visChk = document.createElement('input');
    visChk.type = 'checkbox';
    visChk.checked = n.visible;
    visChk.title = 'Toggle visibility';
    visChk.addEventListener('click', (ev) => {
      ev.stopPropagation();
      n.visible = visChk.checked;
    });

    row.addEventListener('click', () => {
      selectedComponentName = n.name;
      applyShadingMode();
      renderComponentTree();
      showSelectedComponentDetails(n);
    });

    row.appendChild(titleSpan);
    row.appendChild(visChk);
    container.appendChild(row);
  });
}

function showSelectedComponentDetails(node) {
  const det = document.getElementById('selected-comp-detail');
  const ud = node.userData || {};
  let matchSpec = null;
  if (currentSnapshot && currentSnapshot.spec && currentSnapshot.spec.components) {
    matchSpec = currentSnapshot.spec.components.find((c) => c.component_id === node.name);
  }
  const info = matchSpec || ud;
  det.textContent = JSON.stringify(info, null, 2);
}

// 3D Viewport Click: Caliper Measurement OR Component Raycast Selection
const raycaster = new THREE.Raycaster();
const pointerNDC = new THREE.Vector2();

function clearMeasurementMarkers() {
  measurePoints = [];
  measureGroup.clear();
}

canvas.addEventListener('pointerdown', (ev) => {
  if (ev.button !== 0) return;
  const rect = canvas.getBoundingClientRect();
  pointerNDC.x = ((ev.clientX - rect.left) / rect.width) * 2 - 1;
  pointerNDC.y = -((ev.clientY - rect.top) / rect.height) * 2 + 1;
  raycaster.setFromCamera(pointerNDC, camera);

  const hits = raycaster.intersectObjects(modelRoot.children, true).filter((h) => h.object.visible);
  if (!hits.length) return;

  if (measureMode) {
    if (measurePoints.length >= 2) clearMeasurementMarkers();
    const pt = hits[0].point.clone();
    measurePoints.push(pt);
    const marker = new THREE.Mesh(
      new THREE.SphereGeometry(0.28, 16, 16),
      new THREE.MeshBasicMaterial({ color: 0xff4757 })
    );
    marker.position.copy(pt);
    measureGroup.add(marker);

    if (measurePoints.length === 2) {
      const lineGeo = new THREE.BufferGeometry().setFromPoints(measurePoints);
      const line = new THREE.Line(lineGeo, new THREE.LineBasicMaterial({ color: 0xf4c44e, linewidth: 2 }));
      measureGroup.add(line);
    }
    const box = new THREE.Box3().setFromObject(modelRoot);
    const sz = new THREE.Vector3();
    box.getSize(sz);
    updateDimensionsPanel(sz);
  } else {
    let obj = hits[0].object;
    while (obj.parent && obj.parent !== modelRoot && obj.parent !== modelRoot.children[0]) {
      obj = obj.parent;
    }
    selectedComponentName = obj.name;
    applyShadingMode();
    renderComponentTree();
    showSelectedComponentDetails(obj);
  }
});

// ============================================================================
// VIEWER TOOLBAR CONTROLS
// ============================================================================
document.querySelectorAll('[data-cam]').forEach((btn) => {
  btn.addEventListener('click', () => {
    const mode = btn.dataset.cam;
    const box = new THREE.Box3().setFromObject(modelRoot);
    const center = new THREE.Vector3();
    const size = new THREE.Vector3();
    box.getCenter(center);
    box.getSize(size);
    const dist = Math.max(size.x, size.y, size.z, 10) * 2.1;
    controls.target.copy(center);

    if (mode === 'front') camera.position.set(center.x, center.y, center.z + dist);
    else if (mode === 'back') camera.position.set(center.x, center.y, center.z - dist);
    else if (mode === 'left') camera.position.set(center.x - dist, center.y, center.z);
    else if (mode === 'right') camera.position.set(center.x + dist, center.y, center.z);
    else if (mode === 'top') camera.position.set(center.x, center.y + dist, center.z + 0.01);
    else if (mode === 'bottom') camera.position.set(center.x, center.y - dist, center.z + 0.01);
    else camera.position.set(center.x + dist * 0.65, center.y + dist * 0.48, center.z + dist * 0.85);
    controls.update();
  });
});

document.querySelectorAll('[data-shade]').forEach((btn) => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('[data-shade]').forEach((b) => b.classList.remove('active'));
    btn.classList.add('active');
    shadeMode = btn.dataset.shade;
    applyShadingMode();
    updateSceneBoundsAndCamera(false);
  });
});

document.getElementById('btn-turntable').addEventListener('click', (ev) => {
  controls.autoRotate = !controls.autoRotate;
  ev.currentTarget.classList.toggle('active', controls.autoRotate);
});

document.getElementById('btn-bbox').addEventListener('click', (ev) => {
  showBBox = !showBBox;
  ev.currentTarget.classList.toggle('active', showBBox);
  updateSceneBoundsAndCamera(false);
});

document.getElementById('btn-measure').addEventListener('click', (ev) => {
  measureMode = !measureMode;
  ev.currentTarget.classList.toggle('active', measureMode);
  if (!measureMode) clearMeasurementMarkers();
  updateSceneBoundsAndCamera(false);
});

document.getElementById('btn-screenshot').addEventListener('click', () => {
  renderer.render(scene, camera);
  const url = renderer.domElement.toDataURL('image/png');
  const a = document.createElement('a');
  a.href = url;
  a.download = `${currentProject ? currentProject.project_id : 'jewelforge'}_viewport_capture.png`;
  a.click();
});

document.getElementById('btn-fullscreen').addEventListener('click', () => {
  if (!document.fullscreenElement) shell.requestFullscreen();
  else document.exitFullscreen();
});

// Cross-section clipping controls
function syncClippingPlane() {
  const enabled = document.getElementById('clip-enable').checked;
  const axis = document.getElementById('clip-axis').value;
  const val = parseFloat(document.getElementById('clip-slider').value);
  renderer.localClippingEnabled = enabled;
  if (axis === 'x') clipPlane.normal.set(-1, 0, 0);
  else if (axis === 'y') clipPlane.normal.set(0, -1, 0);
  else clipPlane.normal.set(0, 0, -1);
  clipPlane.constant = val;
  document.getElementById('clip-readout').textContent = enabled ? `${axis.toUpperCase()} <= ${val.toFixed(1)} mm` : 'Off';
}
document.getElementById('clip-enable').addEventListener('change', syncClippingPlane);
document.getElementById('clip-axis').addEventListener('change', syncClippingPlane);
document.getElementById('clip-slider').addEventListener('input', syncClippingPlane);

document.getElementById('exposure-slider').addEventListener('input', (ev) => {
  renderer.toneMappingExposure = parseFloat(ev.target.value);
});

// Local File Import (.glb, .gltf, .obj + .mtl, .stl, .3mf, .step)
document.getElementById('local-file-import').addEventListener('change', async (ev) => {
  const files = Array.from(ev.target.files || []);
  if (!files.length) return;
  const banner = document.getElementById('format-notice');
  banner.hidden = true;

  const mtlFile = files.find((f) => f.name.toLowerCase().endsWith('.mtl'));
  const mainFile = files.find((f) => !f.name.toLowerCase().endsWith('.mtl')) || files[0];
  const ext = mainFile.name.split('.').pop().toLowerCase();

  if (ext === 'glb' || ext === 'gltf') {
    const url = URL.createObjectURL(mainFile);
    await loadGLBUrl(url, true);
  } else if (ext === 'stl') {
    const buf = await mainFile.arrayBuffer();
    const geom = new STLLoader().parse(buf);
    geom.computeVertexNormals();
    const mesh = new THREE.Mesh(geom, solidClayMat.clone());
    mesh.name = mainFile.name;
    modelRoot.clear();
    modelRoot.add(mesh);
    banner.textContent = 'STL format notice: STL stores triangle coordinates only (no PBR material or alloy metadata). Displayed in neutral inspection clay.';
    banner.hidden = false;
    updateSceneBoundsAndCamera(true);
    renderComponentTree();
  } else if (ext === 'obj') {
    const objText = await mainFile.text();
    const loader = new OBJLoader();
    if (mtlFile) {
      const mtlText = await mtlFile.text();
      const materials = new MTLLoader().parse(mtlText, '');
      materials.preload();
      loader.setMaterials(materials);
    }
    const objGroup = loader.parse(objText);
    upgradeJewelryMaterials(objGroup);
    modelRoot.clear();
    modelRoot.add(objGroup);
    updateSceneBoundsAndCamera(true);
    renderComponentTree();
  } else if (ext === '3mf') {
    const buf = await mainFile.arrayBuffer();
    const group3mf = new ThreeMFLoader().parse(buf);
    upgradeJewelryMaterials(group3mf);
    modelRoot.clear();
    modelRoot.add(group3mf);
    updateSceneBoundsAndCamera(true);
    renderComponentTree();
  } else if (ext === 'step' || ext === 'stp') {
    const fd = new FormData();
    fd.append('file', mainFile);
    const resp = await fetch('/api/import-convert', { method: 'POST', body: fd });
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    await loadGLBUrl(url, true, 'STEP AP214 solid tessellated via OpenCascade 8.0 kernel for real-time WebGL inspection.');
  }
});

// Export current live Three.js scene to GLB
document.getElementById('btn-export-scene-glb').addEventListener('click', () => {
  const exporter = new GLTFExporter();
  exporter.parse(
    modelRoot,
    (result) => {
      const blob = new Blob([result], { type: 'model/gltf-binary' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = 'jewelforge_viewer_scene.glb';
      a.click();
    },
    (err) => alert('GLB export error: ' + err),
    { binary: true }
  );
});

// ============================================================================
// SIDEBAR TABS & API INTEGRATION (RELATIVE `/api/...` ROUTES ONLY)
// ============================================================================
document.querySelectorAll('.tab-btn').forEach((btn) => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('.tab-btn').forEach((b) => b.classList.remove('active'));
    document.querySelectorAll('.tab-pane').forEach((p) => p.classList.remove('active'));
    btn.classList.add('active');
    document.getElementById(btn.dataset.tab).classList.add('active');
  });
});

async function apiJSON(url, options = {}) {
  const res = await fetch(url, options);
  if (!res.ok) {
    const errText = await res.text();
    throw new Error(errText || `HTTP ${res.status}`);
  }
  return res.json();
}

function populateSelect(id, entries, labelFn = (x) => x, valFn = (x) => x) {
  const sel = document.getElementById(id);
  sel.innerHTML = '';
  entries.forEach((item) => {
    const opt = document.createElement('option');
    opt.value = valFn(item);
    opt.textContent = labelFn(item);
    sel.appendChild(opt);
  });
}

function syncFormsFromSnapshot(snap) {
  const s = snap.spec;
  document.getElementById('cad-category').value = s.category;
  document.getElementById('cad-shank-profile').value = s.shank_profile;
  document.getElementById('cad-gem-cut').value = s.gem_cut;
  document.getElementById('cad-band-width').value = s.band_width_mm;
  document.getElementById('cad-band-thick').value = s.band_thickness_mm;
  document.getElementById('cad-stone-d').value = s.center_stone_diameter_mm;
  document.getElementById('cad-prong-count').value = s.prong_count;
  document.getElementById('cad-prong-d').value = s.prong_diameter_mm;
  document.getElementById('cad-gallery-h').value = s.gallery_height_mm;
  document.getElementById('cad-engraving').value = s.engraving_text || '';
  document.getElementById('cad-milgrain').checked = Boolean(s.milgrain_enabled);
  document.getElementById('cad-chain-style').value = s.chain_style || 'cable';
  document.getElementById('cad-chain-links').value = s.chain_link_count || 12;

  document.getElementById('mat-primary-metal').value = s.primary_metal_id;
  document.getElementById('mat-secondary-metal').value = s.secondary_metal_id;
  document.getElementById('mat-finish').value = s.finish_id;
  document.getElementById('mat-primary-gem').value = s.primary_gem_id;
  document.getElementById('mat-accent-gem').value = s.accent_gem_id;

  if (snap.manufacturing_report) {
    document.getElementById('mfg-profile-select').value = snap.manufacturing_report.profile_id;
  }

  // Release Gate Pill
  const gateBanner = document.getElementById('release-gate-banner');
  gateBanner.textContent = snap.release_gate;

  // Material datasheet
  const mInfo = catalog.metals[s.primary_metal_id];
  const fInfo = catalog.finishes[s.finish_id];
  const gInfo = catalog.gemstones[s.primary_gem_id];
  document.getElementById('material-datasheet').textContent = JSON.stringify(
    { alloy: mInfo, surface_finish: fInfo, primary_gemstone: gInfo },
    null,
    2
  );

  // Physics & FEA Summary
  document.getElementById('physics-summary-box').textContent = JSON.stringify(snap.physics_summary, null, 2);

  // QC & Manufacturing Summary
  document.getElementById('qc-mfg-box').textContent = JSON.stringify(
    {
      release_gate: snap.release_gate,
      geometry_validation: snap.validation_report,
      manufacturing_assessment: snap.manufacturing_report,
      human_signoff: snap.human_signoff,
    },
    null,
    2
  );

  // Multi-view Critic Inspection PNG
  document.getElementById('inspection-sheet-img').src =
    `/api/projects/${currentProject.project_id}/versions/${snap.version}/inspection_sheet.png?t=${Date.now()}`;
}

function collectEditedSpec() {
  const base = JSON.parse(JSON.stringify(currentSnapshot.spec));
  base.category = document.getElementById('cad-category').value;
  base.shank_profile = document.getElementById('cad-shank-profile').value;
  base.gem_cut = document.getElementById('cad-gem-cut').value;
  base.band_width_mm = parseFloat(document.getElementById('cad-band-width').value);
  base.band_thickness_mm = parseFloat(document.getElementById('cad-band-thick').value);
  base.center_stone_diameter_mm = parseFloat(document.getElementById('cad-stone-d').value);
  base.prong_count = parseInt(document.getElementById('cad-prong-count').value, 10);
  base.prong_diameter_mm = parseFloat(document.getElementById('cad-prong-d').value);
  base.gallery_height_mm = parseFloat(document.getElementById('cad-gallery-h').value);
  base.engraving_text = document.getElementById('cad-engraving').value;
  base.milgrain_enabled = document.getElementById('cad-milgrain').checked;
  base.chain_style = document.getElementById('cad-chain-style').value;
  base.chain_link_count = parseInt(document.getElementById('cad-chain-links').value, 10);

  base.primary_metal_id = document.getElementById('mat-primary-metal').value;
  base.secondary_metal_id = document.getElementById('mat-secondary-metal').value;
  base.finish_id = document.getElementById('mat-finish').value;
  base.primary_gem_id = document.getElementById('mat-primary-gem').value;
  base.accent_gem_id = document.getElementById('mat-accent-gem').value;
  return base;
}

async function selectProject(projectId, targetVersion = null) {
  setStatus(`Loading project ${projectId}...`);
  currentProject = await apiJSON(`/api/projects/${projectId}`);
  const verSel = document.getElementById('version-select');
  verSel.innerHTML = '';
  currentProject.versions.forEach((v) => {
    const opt = document.createElement('option');
    opt.value = v.version;
    opt.textContent = `v${v.version} — ${v.change_summary} (${v.release_gate.split('—')[0].trim()})`;
    verSel.appendChild(opt);
  });

  const vNum = targetVersion || currentProject.current_version;
  verSel.value = vNum;
  currentSnapshot = currentProject.versions.find((v) => v.version === Number(vNum)) || currentProject.versions[currentProject.versions.length - 1];
  syncFormsFromSnapshot(currentSnapshot);

  await loadGLBUrl(`/api/projects/${projectId}/versions/${currentSnapshot.version}/preview.glb?t=${Date.now()}`, true);

  if (currentProject.versions.length >= 2) {
    const diff = await apiJSON(`/api/projects/${projectId}/compare?v_a=1&v_b=${currentSnapshot.version}`);
    document.getElementById('version-diff-box').textContent = JSON.stringify(diff, null, 2);
  } else {
    document.getElementById('version-diff-box').textContent = `v1 Baseline created at ${currentSnapshot.created_at_utc}\nMake any CAD, Material, or Ring Size edit to record v2 and inspect diffs.`;
  }
  setStatus(`Ready · ${currentProject.name} (v${currentSnapshot.version})`);
}

async function refreshProjectList(selectId = null) {
  const data = await apiJSON('/api/projects');
  const sel = document.getElementById('project-select');
  sel.innerHTML = '';
  data.projects.forEach((p) => {
    const opt = document.createElement('option');
    opt.value = p.project_id;
    opt.textContent = `${p.name} [v${p.current_version}]`;
    sel.appendChild(opt);
  });
  const chosen = selectId || (data.projects[0] && data.projects[0].project_id);
  if (chosen) {
    sel.value = chosen;
    await selectProject(chosen);
  }
}

function setStatus(msg) {
  document.getElementById('status-line').textContent = msg;
}

// ============================================================================
// WIRE ACTION BUTTONS
// ============================================================================
document.getElementById('project-select').addEventListener('change', (ev) => selectProject(ev.target.value));
document.getElementById('version-select').addEventListener('change', (ev) => selectProject(currentProject.project_id, Number(ev.target.value)));

document.getElementById('btn-create-project').addEventListener('click', async () => {
  const name = document.getElementById('new-proj-name').value.trim() || 'Custom Jewelry Project';
  const cat = document.getElementById('new-proj-cat').value;
  setStatus('Generating baseline parametric CAD, FEA & QC...');
  const created = await apiJSON('/api/projects', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      name,
      spec: { spec_id: 'init', title: name, category: cat },
      manufacturing_profile_id: document.getElementById('mfg-profile-select').value,
    }),
  });
  await refreshProjectList(created.project_id);
});

async function submitRebuild(summaryText) {
  setStatus(`Building: ${summaryText}...`);
  const spec = collectEditedSpec();
  const mfgId = document.getElementById('mfg-profile-select').value;
  const updated = await apiJSON(`/api/projects/${currentProject.project_id}/build`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      spec,
      change_summary: summaryText,
      manufacturing_profile_id: mfgId,
      auto_repair: true,
    }),
  });
  await refreshProjectList(updated.project_id);
}

document.getElementById('btn-rebuild-cad').addEventListener('click', () => submitRebuild('Parametric CAD & micro-detail update'));
document.getElementById('btn-apply-materials').addEventListener('click', () => submitRebuild('Alloy & gemstone material update'));
document.getElementById('btn-reassess-mfg').addEventListener('click', () => submitRebuild('Manufacturing profile & QC re-verification'));

// Reconstruction actions
document.getElementById('btn-run-recon').addEventListener('click', async () => {
  const input = document.getElementById('photo-upload');
  if (!input.files.length) {
    alert('Select 1 or more JPEG/PNG/WebP photographs first, or click one of the Built-In Sample Photo buttons below.');
    return;
  }
  setStatus('Running computer-vision segmentation & confidence-aware 3D reconstruction...');
  const fd = new FormData();
  Array.from(input.files).forEach((f) => fd.append('files', f));
  fd.append('view_roles', document.getElementById('photo-roles').value);
  const rUs = document.getElementById('recon-ring-us').value;
  const sMm = document.getElementById('recon-stone-mm').value;
  if (rUs) fd.append('known_ring_size_us', rUs);
  if (sMm) fd.append('known_center_stone_mm', sMm);
  fd.append('manufacturing_profile_id', document.getElementById('mfg-profile-select').value);

  const res = await apiJSON(`/api/projects/${currentProject.project_id}/upload-photos`, { method: 'POST', body: fd });
  document.getElementById('recon-report').textContent = JSON.stringify(res.reconstruction_analysis, null, 2);
  await refreshProjectList(currentProject.project_id);
});

document.getElementById('btn-sample-recon-2v').addEventListener('click', async () => {
  setStatus('Running calibrated 2-view (front + side) reconstruction...');
  const res = await apiJSON(`/api/projects/${currentProject.project_id}/reconstruct-sample?multiview=true&calibrated=true`, { method: 'POST' });
  document.getElementById('recon-report').textContent = JSON.stringify(res.reconstruction_analysis, null, 2);
  await refreshProjectList(currentProject.project_id);
});

document.getElementById('btn-sample-recon-1v').addEventListener('click', async () => {
  setStatus('Running uncalibrated single-photo reconstruction (marking hidden depth INFERRED)...');
  const res = await apiJSON(`/api/projects/${currentProject.project_id}/reconstruct-sample?multiview=false&calibrated=false`, { method: 'POST' });
  document.getElementById('recon-report').textContent = JSON.stringify(res.reconstruction_analysis, null, 2);
  await refreshProjectList(currentProject.project_id);
});

// Ring Sizing Engine actions
document.getElementById('btn-convert-size').addEventListener('click', async () => {
  const sys = document.getElementById('size-system').value;
  const val = document.getElementById('size-value').value;
  const conv = await apiJSON(`/api/ring-size/convert?system=${encodeURIComponent(sys)}&value=${encodeURIComponent(val)}`);
  document.getElementById('size-conversion-card').textContent = JSON.stringify(conv, null, 2);
});

document.getElementById('btn-apply-resize').addEventListener('click', async () => {
  const sys = document.getElementById('size-system').value;
  const rawVal = document.getElementById('size-value').value.trim();
  const targetVal = sys === 'UK' ? rawVal : parseFloat(rawVal);
  setStatus(`Parametrically resizing ring shank to ${sys} ${rawVal} (zero uniform scaling)...`);
  const res = await apiJSON(`/api/projects/${currentProject.project_id}/resize`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      target_value: targetVal,
      target_system: sys,
      manufacturing_profile_id: document.getElementById('mfg-profile-select').value,
    }),
  });
  document.getElementById('size-conversion-card').textContent = JSON.stringify(res.resize_report, null, 2);
  await refreshProjectList(currentProject.project_id);
});

document.getElementById('btn-size-family').addEventListener('click', async () => {
  setStatus('Generating & measuring US 5–10 size family...');
  const res = await apiJSON(`/api/projects/${currentProject.project_id}/size-family`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ us_sizes: [5, 6, 7, 8, 9, 10] }),
  });
  document.getElementById('size-family-table').textContent = JSON.stringify(res.size_family, null, 2);
  setStatus('Verified US 5–10 size family bore & stone-invariance.');
});

// Level 5 Human Review Signoff
document.getElementById('btn-signoff').addEventListener('click', async () => {
  const name = document.getElementById('reviewer-name').value.trim();
  const qual = document.getElementById('reviewer-qual').value.trim();
  const notes = document.getElementById('reviewer-notes').value.trim();
  if (!name || !qual) {
    alert('Enter Reviewer Full Name and Qualification to record Level 5 sign-off.');
    return;
  }
  await apiJSON(`/api/projects/${currentProject.project_id}/signoff`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      version: currentSnapshot.version,
      reviewer_name: name,
      reviewer_qualification: qual,
      approved: true,
      review_notes: notes,
    }),
  });
  await selectProject(currentProject.project_id, currentSnapshot.version);
});

// Verified Multi-Format Exports
document.getElementById('btn-generate-exports').addEventListener('click', async () => {
  setStatus('Exporting & independently reloading STEP, STL, 3MF, OBJ+MTL, GLB, GLTF & ZIP...');
  const res = await apiJSON(`/api/projects/${currentProject.project_id}/export?version=${currentSnapshot.version}`, {
    method: 'POST',
  });
  const box = document.getElementById('export-links-box');
  box.innerHTML = '';
  const summaryPre = document.createElement('div');
  summaryPre.textContent = `All Exports Independently Reload-Verified: ${res.export_result.all_exports_independently_verified}\nPackage Size: ${(res.export_result.package_zip_bytes / 1024).toFixed(1)} KB\n\nDownload Verified Files:`;
  box.appendChild(summaryPre);
  res.download_files.forEach((f) => {
    const a = document.createElement('a');
    a.className = 'dl-link';
    a.href = f.url;
    a.download = f.filename;
    const sha = (res.export_result.sha256_hashes[f.filename] || '').slice(0, 12);
    a.textContent = `⬇ ${f.filename}  [sha256:${sha}...]`;
    box.appendChild(a);
  });
  setStatus(`Exports verified & ready (${res.download_files.length} deliverables).`);
});

// ============================================================================
// BOOTSTRAP APPLICATION
// ============================================================================
async function initApp() {
  try {
    const health = await apiJSON('/api/health');
    catalog = await apiJSON('/api/catalog');

    populateSelect('new-proj-cat', catalog.categories, (c) => c.replaceAll('_', ' ').toUpperCase());
    populateSelect('cad-category', catalog.categories, (c) => c.replaceAll('_', ' ').toUpperCase());
    populateSelect('cad-shank-profile', catalog.shank_profiles, (p) => p.replaceAll('_', ' '));
    populateSelect('cad-gem-cut', catalog.gem_cuts, (g) => g.replaceAll('_', ' '));

    const metalKeys = Object.keys(catalog.metals);
    populateSelect('mat-primary-metal', metalKeys, (k) => catalog.metals[k].name);
    populateSelect('mat-secondary-metal', metalKeys, (k) => catalog.metals[k].name);

    const finishKeys = Object.keys(catalog.finishes);
    populateSelect('mat-finish', finishKeys, (k) => catalog.finishes[k].name);

    const gemKeys = Object.keys(catalog.gemstones);
    populateSelect('mat-primary-gem', gemKeys, (k) => catalog.gemstones[k].name);
    populateSelect('mat-accent-gem', gemKeys, (k) => catalog.gemstones[k].name);

    const mfgKeys = Object.keys(catalog.manufacturing_profiles);
    populateSelect('mfg-profile-select', mfgKeys, (k) => catalog.manufacturing_profiles[k].name);

    await refreshProjectList();
    setStatus(`Online · ${health.cad_kernels} · ${health.fea_solver}`);
  } catch (err) {
    setStatus('Initialization error: ' + err.message);
    console.error(err);
  }
}

initApp();
