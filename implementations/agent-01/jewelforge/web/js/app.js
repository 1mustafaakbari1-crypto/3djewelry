import * as THREE from 'three';
import { OrbitControls } from 'three/addons/OrbitControls.js';
import { GLTFLoader } from 'three/addons/GLTFLoader.js';
import { RoomEnvironment } from 'three/addons/RoomEnvironment.js';

const $ = (id) => document.getElementById(id);
const state = {
  analysis: null, jobId: null, kind: 'filigree', files: {}, file: null,
  profiles: [], viewer: null,
};

/* ------------------------------------------------------------------ health */
(async () => {
  try {
    const r = await fetch('/api/health');
    const j = await r.json();
    const el = $('health');
    el.textContent = `kernel: ${j.cad_kernel}`;
    el.className = 'status ' + (j.ok ? 'on' : 'off');
  } catch (e) {
    $('health').textContent = 'API unreachable';
    $('health').className = 'status off';
  }
})();

/* --------------------------------------------------------------- profiles */
(async () => {
  const r = await fetch('/api/profiles');
  const j = await r.json();
  state.profiles = j.profiles;
  $('profile').innerHTML = j.profiles.map((p) =>
    `<option value="${p.id}">${p.name}</option>`).join('');
})();

/* ------------------------------------------------------------------- form */
const FILIGREE_FIELDS = [
  ['shell_height_mm', 'Shield height (mm)', 18, 0.5],
  ['wrap_deg', 'Wrap angle (deg)', 130, 2],
  ['shell_bulge_mm', 'Bulge (mm)', 0.5, 0.1],
  ['shell_wall_mm', 'Shell wall (mm)', 1.0, 0.05],
  ['opening_rows', 'Opening rows', 7, 1],
  ['opening_cols', 'Opening cols', 5, 1],
  ['opening_size_mm', 'Opening size (mm)', 1.15, 0.05],
  ['opening_density', 'Opening density 0–1', 0.35, 0.05],
  ['min_web_mm', 'Min metal web (mm)', 0.95, 0.05],
  ['bead_mm', 'Apex bead (mm, 0=none)', 1.4, 0.1],
  ['width_mm', 'Band width (mm)', 1.8, 0.1],
  ['thickness_mm', 'Band thickness (mm)', 1.3, 0.1],
];
const SOLITAIRE_FIELDS = [
  ['width_mm', 'Band width (mm)', 2.2, 0.1],
  ['thickness_mm', 'Band thickness (mm)', 1.7, 0.1],
  ['stone_diameter_mm', 'Stone diameter (mm)', 6.5, 0.1],
  ['prong_diameter_mm', 'Prong diameter (mm)', 0.85, 0.05],
  ['head_height_mm', 'Head height (mm)', 3.2, 0.1],
];
const SELECTS = {
  filigree: {
    apex_shape: ['point', 'round', 'flat'],
    base_shape: ['pointed', 'arch', 'straight'],
    opening_shape: ['quatrefoil', 'circle', 'petal', 'hexagon', 'teardrop'],
    metal_id: ['gold_22k_yellow', 'gold_18k_yellow', 'gold_18k_rose', 'gold_18k_white',
      'platinum_950', 'silver_sterling_925', 'palladium_950'],
  },
  solitaire: {
    profile: ['flat', 'rounded', 'comfort_fit', 'knife_edge', 'wide_band'],
    setting: ['four_prong', 'six_prong', 'bezel', 'none'],
    stone_cut: ['round_brilliant', 'oval', 'emerald', 'cushion', 'pear'],
    metal_id: ['gold_18k_yellow', 'gold_18k_rose', 'gold_18k_white', 'platinum_950'],
  },
};

function renderForm() {
  const fields = state.kind === 'filigree' ? FILIGREE_FIELDS : SOLITAIRE_FIELDS;
  const sels = SELECTS[state.kind] || {};
  let html = fields.map(([n, label, v, step]) => `
    <label>${label}
      <input name="${n}" type="number" step="${step}" value="${v}">
    </label>`).join('');
  html = '<div class="row2">' + html + '</div>';
  html += Object.entries(sels).map(([n, opts]) => `
    <label>${n.replace(/_/g, ' ')}
      <select name="${n}">${opts.map((o) => `<option>${o}</option>`).join('')}</select>
    </label>`).join('');
  $('form').innerHTML = html;
  $('form').style.display = 'grid';
  $('form').style.gridTemplateColumns = '1fr 1fr';
  $('form').style.gap = '8px';
}
renderForm();

document.querySelectorAll('.tab').forEach((t) => t.addEventListener('click', () => {
  document.querySelectorAll('.tab').forEach((x) => x.classList.remove('active'));
  t.classList.add('active');
  state.kind = t.dataset.kind;
  renderForm();
}));

function specFromForm() {
  const spec = {};
  $('form').querySelectorAll('input,select').forEach((el) => {
    if (!el.name) return;
    spec[el.name] = el.type === 'number' ? parseFloat(el.value) : el.value;
  });
  const sys = $('sizeSystem').value;
  const val = $('sizeValue').value;
  spec.size_system = sys;
  spec.size_value = sys === 'uk' ? val.toUpperCase() : parseFloat(val);
  const dia = $('innerDia').value;
  if (dia) spec.inner_diameter_mm = parseFloat(dia);
  return spec;
}

/* ----------------------------------------------------------------- upload */
const drop = $('drop');
drop.addEventListener('click', () => $('file').click());
drop.addEventListener('dragover', (e) => { e.preventDefault(); drop.classList.add('hover'); });
drop.addEventListener('dragleave', () => drop.classList.remove('hover'));
drop.addEventListener('drop', (e) => {
  e.preventDefault(); drop.classList.remove('hover');
  if (e.dataTransfer.files[0]) setFile(e.dataTransfer.files[0]);
});
$('file').addEventListener('change', (e) => { if (e.target.files[0]) setFile(e.target.files[0]); });

function setFile(f) {
  state.file = f;
  const url = URL.createObjectURL(f);
  $('preview').src = url;
  drop.classList.add('has-image');
  $('analyseBtn').disabled = false;
  $('analysisOut').textContent = '';
}

$('analyseBtn').addEventListener('click', async () => {
  if (!state.file) return;
  const fd = new FormData();
  fd.append('file', state.file);
  const dia = $('innerDia').value;
  const sys = $('sizeSystem').value, val = $('sizeValue').value;
  $('analysisOut').textContent = 'analysing…';
  try {
    const r = await fetch('/api/analyse', { method: 'POST', body: fd });
    if (!r.ok) throw new Error(await r.text());
    const j = await r.json();
    state.analysis = j;
    $('overlay').src = `/api/analysis/${j.analysis_id}/overlay.png`;
    drop.classList.add('overlay-on');
    const s = j.silhouette || {};
    $('analysisOut').innerHTML =
      `object: ${j.classification.resolved_category} (${Math.round(j.classification.confidence * 100)}% confident)\n` +
      `silhouette: ${s.bbox_px ? s.bbox_px.w + '×' + s.bbox_px.h + ' px' : '—'}  fill ${s.fill_ratio ?? '—'}  ` +
      `hole ${s.hole_fraction ?? '—'}  symmetry ${s.symmetry_score ?? '—'}\n` +
      `bright stone candidates: ${(j.stone_candidates || []).length}\n` +
      `segmentation: ${j.segmentation.method}\n` +
      (j.scale ? `scale: ${j.scale.mm_per_px.toFixed(4)} mm/px` : 'scale: NONE (no reference given)') +
      `\n\n` + j.limitations.map((l) => '· ' + l).join('\n');
  } catch (e) {
    $('analysisOut').textContent = 'analysis failed: ' + e.message;
  }
});

/* ------------------------------------------------------------- build/job */
let pollTimer = null;
$('buildBtn').addEventListener('click', async () => {
  const spec = specFromForm();
  const body = {
    kind: state.kind, spec, profile_id: $('profile').value,
    quality: $('quality').value,
    analysis_id: state.analysis ? state.analysis.analysis_id : null,
  };
  $('buildBtn').disabled = true;
  $('gates').innerHTML = '';
  $('downloads').innerHTML = '';
  $('reportBody').textContent = '';
  $('renders').innerHTML = '';
  showProgress('starting job', 4);
  try {
    const r = await fetch('/api/build', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    const j = await r.json();
    if (!r.ok) throw new Error(JSON.stringify(j));
    state.jobId = j.job_id;
    poll(j.job_id);
  } catch (e) {
    showProgress('build failed to start: ' + e.message, 100);
    $('buildBtn').disabled = false;
  }
});

function showProgress(text, pct) {
  const p = $('progress');
  p.classList.remove('hidden');
  p.querySelector('.bar').style.width = Math.max(2, pct) + '%';
  p.querySelector('span').textContent = text;
}

const STAGE_PCT = {
  'queued': 6, 'building geometry': 30, 'fusing manufacturing solid': 55,
  'validating': 65, 'checking interference and mass properties': 72,
  'assessing manufacturing profile': 80, 'exporting': 88, 'rendering': 94, 'done': 100,
};

async function poll(id) {
  clearInterval(pollTimer);
  pollTimer = setInterval(async () => {
    let j;
    try { j = await (await fetch(`/api/job/${id}`)).json(); } catch (e) { return; }
    showProgress(j.progress || j.status, STAGE_PCT[j.progress] || 50);
    if (j.status === 'done') {
      clearInterval(pollTimer);
      $('buildBtn').disabled = false;
      renderReport(j.report);
    } else if (j.status === 'error') {
      clearInterval(pollTimer);
      $('buildBtn').disabled = false;
      showProgress('failed: ' + j.error, 100);
      $('reportBody').textContent = j.error + '\n\n' + (j.traceback || '');
    }
  }, 900);
}

/* ----------------------------------------------------------------- viewer */
function initViewer() {
  const host = $('viewport');
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x0a0d12);
  const camera = new THREE.PerspectiveCamera(35, host.clientWidth / host.clientHeight, 0.5, 4000);
  camera.position.set(38, 55, 34);
  const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
  renderer.setSize(host.clientWidth, host.clientHeight, false);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.15;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  host.appendChild(renderer.domElement);
  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.add(new THREE.AmbientLight(0xffffff, 0.25));
  const key = new THREE.DirectionalLight(0xfff0d0, 2.4); key.position.set(40, 70, 50);
  const fill = new THREE.DirectionalLight(0xbcd6ff, 0.9); fill.position.set(-60, 10, -30);
  scene.add(key, fill);
  const grid = new THREE.GridHelper(120, 24, 0x1e2632, 0x141a22);
  grid.position.y = -14;
  scene.add(grid);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true; controls.dampingFactor = 0.07;
  controls.minDistance = 15; controls.maxDistance = 320;
  const root = new THREE.Group();
  scene.add(root);
  const state3 = { renderer, scene, camera, controls, root, host, wire: false };

  new ResizeObserver(() => {
    const w = host.clientWidth, h = host.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h; camera.updateProjectionMatrix();
  }).observe(host);

  (function loop() {
    requestAnimationFrame(loop);
    controls.update();
    renderer.render(scene, camera);
  })();
  return state3;
}

function frameObject(obj) {
  const v = state.viewer;
  const box = new THREE.Box3().setFromObject(obj);
  const size = box.getSize(new THREE.Vector3()).length() || 20;
  const centre = box.getCenter(new THREE.Vector3());
  v.root.position.set(-centre.x, -centre.y, -centre.z);
  v.controls.target.set(0, 0, 0);
  v.camera.position.set(size * 0.95, size * 0.75, size * 1.05);
  v.camera.near = size / 200; v.camera.far = size * 40;
  v.camera.updateProjectionMatrix();
  v.controls.minDistance = size * 0.35; v.controls.maxDistance = size * 5;

}

async function loadGLB(url) {
  if (!state.viewer) state.viewer = initViewer();
  const v = state.viewer;
  v.root.clear();
  $('viewportMsg').style.display = 'none';
  const gltf = await new GLTFLoader().loadAsync(url);
  let tris = 0;
  gltf.scene.traverse((o) => {
    if (o.isMesh) {
      const g = o.geometry;
      if (g && g.index) tris += g.index.count / 3;
      else if (g) tris += g.attributes.position.count / 3;
      o.material = new THREE.MeshPhysicalMaterial({
        color: new THREE.Color(0xdcae48), metalness: 1.0, roughness: 0.22,
        clearcoat: 0.35, clearcoatRoughness: 0.3, envMapIntensity: 1.35,
      });
      if (v.wire) o.material.wireframe = true;
      o.material.side = THREE.DoubleSide;
    }
  });
  v.root.add(gltf.scene);
  frameObject(gltf.scene);
  $('triBadge').textContent = `${Math.round(tris).toLocaleString()} triangles`;
  return gltf;
}

$('wireBtn').addEventListener('click', () => {
  if (!state.viewer) return;
  state.viewer.wire = !state.viewer.wire;
  $('wireBtn').classList.toggle('on', state.viewer.wire);
  state.viewer.root.traverse((o) => {
    if (o.isMesh) { o.material.wireframe = state.viewer.wire; o.material.needsUpdate = true; }
  });
});

$('shotBtn').addEventListener('click', () => {
  if (!state.viewer) return;
  const a = document.createElement('a');
  a.href = state.viewer.renderer.domElement.toDataURL('image/png');
  a.download = `jewelforge_${Date.now()}.png`;
  a.click();
});

/* ---------------------------------------------------------------- report */
function gateRow(name, g) {
  const cls = g.passed ? 'pass' : 'fail';
  const ev = Object.entries(g.evidence || {}).map(([k, v]) => {
    if (v && typeof v === 'object') return `${k}: ${JSON.stringify(v)}`;
    return `${k}: ${v}`;
  }).join(' · ');
  return `<div class="gate ${cls}">
    <span class="dot"></span>
    <span class="t"><strong>${name.replace(/_/g, ' ')}</strong><small>${ev}</small>
    ${(g.blocking || []).map((b) => `<small style="color:#ef6b6b">✕ ${b}</small>`).join('')}
    </span><span class="lvl">${g.passed ? 'PASS' : 'BLOCKED'}</span></div>`;
}

function fmt(n, d = 3) {
  return (n === null || n === undefined) ? '—' : Number(n).toFixed(d);
}

function renderReport(rep) {
  state.report = rep;
  const L = rep.release_levels;
  $('gates').innerHTML = Object.entries(L).filter(([k]) => k.startsWith('LEVEL'))
    .map(([k, v]) => gateRow(k, v)).join('');

  const mfg = rep.manufacturing || {};
  const rows = [];
  const kv = (k, v) => rows.push(`<div class="kv"><span>${k}</span><b>${v}</b></div>`);
  kv('build time', rep.elapsed_s + ' s');
  kv('quality', `${rep.quality} · sections ${rep.sections} · tess ${rep.tess_tol} mm`);
  kv('profile', mfg.profile_name || rep.profile_id);
  kv('process verification', mfg.verification || '—');
  kv('manufacturing verdict', mfg.release_status || '—');
  kv('fused body', (rep.preparation.solid_count) + ' solid(s), valid=' + rep.preparation.brep_valid);
  kv('B-rep volume', fmt(rep.preparation.volume_mm3, 2) + ' mm³');
  const phys = rep.physics || {};
  if (phys.totals) {
    kv('mass (metal + stone)', fmt(phys.totals.mass_g, 3) + ' g');
    kv('gemstone mass', fmt(phys.totals.mass_ct_all_gemstones, 4) + ' ct');
    kv('solid volume', fmt(phys.totals.solid_volume_mm3, 2) + ' mm³');
  } else if (phys.error) { kv('mass properties', 'ERROR: ' + phys.error); }
  if (rep.openings && rep.openings.openings_planned !== undefined) {
    kv('pierced openings', `${rep.openings.openings_open}/${rep.openings.openings_planned} open` +
      (rep.openings.openings_blocked ? ` · ${rep.openings.openings_blocked} BLOCKED` : ''));
  }
  kv('interference worst', fmt(rep.interference && rep.interference.worst_mm3, 5) + ' mm³ (limit ' + (rep.interference ? rep.interference.tolerance_mm3 : '—') + ')');
  (mfg.rules || []).forEach((r) => {
    if (r.status === 'not_applicable') return;
    const val = typeof r.measured === 'object' && r.measured
      ? (r.measured.p01_mm !== undefined ? `p01 ${r.measured.p01_mm} mm / median ${r.measured.median_mm} mm`
        : (r.measured.worst_mm !== undefined ? `worst ${r.measured.worst_mm} mm` : JSON.stringify(r.measured).slice(0, 90)))
      : (r.measured ?? '—');
    kv(`${r.id} · ${r.status}`, `${val}${r.limit !== null && r.limit !== undefined ? ' / limit ' + r.limit + ' ' + (r.units || '') : ''}`);
  });
  $('reportBody').innerHTML = rows.join('') +
    (rep.honest_gaps && rep.honest_gaps.length
      ? `<div style="margin-top:10px;color:#e6b84c">known gaps\n` +
        rep.honest_gaps.map((g) => '· ' + g).join('\n') + '</div>' : '');

  const dl = $('downloads');
  dl.innerHTML = Object.entries(rep.exports || {}).map(([fmt, e]) => {
    const ok = e.verified;
    const href = `/api/job/${rep.job_id}/model.${fmt}`;
    return `<a class="${ok ? '' : 'dis'}" href="${ok ? href : '#'}" ${ok ? 'download' : ''}>
      ${fmt.toUpperCase()} ${ok ? '✓ ' + Math.round((e.bytes || 0) / 1024) + ' kB' : '✕ failed'}</a>`;
  }).join('') + `<a href="/api/job/${rep.job_id}/report.json" download>report.json</a>`;

  const renders = $('renders');
  renders.innerHTML = (rep.renders || []).map((n, i) => `
    <figure style="margin:0"><img src="/api/job/${rep.job_id}/${n}" alt="render ${i}">
    <figcaption>raster render ${i + 1}</figcaption></figure>`).join('');

  loadGLB(`/api/job/${rep.job_id}/model.glb`).catch((e) => {
    $('viewportMsg').style.display = 'grid';
    $('viewportMsg').textContent = 'glTF could not be loaded: ' + e.message;
  });
}
