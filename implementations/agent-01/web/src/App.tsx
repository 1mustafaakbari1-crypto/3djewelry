import React, { useEffect, useState } from 'react';
import {
  Activity,
  Camera,
  CheckCircle2,
  Download,
  Gem,
  Layers,
  Plus,
  Ruler,
  ShieldAlert,
  Sliders,
  Wrench,
} from 'lucide-react';
import { ThreeViewer } from './components/ThreeViewer';

type TabId = 'intake' | 'cad' | 'sizing' | 'physics' | 'mfg' | 'export';

async function apiJson<T = any>(url: string, opts?: RequestInit): Promise<T> {
  const res = await fetch(url, opts);
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(txt || `HTTP ${res.status}`);
  }
  return res.json();
}

export const App: React.FC = () => {
  const [catalog, setCatalog] = useState<any>(null);
  const [projects, setProjects] = useState<any[]>([]);
  const [project, setProject] = useState<any>(null);
  const [activeVersionId, setActiveVersionId] = useState<string>('');
  const [activeTab, setActiveTab] = useState<TabId>('cad');
  const [busy, setBusy] = useState<string>('');
  const [error, setError] = useState<string>('');
  const [selectedComp, setSelectedComp] = useState<string | null>(null);

  // Editable parametric draft spec synchronized with active version
  const [draftSpec, setDraftSpec] = useState<any>(null);
  const [mfgProfileId, setMfgProfileId] = useState<string>('formlabs_castable_wax_40');

  // Ring resizing controls
  const [resizeStd, setResizeStd] = useState<string>('US');
  const [resizeVal, setResizeVal] = useState<string>('8');
  const [familySizesText, setFamilySizesText] = useState<string>('5, 6, 7, 8, 9');
  const [familyResult, setFamilyResult] = useState<any>(null);
  const [lastResizeReport, setLastResizeReport] = useState<any>(null);

  // Photo upload & reconstruction controls
  const [uploadViewHint, setUploadViewHint] = useState<string>('front');
  const [reconRingStd, setReconRingStd] = useState<string>('US');
  const [reconRingVal, setReconRingVal] = useState<string>('7');
  const [reconOuterW, setReconOuterW] = useState<string>('');
  const [lastImageAnalysis, setLastImageAnalysis] = useState<any>(null);

  // Export package verification state
  const [exportAudit, setExportAudit] = useState<any>(null);

  // New project form
  const [newProjName, setNewProjName] = useState<string>('');

  const loadAll = async (selectPid?: string) => {
    try {
      const [cat, projList] = await Promise.all([
        catalog ? Promise.resolve(catalog) : apiJson('/api/catalog'),
        apiJson('/api/projects'),
      ]);
      setCatalog(cat);
      setProjects(projList.projects || []);
      const pid = selectPid || project?.project_id || projList.projects?.[0]?.project_id;
      if (pid) {
        const full = await apiJson(`/api/projects/${pid}`);
        setProject(full);
        const latest = full.versions?.[full.versions.length - 1];
        if (latest) {
          setActiveVersionId(latest.version_id);
          setDraftSpec(structuredClone(latest.spec));
          if (latest.manufacturing?.profile_id) setMfgProfileId(latest.manufacturing.profile_id);
        }
      }
    } catch (e: any) {
      setError(e.message);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const activeVersion =
    project?.versions?.find((v: any) => v.version_id === activeVersionId) ||
    project?.versions?.[project.versions.length - 1] ||
    null;

  const glbUrl =
    project && activeVersion
      ? `/api/projects/${project.project_id}/versions/${activeVersion.version_id}/model.glb`
      : null;

  const handleSelectProject = async (pid: string) => {
    setError('');
    setExportAudit(null);
    setFamilyResult(null);
    await loadAll(pid);
  };

  const handleCreateProject = async () => {
    const name = newProjName.trim() || `Jewelry Project ${projects.length + 1}`;
    setBusy('Creating project...');
    setError('');
    try {
      const res = await apiJson('/api/projects', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, initial_archetype: 'solitaire_ring' }),
      });
      setNewProjName('');
      await loadAll(res.project.project_id);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy('');
    }
  };

  const handleSelectArchetype = (archId: string) => {
    const found = catalog?.archetypes?.find((a: any) => a.id === archId);
    if (found) {
      setDraftSpec(structuredClone(found.default_spec));
    }
  };

  const handleGenerate = async (specOverride?: any, label = 'Parametric CAD Regeneration') => {
    if (!project) return;
    const specToUse = specOverride || draftSpec;
    if (!specToUse) return;
    setBusy('Generating watertight manifold CAD, running QC & FEA...');
    setError('');
    try {
      const res = await apiJson(`/api/projects/${project.project_id}/generate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          spec: specToUse,
          label,
          manufacturing_profile_id: mfgProfileId,
          render_inspection: true,
        }),
      });
      const full = await apiJson(`/api/projects/${project.project_id}`);
      setProject(full);
      setActiveVersionId(res.version.version_id);
      setDraftSpec(structuredClone(res.version.spec));
      setExportAudit(null);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy('');
    }
  };

  const handleResize = async () => {
    if (!project || !activeVersion) return;
    setBusy(`Resizing ring non-uniformly to ${resizeStd} ${resizeVal}...`);
    setError('');
    try {
      const res = await apiJson(`/api/projects/${project.project_id}/resize`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          version_id: activeVersion.version_id,
          target_standard: resizeStd,
          target_value: resizeVal,
          manufacturing_profile_id: mfgProfileId,
        }),
      });
      setLastResizeReport(res.resize_report);
      const full = await apiJson(`/api/projects/${project.project_id}`);
      setProject(full);
      setActiveVersionId(res.version.version_id);
      setDraftSpec(structuredClone(res.version.spec));
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy('');
    }
  };

  const handleSizeFamily = async () => {
    if (!project || !activeVersion) return;
    const sizes = familySizesText
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);
    setBusy(`Generating parametric family (${sizes.length} ring sizes)...`);
    setError('');
    try {
      const res = await apiJson(`/api/projects/${project.project_id}/size-family`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          version_id: activeVersion.version_id,
          standard: resizeStd,
          sizes,
          manufacturing_profile_id: mfgProfileId,
        }),
      });
      setFamilyResult(res);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy('');
    }
  };

  const handleUploadPhoto = async (ev: React.ChangeEvent<HTMLInputElement>) => {
    const file = ev.target.files?.[0];
    if (!file || !project) return;
    setBusy(`Analyzing photograph (${uploadViewHint} view)...`);
    setError('');
    try {
      const fd = new FormData();
      fd.append('file', file);
      fd.append('view_hint', uploadViewHint);
      const res = await apiJson(`/api/projects/${project.project_id}/images`, {
        method: 'POST',
        body: fd,
      });
      setLastImageAnalysis(res.analysis);
      const full = await apiJson(`/api/projects/${project.project_id}`);
      setProject(full);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy('');
      ev.target.value = '';
    }
  };

  const handleReconstruct = async () => {
    if (!project) return;
    setBusy('Reconstructing parametric 3D jewelry from photographs...');
    setError('');
    try {
      const res = await apiJson(`/api/projects/${project.project_id}/reconstruct`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          known_ring_size_standard: reconRingStd || null,
          known_ring_size_value: reconRingVal || null,
          known_outer_width_mm: reconOuterW ? parseFloat(reconOuterW) : null,
          manufacturing_profile_id: mfgProfileId,
        }),
      });
      const full = await apiJson(`/api/projects/${project.project_id}`);
      setProject(full);
      setActiveVersionId(res.version.version_id);
      setDraftSpec(structuredClone(res.version.spec));
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy('');
    }
  };

  const handleRunRepair = async () => {
    if (!project || !activeVersion) return;
    setBusy('Running Independent Critic & Safe Geometry Repair loop...');
    setError('');
    try {
      const res = await apiJson(`/api/projects/${project.project_id}/repair`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          version_id: activeVersion.version_id,
          manufacturing_profile_id: mfgProfileId,
        }),
      });
      const full = await apiJson(`/api/projects/${project.project_id}`);
      setProject(full);
      setActiveVersionId(res.version.version_id);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy('');
    }
  };

  const handleRunVerifiedExport = async () => {
    if (!project || !activeVersion) return;
    setBusy('Exporting GLB, GLTF, STL, 3MF, OBJ+MTL, STEP AP214 & running independent reload checks...');
    setError('');
    try {
      const res = await apiJson(
        `/api/projects/${project.project_id}/versions/${activeVersion.version_id}/export`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ include_step: true, manufacturing_profile_id: mfgProfileId }),
        }
      );
      setExportAudit(res);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy('');
    }
  };

  const gate = activeVersion?.manufacturing?.release_gate || 'LEVEL_0_UNVALIDATED';
  const gateBadgeClass =
    gate === 'LEVEL_4_PROCESS_ASSESSED'
      ? 'badge-info'
      : gate === 'LEVEL_3_GEOMETRICALLY_VALID'
      ? 'badge-warn'
      : 'badge-err';

  const val = activeVersion?.validation;
  const phys = activeVersion?.physics;
  const mfg = activeVersion?.manufacturing;

  return (
    <div className="app-shell">
      {/* Top Industrial Header */}
      <header className="topbar">
        <div className="brand">
          <Gem size={19} />
          <span>JEWELFORGE INDUSTRIAL</span>
          <span className="badge badge-muted">agent-01 · Manifold3D + PBR Studio</span>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <select
            style={{ width: 230 }}
            value={project?.project_id || ''}
            onChange={(e) => handleSelectProject(e.target.value)}
          >
            {projects.map((p) => (
              <option key={p.project_id} value={p.project_id}>
                {p.name} ({p.version_count}v)
              </option>
            ))}
          </select>

          {project?.versions?.length > 0 && (
            <select
              style={{ width: 175 }}
              value={activeVersion?.version_id || ''}
              onChange={(e) => {
                const vid = e.target.value;
                setActiveVersionId(vid);
                const found = project.versions.find((v: any) => v.version_id === vid);
                if (found) setDraftSpec(structuredClone(found.spec));
              }}
            >
              {project.versions.map((v: any) => (
                <option key={v.version_id} value={v.version_id}>
                  {v.version_id}: {v.label.slice(0, 26)}
                </option>
              ))}
            </select>
          )}

          <input
            style={{ width: 150 }}
            placeholder="New project name..."
            value={newProjName}
            onChange={(e) => setNewProjName(e.target.value)}
          />
          <button className="btn btn-sm" onClick={handleCreateProject} disabled={!!busy}>
            <Plus size={13} /> New
          </button>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <span className={`badge ${gateBadgeClass}`}>{gate}</span>
          <span className="badge badge-warn" title="Software never auto-certifies Level 5">
            HUMAN REVIEW REQUIRED FOR L5
          </span>
        </div>
      </header>

      {/* Main 3-Column Engineering Workspace */}
      <div className="workspace">
        {/* LEFT WORKBENCH */}
        <aside className="panel">
          <nav className="tabbar">
            {[
              { id: 'intake', label: 'Photo CV', icon: Camera },
              { id: 'cad', label: 'CAD/Mat', icon: Sliders },
              { id: 'sizing', label: 'Sizing', icon: Ruler },
              { id: 'physics', label: 'Physics', icon: Activity },
              { id: 'mfg', label: 'QA/Mfg', icon: ShieldAlert },
              { id: 'export', label: 'Export', icon: Download },
            ].map((t) => {
              const Icon = t.icon;
              return (
                <button
                  key={t.id}
                  className={`tab-btn ${activeTab === t.id ? 'active' : ''}`}
                  onClick={() => setActiveTab(t.id as TabId)}
                >
                  <Icon size={14} />
                  {t.label}
                </button>
              );
            })}
          </nav>

          {busy && (
            <div style={{ padding: '7px 12px', background: 'rgba(229,190,92,0.14)', color: '#e5be5c', fontSize: 11, fontWeight: 600 }}>
              ⏳ {busy}
            </div>
          )}
          {error && (
            <div style={{ padding: '7px 12px', background: 'rgba(239,68,68,0.16)', color: '#fca5a5', fontSize: 11 }}>
              ⚠ {error}
            </div>
          )}

          <div className="panel-scroll">
            {/* TAB 1: PHOTO INTAKE & CV RECONSTRUCTION */}
            {activeTab === 'intake' && (
              <>
                <div className="card">
                  <div className="card-title">1. Photographic Reference Upload</div>
                  <div className="field-grid">
                    <div className="field">
                      <label>Camera View Hint</label>
                      <select value={uploadViewHint} onChange={(e) => setUploadViewHint(e.target.value)}>
                        <option value="front">Front (Face-up)</option>
                        <option value="side">Side Profile</option>
                        <option value="top">Top / Crown</option>
                        <option value="detail">Close-Up Detail</option>
                      </select>
                    </div>
                    <div className="field">
                      <label>Upload JPEG / PNG / WebP</label>
                      <input type="file" accept=".jpg,.jpeg,.png,.webp" onChange={handleUploadPhoto} />
                    </div>
                  </div>
                  <div style={{ fontSize: 11, color: '#94a3b8' }}>
                    Stored reference photos in project: <b>{project?.reference_images?.length || 0}</b>
                    {project?.reference_images?.map((img: any) => (
                      <div key={img.image_id} style={{ marginTop: 3 }}>
                        • {img.original_filename} [{img.view_hint}] · SHA-256: {img.sha256.slice(0, 10)}…
                      </div>
                    ))}
                  </div>
                </div>

                {lastImageAnalysis && (
                  <div className="card">
                    <div className="card-title">CV Segmentation & Optical Analysis</div>
                    <div className="kv-row"><span>Inferred Archetype</span><span>{lastImageAnalysis.inferred_archetype}</span></div>
                    <div className="kv-row"><span>Apparent Metal (INFERRED)</span><span>{lastImageAnalysis.apparent_metal_id} ({Math.round((lastImageAnalysis.apparent_metal_confidence || 0) * 100)}%)</span></div>
                    <div className="kv-row"><span>Detected Gemstone</span><span>{lastImageAnalysis.detected_gemstone_id || 'None detected'}</span></div>
                    <div className="kv-row"><span>Aspect W/H</span><span>{lastImageAnalysis.aspect_width_over_height}</span></div>
                    <div className="kv-row"><span>Specular Glint Fraction</span><span>{lastImageAnalysis.specular_glint_fraction}</span></div>
                  </div>
                )}

                <div className="card">
                  <div className="card-title">2. Scale Calibration & Reconstruction</div>
                  <div className="field-grid">
                    <div className="field">
                      <label>Confirmed Size Std</label>
                      <select value={reconRingStd} onChange={(e) => setReconRingStd(e.target.value)}>
                        <option value="US">US</option>
                        <option value="UK">UK</option>
                        <option value="EU">EU (ISO 8653)</option>
                        <option value="DIAMETER_MM">Inner Dia (mm)</option>
                      </select>
                    </div>
                    <div className="field">
                      <label>Confirmed Size Value</label>
                      <input value={reconRingVal} onChange={(e) => setReconRingVal(e.target.value)} />
                    </div>
                  </div>
                  <div className="field">
                    <label>Optional Known Outer Width (mm)</label>
                    <input
                      type="number"
                      step="0.1"
                      placeholder="e.g. 21.0"
                      value={reconOuterW}
                      onChange={(e) => setReconOuterW(e.target.value)}
                    />
                  </div>
                  <button
                    className="btn btn-gold"
                    disabled={!!busy || !(project?.reference_images?.length > 0)}
                    onClick={handleReconstruct}
                  >
                    Reconstruct Parametric 3D Model
                  </button>
                  <div style={{ fontSize: 11, color: '#94a3b8' }}>
                    Hidden geometry from single photos is explicitly tagged <b>INFERRED</b> or <b>UNKNOWN</b>. Upload Front + Side + Top views for multi-view fusion.
                  </div>
                </div>

                {activeVersion?.reconstruction_report && (
                  <div className="card">
                    <div className="card-title">Epistemic Provenance Ledger</div>
                    {Object.entries(activeVersion.reconstruction_report.epistemic_summary || {}).map(([k, v]: any) => (
                      <div key={k} className="kv-row">
                        <span>{k}</span>
                        <span className={`badge ${v === 'MEASURED' || v === 'USER-SUPPLIED' ? 'badge-ok' : v === 'OBSERVED' ? 'badge-info' : 'badge-warn'}`}>
                          {v}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </>
            )}

            {/* TAB 2: PARAMETRIC CAD & MATERIAL EDITOR */}
            {activeTab === 'cad' && draftSpec && catalog && (
              <>
                <div className="card">
                  <div className="card-title">Jewelry Archetype (All 5 Categories)</div>
                  <select
                    value={draftSpec.archetype}
                    onChange={(e) => handleSelectArchetype(e.target.value)}
                  >
                    {catalog.archetypes.map((a: any) => (
                      <option key={a.id} value={a.id}>
                        [{a.category.toUpperCase()}] {a.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="card">
                  <div className="card-title">Alloy Chemistry & Surface Finish</div>
                  <div className="field-grid">
                    <div className="field">
                      <label>Primary Metal Alloy</label>
                      <select
                        value={draftSpec.primary_metal_id}
                        onChange={(e) => setDraftSpec({ ...draftSpec, primary_metal_id: e.target.value })}
                      >
                        {catalog.materials.metals.map((m: any) => (
                          <option key={m.id} value={m.id}>
                            {m.name} ({m.density_g_cm3} g/cm³)
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label>Surface Finish (Visual Only)</label>
                      <select
                        value={draftSpec.primary_finish}
                        onChange={(e) => setDraftSpec({ ...draftSpec, primary_finish: e.target.value })}
                      >
                        {catalog.surface_finishes.map((f: string) => (
                          <option key={f} value={f}>{f.replace('_', ' ')}</option>
                        ))}
                      </select>
                    </div>
                  </div>
                </div>

                {draftSpec.ring && (
                  <div className="card">
                    <div className="card-title">Parametric Ring Engineering</div>
                    <div className="field-grid">
                      <div className="field">
                        <label>Shank Profile</label>
                        <select
                          value={draftSpec.ring.profile}
                          onChange={(e) =>
                            setDraftSpec({ ...draftSpec, ring: { ...draftSpec.ring, profile: e.target.value } })
                          }
                        >
                          {catalog.ring_profiles.map((p: string) => (
                            <option key={p} value={p}>{p.replace('_', ' ')}</option>
                          ))}
                        </select>
                      </div>
                      <div className="field">
                        <label>Setting Style</label>
                        <select
                          value={draftSpec.ring.setting_type}
                          onChange={(e) =>
                            setDraftSpec({
                              ...draftSpec,
                              ring: {
                                ...draftSpec.ring,
                                setting_type: e.target.value,
                                has_center_stone: e.target.value !== 'none',
                              },
                            })
                          }
                        >
                          <option value="prong">Prong Basket</option>
                          <option value="bezel">Bezel Cup</option>
                          <option value="halo">Halo + Prongs</option>
                          <option value="none">No Center Setting</option>
                        </select>
                      </div>

                      <div className="field">
                        <label>Band Width: {draftSpec.ring.band_width_mm} mm</label>
                        <input
                          type="range"
                          min={1.6}
                          max={9.0}
                          step={0.1}
                          value={draftSpec.ring.band_width_mm}
                          onChange={(e) =>
                            setDraftSpec({ ...draftSpec, ring: { ...draftSpec.ring, band_width_mm: parseFloat(e.target.value) } })
                          }
                        />
                      </div>
                      <div className="field">
                        <label>Band Thickness: {draftSpec.ring.band_thickness_mm} mm</label>
                        <input
                          type="range"
                          min={1.2}
                          max={3.5}
                          step={0.05}
                          value={draftSpec.ring.band_thickness_mm}
                          onChange={(e) =>
                            setDraftSpec({ ...draftSpec, ring: { ...draftSpec.ring, band_thickness_mm: parseFloat(e.target.value) } })
                          }
                        />
                      </div>
                    </div>

                    {draftSpec.ring.has_center_stone && (
                      <div className="field-grid" style={{ marginTop: 4 }}>
                        <div className="field">
                          <label>Center Gemstone</label>
                          <select
                            value={draftSpec.ring.stone_material_id}
                            onChange={(e) =>
                              setDraftSpec({ ...draftSpec, ring: { ...draftSpec.ring, stone_material_id: e.target.value } })
                            }
                          >
                            {catalog.materials.gemstones.map((g: any) => (
                              <option key={g.id} value={g.id}>
                                {g.name} (RI {g.refractive_index})
                              </option>
                            ))}
                          </select>
                        </div>
                        <div className="field">
                          <label>Gemstone Cut</label>
                          <select
                            value={draftSpec.ring.stone_cut}
                            onChange={(e) =>
                              setDraftSpec({ ...draftSpec, ring: { ...draftSpec.ring, stone_cut: e.target.value } })
                            }
                          >
                            {catalog.gemstone_cuts.map((c: string) => (
                              <option key={c} value={c}>{c.replace('_', ' ')}</option>
                            ))}
                          </select>
                        </div>
                        <div className="field">
                          <label>Stone Dia: {draftSpec.ring.stone_diameter_mm} mm</label>
                          <input
                            type="range"
                            min={3.0}
                            max={11.0}
                            step={0.1}
                            value={draftSpec.ring.stone_diameter_mm}
                            onChange={(e) =>
                              setDraftSpec({ ...draftSpec, ring: { ...draftSpec.ring, stone_diameter_mm: parseFloat(e.target.value) } })
                            }
                          />
                        </div>
                        <div className="field">
                          <label>Prongs: {draftSpec.ring.prong_count} × {draftSpec.ring.prong_diameter_mm}mm</label>
                          <div style={{ display: 'flex', gap: 4 }}>
                            <select
                              value={draftSpec.ring.prong_count}
                              onChange={(e) =>
                                setDraftSpec({ ...draftSpec, ring: { ...draftSpec.ring, prong_count: parseInt(e.target.value, 10) } })
                              }
                            >
                              <option value={4}>4 Prongs</option>
                              <option value={6}>6 Prongs</option>
                              <option value={8}>8 Prongs</option>
                            </select>
                            <input
                              type="number"
                              step={0.05}
                              min={0.5}
                              max={1.8}
                              value={draftSpec.ring.prong_diameter_mm}
                              onChange={(e) =>
                                setDraftSpec({ ...draftSpec, ring: { ...draftSpec.ring, prong_diameter_mm: parseFloat(e.target.value) } })
                              }
                            />
                          </div>
                        </div>
                      </div>
                    )}

                    <div className="field-grid" style={{ marginTop: 4 }}>
                      <div className="field">
                        <label>Real 3D Engraving Text</label>
                        <input
                          placeholder="e.g. JEWELFORGE"
                          value={draftSpec.ring.engraving_text || ''}
                          onChange={(e) =>
                            setDraftSpec({
                              ...draftSpec,
                              ring: { ...draftSpec.ring, engraving_text: e.target.value || null },
                            })
                          }
                        />
                      </div>
                      <div className="field">
                        <label>Two-Tone Head Metal</label>
                        <select
                          value={draftSpec.ring.secondary_metal_id || ''}
                          onChange={(e) =>
                            setDraftSpec({
                              ...draftSpec,
                              ring: { ...draftSpec.ring, secondary_metal_id: e.target.value || null },
                            })
                          }
                        >
                          <option value="">Same as Primary</option>
                          {catalog.materials.metals.map((m: any) => (
                            <option key={m.id} value={m.id}>{m.name}</option>
                          ))}
                        </select>
                      </div>
                    </div>

                    <div style={{ display: 'flex', gap: 14, marginTop: 4, fontSize: 12 }}>
                      <label style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
                        <input
                          type="checkbox"
                          style={{ width: 'auto' }}
                          checked={Boolean(draftSpec.ring.has_milgrain)}
                          onChange={(e) =>
                            setDraftSpec({ ...draftSpec, ring: { ...draftSpec.ring, has_milgrain: e.target.checked } })
                          }
                        />
                        3D Milgrain Beading
                      </label>
                      <label style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
                        <input
                          type="checkbox"
                          style={{ width: 'auto' }}
                          checked={Boolean(draftSpec.ring.has_filigree)}
                          onChange={(e) =>
                            setDraftSpec({ ...draftSpec, ring: { ...draftSpec.ring, has_filigree: e.target.checked } })
                          }
                        />
                        3D Openwork Filigree
                      </label>
                    </div>
                  </div>
                )}

                <button
                  className="btn btn-gold"
                  disabled={!!busy}
                  onClick={() => handleGenerate(draftSpec, `CAD Edit: ${draftSpec.archetype}`)}
                >
                  <Layers size={14} /> Regenerate 3D Geometry & Validate
                </button>
              </>
            )}

            {/* TAB 3: PARAMETRIC NON-UNIFORM RING RESIZING ENGINE */}
            {activeTab === 'sizing' && (
              <>
                <div className="card">
                  <div className="card-title">Non-Uniform Parametric Ring Resizing</div>
                  <div style={{ fontSize: 11, color: '#94a3b8' }}>
                    Regenerates the ring shank rail to exact ISO 8653:2016 / US / UK inner diameter while preserving gemstone mm dimensions, facet geometry, prong diameters, and gallery height.
                  </div>
                  <div className="field-grid">
                    <div className="field">
                      <label>Size Standard</label>
                      <select value={resizeStd} onChange={(e) => setResizeStd(e.target.value)}>
                        <option value="US">US Size</option>
                        <option value="UK">UK Size</option>
                        <option value="EU">EU (ISO 8653 mm circ)</option>
                        <option value="DIAMETER_MM">Custom Inner Dia (mm)</option>
                        <option value="CIRCUMFERENCE_MM">Custom Circ (mm)</option>
                      </select>
                    </div>
                    <div className="field">
                      <label>Target Size</label>
                      <input value={resizeVal} onChange={(e) => setResizeVal(e.target.value)} placeholder="e.g. 8 or N 1/2 or 54" />
                    </div>
                  </div>
                  <button
                    className="btn btn-gold"
                    disabled={!!busy || !activeVersion?.spec?.ring}
                    onClick={handleResize}
                  >
                    <Ruler size={14} /> Apply Parametric Resize
                  </button>
                </div>

                {lastResizeReport && (
                  <div className="card">
                    <div className="card-title">Before / After Dimensional Report</div>
                    <div className="kv-row"><span>Uniform Scaling Used</span><span className="badge badge-ok">FALSE (Parametric)</span></div>
                    <div className="kv-row"><span>Original Inner Dia</span><span>{lastResizeReport.original.inner_diameter_mm} mm ({lastResizeReport.original.standard} {lastResizeReport.original.value})</span></div>
                    <div className="kv-row"><span>Target Inner Dia</span><span>{lastResizeReport.target.inner_diameter_mm} mm (EU {lastResizeReport.target.eu_iso_8653})</span></div>
                    <div className="kv-row"><span>Delta Circumference</span><span>{lastResizeReport.delta_circumference_mm >= 0 ? '+' : ''}{lastResizeReport.delta_circumference_mm} mm</span></div>
                    {lastResizeReport.preserved_features?.map((f: string, idx: number) => (
                      <div key={idx} style={{ fontSize: 11, color: '#4ade80' }}>✓ {f}</div>
                    ))}
                    {lastResizeReport.engineering_warnings?.map((w: string, idx: number) => (
                      <div key={idx} style={{ fontSize: 11, color: '#fbbf24' }}>⚠ {w}</div>
                    ))}
                  </div>
                )}

                <div className="card">
                  <div className="card-title">Batch Size-Family Generator</div>
                  <div className="field">
                    <label>Comma-separated sizes ({resizeStd})</label>
                    <input value={familySizesText} onChange={(e) => setFamilySizesText(e.target.value)} />
                  </div>
                  <button
                    className="btn"
                    disabled={!!busy || !activeVersion?.spec?.ring}
                    onClick={handleSizeFamily}
                  >
                    Generate Validated Size Family
                  </button>
                  {familyResult && (
                    <table className="data-tbl">
                      <thead>
                        <tr><th>Size</th><th>ID (mm)</th><th>Metal (g)</th><th>Gem (ct)</th><th>WT</th></tr>
                      </thead>
                      <tbody>
                        {familyResult.variants.map((v: any) => (
                          <tr key={v.size}>
                            <td>{v.size}</td>
                            <td>{v.inner_diameter_mm}</td>
                            <td>{v.metal_mass_g.toFixed(2)}</td>
                            <td>{v.gem_carats.toFixed(2)}</td>
                            <td>{v.is_watertight ? '✓' : '✗'}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                </div>
              </>
            )}

            {/* TAB 4: PHYSICS & FEA */}
            {activeTab === 'physics' && phys && (
              <>
                <div className="card">
                  <div className="card-title">Multi-Material Mass & Volume</div>
                  <div className="kv-row"><span>Metal Mass</span><span>{phys.mass_analysis.metal_mass_g} g ({phys.mass_analysis.metal_mass_dwt} dwt)</span></div>
                  <div className="kv-row"><span>Gemstone Total Weight</span><span>{phys.mass_analysis.gemstone_total_carats} ct ({phys.mass_analysis.gemstone_mass_g} g)</span></div>
                  <div className="kv-row"><span>Total Assembly Mass</span><span>{phys.mass_analysis.total_mass_g} g</span></div>
                  <div className="kv-row"><span>Metal Volume</span><span>{phys.mass_analysis.metal_volume_mm3} mm³</span></div>
                  <div className="kv-row"><span>Center of Mass (mm)</span><span>[{phys.mass_analysis.center_of_mass_mm.join(', ')}]</span></div>
                </div>

                {phys.mechanical_fea?.prong_cantilever && (
                  <div className="card">
                    <div className="card-title">Prong Cantilever FEA (SciPy Sparse FEM)</div>
                    <div style={{ fontSize: 10, color: '#94a3b8' }}>{phys.mechanical_fea.prong_cantilever.solver}</div>
                    <div className="kv-row"><span>Applied Snag Load</span><span>{phys.mechanical_fea.prong_cantilever.inputs.tip_load_n} N</span></div>
                    <div className="kv-row"><span>Tip Deflection</span><span>{phys.mechanical_fea.prong_cantilever.results.tip_deflection_mm} mm</span></div>
                    <div className="kv-row"><span>Root Von Mises Stress</span><span>{phys.mechanical_fea.prong_cantilever.results.root_von_mises_mpa} MPa</span></div>
                    <div className="kv-row"><span>Safety Factor vs Yield</span><span>{phys.mechanical_fea.prong_cantilever.results.safety_factor_vs_yield}× ({phys.mechanical_fea.prong_cantilever.results.yield_status})</span></div>
                  </div>
                )}

                {phys.mechanical_fea?.ring_shank && (
                  <div className="card">
                    <div className="card-title">Ring Shank Curved-Beam (Winkler-Bach)</div>
                    <div className="kv-row"><span>Diametral Pinch Load</span><span>{phys.mechanical_fea.ring_shank.inputs.diametral_pinch_load_n} N</span></div>
                    <div className="kv-row"><span>Diametral Deflection</span><span>{phys.mechanical_fea.ring_shank.results.diametral_deflection_mm} mm</span></div>
                    <div className="kv-row"><span>Inner-Fiber Peak Stress</span><span>{phys.mechanical_fea.ring_shank.results.inner_fiber_peak_stress_mpa} MPa (Ki={phys.mechanical_fea.ring_shank.results.winkler_bach_factor_ki})</span></div>
                    <div className="kv-row"><span>Safety Factor</span><span>{phys.mechanical_fea.ring_shank.results.safety_factor_vs_yield}×</span></div>
                  </div>
                )}

                <div className="card">
                  <div className="card-title">
                    <span>Thermal & Casting Shrinkage</span>
                    <span className="badge badge-warn">APPROXIMATE</span>
                  </div>
                  <div className="kv-row"><span>Primary Alloy</span><span>{phys.thermal_casting.primary_alloy}</span></div>
                  <div className="kv-row"><span>Solidus / Liquidus</span><span>{phys.thermal_casting.solidus_c}–{phys.thermal_casting.liquidus_c} °C</span></div>
                  <div className="kv-row"><span>Linear Shrinkage Est.</span><span>{phys.thermal_casting.approx_casting_linear_shrinkage_pct}% (Scale {phys.thermal_casting.wax_pattern_compensation_scale_factor}×)</span></div>
                  <div className="kv-row"><span>Chvorinov Modulus (V/A)</span><span>{phys.thermal_casting.chvorinov_solidification_modulus_v_over_a_mm} mm</span></div>
                  <div className="kv-row"><span>Min Sprue Dia Guidance</span><span>{phys.thermal_casting.recommended_sprue_min_diameter_mm} mm</span></div>
                </div>

                {phys.optical_physics?.gemstones?.length > 0 && (
                  <div className="card">
                    <div className="card-title">Gemstone Optical Physics</div>
                    {phys.optical_physics.gemstones.map((g: any) => (
                      <div key={g.gemstone_id} style={{ borderBottom: '1px solid #273247', paddingBottom: 6 }}>
                        <div style={{ fontWeight: 700, color: '#7dd3fc' }}>{g.name} (RI {g.refractive_index})</div>
                        <div className="kv-row"><span>Fresnel R0 / TIR Critical</span><span>{g.fresnel_normal_reflectance_r0_pct}% / {g.tir_critical_angle_deg}°</span></div>
                        <div className="kv-row"><span>Dispersion B–G (45° split)</span><span>{g.dispersion_bg} ({g.dispersion_split_at_45deg_incidence_deg}°)</span></div>
                      </div>
                    ))}
                  </div>
                )}
              </>
            )}

            {/* TAB 5: AUTOMATED QA, CRITIC REPAIR & MANUFACTURING PROFILES */}
            {activeTab === 'mfg' && catalog && (
              <>
                <div className="card">
                  <div className="card-title">Manufacturing Process Profile</div>
                  <select
                    value={mfgProfileId}
                    onChange={(e) => setMfgProfileId(e.target.value)}
                  >
                    {catalog.manufacturing_profiles.map((p: any) => (
                      <option key={p.profile_id} value={p.profile_id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <button
                      className="btn btn-gold"
                      style={{ flex: 1 }}
                      disabled={!!busy}
                      onClick={() => handleGenerate(activeVersion?.spec || draftSpec, `Mfg Assessment (${mfgProfileId})`)}
                    >
                      Re-Assess Profile
                    </button>
                    <button className="btn" disabled={!!busy} onClick={handleRunRepair}>
                      <Wrench size={13} /> Critic & Repair
                    </button>
                  </div>
                </div>

                {mfg && (
                  <div className="card">
                    <div className="card-title">
                      <span>Process Checks</span>
                      <span className={`badge ${mfg.overall_status === 'FAIL' ? 'badge-err' : 'badge-warn'}`}>
                        {mfg.overall_status}
                      </span>
                    </div>
                    <div style={{ fontSize: 10, color: '#94a3b8' }}>Source: {mfg.source_citation}</div>
                    {mfg.checks.map((ck: any) => (
                      <div key={ck.rule_id} style={{ borderBottom: '1px solid #273247', padding: '5px 0' }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                          <b style={{ fontSize: 11 }}>{ck.name}</b>
                          <span
                            className={`badge ${
                              ck.status === 'PASS'
                                ? 'badge-ok'
                                : ck.status === 'FAIL'
                                ? 'badge-err'
                                : 'badge-warn'
                            }`}
                          >
                            {ck.status}
                          </span>
                        </div>
                        <div style={{ fontSize: 11, color: '#cbd5e1', marginTop: 2 }}>Measured: {ck.measured}</div>
                        <div style={{ fontSize: 10, color: '#94a3b8' }}>Req: {ck.requirement}</div>
                      </div>
                    ))}
                  </div>
                )}

                {project && activeVersion?.artifacts?.inspection_png && (
                  <div className="card">
                    <div className="card-title">Independent Multi-View Inspection Render</div>
                    <img
                      src={`/api/projects/${project.project_id}/versions/${activeVersion.version_id}/inspection.png`}
                      alt="4-view CAD inspection sheet"
                      style={{ width: '100%', borderRadius: 6, border: '1px solid #273247' }}
                    />
                  </div>
                )}
              </>
            )}

            {/* TAB 6: MULTI-FORMAT VERIFIED EXPORTS */}
            {activeTab === 'export' && project && activeVersion && (
              <>
                <div className="card">
                  <div className="card-title">Export Deliverables (Reload-Verified)</div>
                  <button className="btn btn-gold" disabled={!!busy} onClick={handleRunVerifiedExport}>
                    <CheckCircle2 size={14} /> Build & Independently Verify Full Package
                  </button>
                  <div className="field-grid" style={{ marginTop: 6 }}>
                    {[
                      { fmt: 'glb', label: 'GLB (PBR Web)' },
                      { fmt: 'gltf', label: 'GLTF (JSON)' },
                      { fmt: 'stl', label: 'STL (Castable Metal)' },
                      { fmt: '3mf', label: '3MF (Manufacturing)' },
                      { fmt: 'obj', label: 'OBJ (+MTL)' },
                      { fmt: 'step', label: 'STEP AP214' },
                    ].map((f) => (
                      <a
                        key={f.fmt}
                        className="btn btn-sm"
                        style={{ textDecoration: 'none' }}
                        href={`/api/projects/${project.project_id}/versions/${activeVersion.version_id}/download/${f.fmt}`}
                      >
                        <Download size={12} /> {f.label}
                      </a>
                    ))}
                  </div>
                  <a
                    className="btn"
                    style={{ textDecoration: 'none', marginTop: 4 }}
                    href={`/api/projects/${project.project_id}/versions/${activeVersion.version_id}/download/zip`}
                  >
                    <Download size={13} /> Download Complete Audited Project ZIP
                  </a>
                </div>

                {exportAudit && (
                  <div className="card">
                    <div className="card-title">
                      <span>Independent Reload Verification</span>
                      <span className={`badge ${exportAudit.all_verified ? 'badge-ok' : 'badge-err'}`}>
                        {exportAudit.all_verified ? 'ALL VERIFIED' : 'CHECK FAILURES'}
                      </span>
                    </div>
                    {exportAudit.verifications.map((v: any) => (
                      <div key={v.format} style={{ borderBottom: '1px solid #273247', padding: '5px 0', fontSize: 11 }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                          <b>{v.format}</b>
                          <span className={`badge ${v.reload_verified ? 'badge-ok' : 'badge-err'}`}>
                            {v.reload_verified ? 'RELOAD OK' : 'FAILED'}
                          </span>
                        </div>
                        <div style={{ color: '#94a3b8', fontSize: 10 }}>
                          Reader: {v.independent_reader} · {(v.file_size_bytes / 1024).toFixed(1)} KB
                        </div>
                        <div style={{ color: '#64748b', fontSize: 10, fontFamily: 'monospace' }}>
                          SHA-256: {v.sha256.slice(0, 20)}…
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </>
            )}
          </div>
        </aside>

        {/* CENTER: LIVE THREE.JS PBR STUDIO VIEWER */}
        <main style={{ position: 'relative', overflow: 'hidden' }}>
          <ThreeViewer
            glbUrl={glbUrl}
            versionKey={`${project?.project_id || 'none'}_${activeVersion?.version_id || '0'}`}
            onSelectComponent={setSelectedComp}
            selectedComponentId={selectedComp}
          />
        </main>

        {/* RIGHT TELEMETRY RAIL */}
        <aside className="right-rail">
          <div className="card">
            <div className="card-title">Geometry QC Telemetry</div>
            {val ? (
              <>
                <div className="kv-row">
                  <span>Watertight / 2-Manifold</span>
                  <span className={`badge ${val.is_watertight && val.is_manifold ? 'badge-ok' : 'badge-err'}`}>
                    {val.is_watertight && val.is_manifold ? 'PASS' : 'DEFECT'}
                  </span>
                </div>
                <div className="kv-row"><span>Open / Non-Manifold Edges</span><span>{val.open_boundary_edges} / {val.non_manifold_edges}</span></div>
                <div className="kv-row"><span>Triangles / Vertices</span><span>{val.total_triangles.toLocaleString()} / {val.total_vertices.toLocaleString()}</span></div>
                <div className="kv-row"><span>Volume</span><span>{val.total_volume_mm3.toFixed(1)} mm³</span></div>
                <div className="kv-row"><span>Wall Thickness (P5 / Med)</span><span>{val.wall_thickness_mm.p5_mm} / {val.wall_thickness_mm.median_mm} mm</span></div>
                <div className="kv-row"><span>BBox (X×Y×Z mm)</span><span>{val.bounding_box_mm.x}×{val.bounding_box_mm.y}×{val.bounding_box_mm.z}</span></div>
              </>
            ) : (
              <div style={{ color: '#94a3b8' }}>No geometry loaded</div>
            )}
          </div>

          {phys && (
            <div className="card">
              <div className="card-title">Physical Mass Estimate</div>
              <div className="kv-row"><span>Precious Metal</span><span>{phys.mass_analysis.metal_mass_g.toFixed(2)} g</span></div>
              <div className="kv-row"><span>Gemstone Carats</span><span>{phys.mass_analysis.gemstone_total_carats.toFixed(2)} ct</span></div>
              <div className="kv-row"><span>Total Mass</span><span>{phys.mass_analysis.total_mass_g.toFixed(2)} g</span></div>
              {phys.mass_analysis.by_material.map((m: any) => (
                <div key={m.material_name} style={{ fontSize: 11, color: '#94a3b8' }}>
                  • {m.material_name}: {m.mass_g.toFixed(2)} g {m.carats > 0 ? `(${m.carats.toFixed(2)} ct)` : ''}
                </div>
              ))}
            </div>
          )}

          {activeVersion?.spec?.components?.length > 0 && (
            <div className="card">
              <div className="card-title">Selected / Assembly Tree</div>
              {activeVersion.spec.components.slice(0, 12).map((c: any) => (
                <div
                  key={c.component_id}
                  onClick={() => setSelectedComp(c.component_id)}
                  style={{
                    padding: '4px 6px',
                    borderRadius: 5,
                    cursor: 'pointer',
                    background: selectedComp === c.component_id ? 'rgba(229,190,92,0.18)' : 'rgba(10,13,18,0.45)',
                    border: '1px solid #273247',
                    fontSize: 11,
                  }}
                >
                  <div style={{ fontWeight: 600 }}>{c.name}</div>
                  <div style={{ fontSize: 10, color: '#94a3b8' }}>
                    {c.material_id} · {c.dimensions_mm?.x}×{c.dimensions_mm?.y}×{c.dimensions_mm?.z} mm
                  </div>
                </div>
              ))}
            </div>
          )}

          <div className="card">
            <div className="card-title">Industrial Release Gates</div>
            {[
              { lv: 'LEVEL_1_VISUAL_RECONSTRUCTION', label: 'L1 Visual 3D Model' },
              { lv: 'LEVEL_2_EDITABLE_DIGITAL_MODEL', label: 'L2 Editable Parametric CAD' },
              { lv: 'LEVEL_3_GEOMETRICALLY_VALID', label: 'L3 Geometry QC Valid' },
              { lv: 'LEVEL_4_PROCESS_ASSESSED', label: 'L4 Process Profile Assessed' },
              { lv: 'LEVEL_5_ENGINEERING_REVIEWED', label: 'L5 Human Engineering Sign-Off' },
            ].map((g, idx) => {
              const rank = ['LEVEL_0_UNVALIDATED', 'LEVEL_1_VISUAL_RECONSTRUCTION', 'LEVEL_2_EDITABLE_DIGITAL_MODEL', 'LEVEL_3_GEOMETRICALLY_VALID', 'LEVEL_4_PROCESS_ASSESSED', 'LEVEL_5_ENGINEERING_REVIEWED'].indexOf(gate);
              const reached = idx + 1 <= rank;
              return (
                <div key={g.lv} style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11 }}>
                  <span style={{ color: reached ? '#f1f5f9' : '#64748b' }}>{g.label}</span>
                  <span className={`badge ${idx === 4 ? 'badge-warn' : reached ? 'badge-ok' : 'badge-muted'}`}>
                    {idx === 4 ? 'HUMAN REQ' : reached ? 'PASS' : 'PENDING'}
                  </span>
                </div>
              );
            })}
          </div>
        </aside>
      </div>
    </div>
  );
};

export default App;
