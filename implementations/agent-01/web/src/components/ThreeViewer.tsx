import React, { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { OBJLoader } from 'three/examples/jsm/loaders/OBJLoader.js';
import { STLLoader } from 'three/examples/jsm/loaders/STLLoader.js';
import {
  Box,
  Camera,
  Eye,
  EyeOff,
  Maximize2,
  RotateCcw,
  RotateCw,
  Ruler,
  Scissors,
  Upload,
} from 'lucide-react';

export interface ViewerComponentInfo {
  id: string;
  name: string;
  materialId: string;
  isGem: boolean;
  visible: boolean;
}

interface ThreeViewerProps {
  glbUrl: string | null;
  versionKey: string;
  onSelectComponent?: (compId: string | null) => void;
  selectedComponentId?: string | null;
}

type ViewMode = 'material' | 'solid' | 'wireframe';

export const ThreeViewer: React.FC<ThreeViewerProps> = ({
  glbUrl,
  versionKey,
  onSelectComponent,
  selectedComponentId,
}) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const rendererRef = useRef<THREE.WebGLRenderer | null>(null);
  const sceneRef = useRef<THREE.Scene | null>(null);
  const cameraRef = useRef<THREE.PerspectiveCamera | null>(null);
  const controlsRef = useRef<OrbitControls | null>(null);
  const modelGroupRef = useRef<THREE.Group | null>(null);
  const bboxHelperRef = useRef<THREE.Box3Helper | null>(null);
  const measureGroupRef = useRef<THREE.Group | null>(null);
  const clipPlaneRef = useRef<THREE.Plane>(new THREE.Plane(new THREE.Vector3(0, -1, 0), 100));
  const originalMatsRef = useRef<Map<THREE.Mesh, THREE.Material | THREE.Material[]>>(new Map());
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [viewMode, setViewMode] = useState<ViewMode>('material');
  const [autoRotate, setAutoRotate] = useState<boolean>(false);
  const [showBbox, setShowBbox] = useState<boolean>(false);
  const [clipEnabled, setClipEnabled] = useState<boolean>(false);
  const [clipAxis, setClipAxis] = useState<'x' | 'y' | 'z'>('y');
  const [clipOffset, setClipOffset] = useState<number>(0);
  const [measureMode, setMeasureMode] = useState<boolean>(false);
  const [measurePts, setMeasurePts] = useState<THREE.Vector3[]>([]);
  const [measureDistMm, setMeasureDistMm] = useState<number | null>(null);
  const [components, setComponents] = useState<ViewerComponentInfo[]>([]);
  const [bboxDims, setBboxDims] = useState<{ x: number; y: number; z: number } | null>(null);
  const [exposure, setExposure] = useState<number>(1.18);
  const [loadStatus, setLoadStatus] = useState<string>('Ready');

  const measureModeRef = useRef(measureMode);
  measureModeRef.current = measureMode;

  // Build procedural HDR Studio Lighting Environment (softboxes + dark contrast strips for gold!)
  const createJewelryStudioEnv = (renderer: THREE.WebGLRenderer) => {
    const pmrem = new THREE.PMREMGenerator(renderer);
    pmrem.compileEquirectangularShader();
    const envScene = new RoomEnvironment();
    // Add high-contrast bright softbox light strips and dark studio bounce cards for realistic gold luster
    const softMat1 = new THREE.MeshBasicMaterial({ color: new THREE.Color(6.0, 5.8, 5.4) });
    const softMat2 = new THREE.MeshBasicMaterial({ color: new THREE.Color(4.2, 4.6, 5.5) });
    const darkCard = new THREE.MeshBasicMaterial({ color: new THREE.Color(0.05, 0.06, 0.08) });

    const topBox = new THREE.Mesh(new THREE.PlaneGeometry(8, 8), softMat1);
    topBox.position.set(0, 6.5, 0);
    topBox.rotation.x = Math.PI / 2;
    envScene.add(topBox);

    const keyBox = new THREE.Mesh(new THREE.PlaneGeometry(5, 7), softMat1);
    keyBox.position.set(6, 3.5, 4);
    keyBox.lookAt(0, 0, 0);
    envScene.add(keyBox);

    const fillBox = new THREE.Mesh(new THREE.PlaneGeometry(5, 6), softMat2);
    fillBox.position.set(-6, 2.5, 3);
    fillBox.lookAt(0, 0, 0);
    envScene.add(fillBox);

    const contrastStrip = new THREE.Mesh(new THREE.PlaneGeometry(3, 6), darkCard);
    contrastStrip.position.set(0, 1.5, -5.5);
    contrastStrip.lookAt(0, 0, 0);
    envScene.add(contrastStrip);

    const envTex = pmrem.fromScene(envScene, 0.025).texture;
    pmrem.dispose();
    return envTex;
  };

  // Initialize Three.js WebGL Studio once
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const scene = new THREE.Scene();
    sceneRef.current = scene;

    const camera = new THREE.PerspectiveCamera(38, el.clientWidth / Math.max(el.clientHeight, 1), 0.1, 1000);
    camera.position.set(24, 18, 30);
    cameraRef.current = camera;

    const renderer = new THREE.WebGLRenderer({
      antialias: true,
      alpha: true,
      preserveDrawingBuffer: true, // Enables real PNG screenshot capture!
    });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setSize(el.clientWidth, el.clientHeight);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = exposure;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.localClippingEnabled = true;
    el.appendChild(renderer.domElement);
    rendererRef.current = renderer;

    // HDR Environment Map
    const envTex = createJewelryStudioEnv(renderer);
    scene.environment = envTex;

    // Studio key, rim, and fill lights for shadows + speculars
    const keyLight = new THREE.DirectionalLight(0xfff7e8, 2.2);
    keyLight.position.set(28, 42, 26);
    keyLight.castShadow = true;
    keyLight.shadow.mapSize.set(1024, 1024);
    keyLight.shadow.bias = -0.0005;
    scene.add(keyLight);

    const fillLight = new THREE.DirectionalLight(0xdcebff, 1.15);
    fillLight.position.set(-30, 20, 18);
    scene.add(fillLight);

    const rimLight = new THREE.DirectionalLight(0xffe9c7, 1.3);
    rimLight.position.set(0, 18, -32);
    scene.add(rimLight);

    // Subtle ground contact shadow plane + subtle radial stage grid
    const floor = new THREE.Mesh(
      new THREE.CircleGeometry(42, 64),
      new THREE.ShadowMaterial({ opacity: 0.38 })
    );
    floor.rotation.x = -Math.PI / 2;
    floor.position.y = -12;
    floor.receiveShadow = true;
    floor.name = '__studio_floor__';
    scene.add(floor);

    const grid = new THREE.PolarGridHelper(32, 12, 6, 64, 0x2a354a, 0x1b2333);
    grid.position.y = -12.02;
    grid.name = '__studio_grid__';
    scene.add(grid);

    const modelGroup = new THREE.Group();
    scene.add(modelGroup);
    modelGroupRef.current = modelGroup;

    const measureGroup = new THREE.Group();
    scene.add(measureGroup);
    measureGroupRef.current = measureGroup;

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.06;
    controls.minDistance = 4;
    controls.maxDistance = 180;
    controlsRef.current = controls;

    // Raycast click handler for component selection & 3D point-to-point measurement
    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2();
    let downX = 0;
    let downY = 0;

    const onPointerDown = (ev: PointerEvent) => {
      downX = ev.clientX;
      downY = ev.clientY;
    };

    const onPointerUp = (ev: PointerEvent) => {
      if (Math.hypot(ev.clientX - downX, ev.clientY - downY) > 5) return;
      if (!modelGroupRef.current || !cameraRef.current) return;
      const rect = renderer.domElement.getBoundingClientRect();
      pointer.x = ((ev.clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((ev.clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(pointer, cameraRef.current);
      const hits = raycaster.intersectObjects(modelGroupRef.current.children, true).filter((h) => h.object.visible);
      if (hits.length === 0) return;

      if (measureModeRef.current) {
        const pt = hits[0].point.clone();
        setMeasurePts((prev) => {
          const next = prev.length >= 2 ? [pt] : [...prev, pt];
          if (next.length === 2) {
            setMeasureDistMm(Number(next[0].distanceTo(next[1]).toFixed(3)));
          } else {
            setMeasureDistMm(null);
          }
          return next;
        });
      } else {
        const obj = hits[0].object as THREE.Mesh;
        const cid = obj.userData?.component_id || obj.name || null;
        if (onSelectComponent) onSelectComponent(cid);
      }
    };

    renderer.domElement.addEventListener('pointerdown', onPointerDown);
    renderer.domElement.addEventListener('pointerup', onPointerUp);

    const onResize = () => {
      if (!containerRef.current || !cameraRef.current || !rendererRef.current) return;
      const w = containerRef.current.clientWidth;
      const h = Math.max(containerRef.current.clientHeight, 1);
      cameraRef.current.aspect = w / h;
      cameraRef.current.updateProjectionMatrix();
      rendererRef.current.setSize(w, h);
    };
    const ro = new ResizeObserver(onResize);
    ro.observe(el);

    let raf = 0;
    const animate = () => {
      raf = requestAnimationFrame(animate);
      controls.update();
      renderer.render(scene, camera);
    };
    animate();

    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      renderer.domElement.removeEventListener('pointerdown', onPointerDown);
      renderer.domElement.removeEventListener('pointerup', onPointerUp);
      controls.dispose();
      envTex.dispose();
      renderer.dispose();
      if (renderer.domElement.parentNode) renderer.domElement.parentNode.removeChild(renderer.domElement);
    };
  }, []);

  // Update exposure
  useEffect(() => {
    if (rendererRef.current) {
      rendererRef.current.toneMappingExposure = exposure;
    }
  }, [exposure]);

  // Update autoRotate
  useEffect(() => {
    if (controlsRef.current) {
      controlsRef.current.autoRotate = autoRotate;
      controlsRef.current.autoRotateSpeed = 2.2;
    }
  }, [autoRotate]);

  // Helper to fit & upgrade loaded Three.js object materials
  const installLoadedObject = (root: THREE.Object3D, label: string) => {
    const group = modelGroupRef.current;
    const scene = sceneRef.current;
    if (!group || !scene) return;

    // Clear previous model
    while (group.children.length > 0) {
      group.remove(group.children[0]);
    }
    originalMatsRef.current.clear();

    const compInfos: ViewerComponentInfo[] = [];

    root.traverse((obj) => {
      if ((obj as THREE.Mesh).isMesh) {
        const mesh = obj as THREE.Mesh;
        mesh.castShadow = true;
        mesh.receiveShadow = true;
        const extras = mesh.userData || {};
        const cid = extras.component_id || mesh.name || `part_${compInfos.length + 1}`;
        const cname = extras.display_name || cid;
        const matId = extras.material_id || 'au_18k_yellow';
        const isGem = Boolean(extras.is_gem);

        // Upgrade to physically based Three.js MeshPhysicalMaterial for jewel-grade luster & optics
        const srcMat = mesh.material as THREE.MeshStandardMaterial | THREE.MeshPhysicalMaterial;
        const baseColor = srcMat?.color ? srcMat.color.clone() : new THREE.Color('#ebc158');
        let physMat: THREE.MeshPhysicalMaterial;
        if (isGem) {
          const ior = (srcMat as any)?.ior || 2.418;
          const transmission = (srcMat as any)?.transmission ?? 0.94;
          physMat = new THREE.MeshPhysicalMaterial({
            color: baseColor,
            metalness: 0.0,
            roughness: Math.min(0.06, srcMat?.roughness ?? 0.015),
            transmission,
            ior,
            thickness: 4.5,
            attenuationColor: baseColor.clone(),
            attenuationDistance: 6.5,
            specularIntensity: 1.0,
            envMapIntensity: 2.35,
            clearcoat: 1.0,
            clearcoatRoughness: 0.02,
            flatShading: true,
            side: THREE.DoubleSide,
          });
          // Apply dispersion where supported in Three r165+
          if ('dispersion' in physMat) {
            (physMat as any).dispersion = matId === 'moissanite' ? 1.6 : matId === 'diamond' ? 0.9 : 0.35;
          }
        } else {
          physMat = new THREE.MeshPhysicalMaterial({
            color: baseColor,
            metalness: srcMat?.metalness ?? 1.0,
            roughness: srcMat?.roughness ?? 0.08,
            clearcoat: 0.25,
            clearcoatRoughness: 0.08,
            envMapIntensity: 1.65,
            side: THREE.DoubleSide,
          });
        }
        mesh.material = physMat;
        originalMatsRef.current.set(mesh, physMat);
        mesh.userData = { ...extras, component_id: cid, display_name: cname, material_id: matId, is_gem: isGem };
        compInfos.push({ id: cid, name: cname, materialId: matId, isGem, visible: true });
      }
    });

    // Center model on origin while preserving exact 1 unit = 1 mm scale!
    const box = new THREE.Box3().setFromObject(root);
    const center = box.getCenter(new THREE.Vector3());
    const size = box.getSize(new THREE.Vector3());
    root.position.sub(center);
    group.add(root);

    // Position studio floor just under the model
    const floor = scene.getObjectByName('__studio_floor__');
    const grid = scene.getObjectByName('__studio_grid__');
    const floorY = -size.y * 0.5 - 1.5;
    if (floor) floor.position.y = floorY;
    if (grid) grid.position.y = floorY - 0.02;

    // Update bounding box helper
    if (bboxHelperRef.current) {
      scene.remove(bboxHelperRef.current);
      bboxHelperRef.current = null;
    }
    const newBox = new THREE.Box3().setFromObject(group);
    const helper = new THREE.Box3Helper(newBox, 0xe5be5c);
    helper.visible = showBbox;
    scene.add(helper);
    bboxHelperRef.current = helper;

    setBboxDims({
      x: Number(size.x.toFixed(2)),
      y: Number(size.y.toFixed(2)),
      z: Number(size.z.toFixed(2)),
    });
    setComponents(compInfos);
    setMeasurePts([]);
    setMeasureDistMm(null);
    setLoadStatus(label);

    // Fit camera cleanly
    const maxDim = Math.max(size.x, size.y, size.z, 12);
    if (cameraRef.current && controlsRef.current) {
      cameraRef.current.position.set(maxDim * 1.15, maxDim * 0.85, maxDim * 1.35);
      controlsRef.current.target.set(0, 0, 0);
      controlsRef.current.update();
    }
  };

  // Load GLB whenever glbUrl or versionKey changes
  useEffect(() => {
    if (!glbUrl) return;
    setLoadStatus('Loading 3D CAD geometry...');
    const loader = new GLTFLoader();
    loader.load(
      `${glbUrl}?t=${encodeURIComponent(versionKey)}`,
      (gltf) => {
        installLoadedObject(gltf.scene, `Loaded GLB (${versionKey})`);
      },
      undefined,
      (err) => {
        console.error('GLB load failed:', err);
        setLoadStatus('Error loading GLB');
      }
    );
  }, [glbUrl, versionKey]);

  // Apply ViewMode (Material / Solid Clay / Wireframe) & Clipping Plane
  useEffect(() => {
    const group = modelGroupRef.current;
    if (!group) return;

    const normal =
      clipAxis === 'x'
        ? new THREE.Vector3(-1, 0, 0)
        : clipAxis === 'y'
        ? new THREE.Vector3(0, -1, 0)
        : new THREE.Vector3(0, 0, -1);
    clipPlaneRef.current.set(normal, clipOffset);
    const activePlanes = clipEnabled ? [clipPlaneRef.current] : [];

    group.traverse((obj) => {
      if (!(obj as THREE.Mesh).isMesh) return;
      const mesh = obj as THREE.Mesh;
      const orig = originalMatsRef.current.get(mesh);
      if (!orig) return;

      if (viewMode === 'material') {
        mesh.material = orig;
        (mesh.material as THREE.Material).clippingPlanes = activePlanes;
        (mesh.material as THREE.Material).needsUpdate = true;
      } else if (viewMode === 'solid') {
        mesh.material = new THREE.MeshStandardMaterial({
          color: mesh.userData?.is_gem ? 0x9bd5f8 : 0xcad2df,
          metalness: 0.12,
          roughness: 0.45,
          side: THREE.DoubleSide,
          clippingPlanes: activePlanes,
        });
      } else {
        mesh.material = new THREE.MeshBasicMaterial({
          color: mesh.userData?.is_gem ? 0x38bdf8 : 0xe5be5c,
          wireframe: true,
          clippingPlanes: activePlanes,
        });
      }
    });
  }, [viewMode, clipEnabled, clipAxis, clipOffset, components.length]);

  // Toggle bounding box visibility
  useEffect(() => {
    if (bboxHelperRef.current) {
      bboxHelperRef.current.visible = showBbox;
    }
  }, [showBbox]);

  // Render 3D Measurement Caliper markers & line
  useEffect(() => {
    const mg = measureGroupRef.current;
    if (!mg) return;
    while (mg.children.length > 0) mg.remove(mg.children[0]);

    const sphereGeo = new THREE.SphereGeometry(0.32, 16, 16);
    const sphereMat = new THREE.MeshBasicMaterial({ color: 0x38bdf8 });
    for (const p of measurePts) {
      const m = new THREE.Mesh(sphereGeo, sphereMat);
      m.position.copy(p);
      mg.add(m);
    }
    if (measurePts.length === 2) {
      const lineGeo = new THREE.BufferGeometry().setFromPoints(measurePts);
      const lineMat = new THREE.LineBasicMaterial({ color: 0x38bdf8, linewidth: 2 });
      mg.add(new THREE.Line(lineGeo, lineMat));
    }
  }, [measurePts]);

  // Camera Preset Views
  const setCameraPreset = (preset: 'hero' | 'front' | 'back' | 'left' | 'right' | 'top' | 'bottom') => {
    if (!cameraRef.current || !controlsRef.current) return;
    const d = Math.max(bboxDims?.x || 22, bboxDims?.y || 22, bboxDims?.z || 12) * 1.85;
    const posMap: Record<typeof preset, [number, number, number]> = {
      hero: [d * 0.65, d * 0.48, d * 0.78],
      front: [0, 0, d],
      back: [0, 0, -d],
      left: [-d, 0, 0],
      right: [d, 0, 0],
      top: [0, d, 0.01],
      bottom: [0, -d, 0.01],
    };
    const [x, y, z] = posMap[preset];
    cameraRef.current.position.set(x, y, z);
    controlsRef.current.target.set(0, 0, 0);
    controlsRef.current.update();
  };

  const toggleComponentVisibility = (id: string) => {
    setComponents((prev) =>
      prev.map((c) => {
        if (c.id !== id) return c;
        const nextVis = !c.visible;
        modelGroupRef.current?.traverse((obj) => {
          if ((obj as THREE.Mesh).isMesh && obj.userData?.component_id === id) {
            obj.visible = nextVis;
          }
        });
        return { ...c, visible: nextVis };
      })
    );
  };

  const captureScreenshot = () => {
    if (!rendererRef.current || !sceneRef.current || !cameraRef.current) return;
    rendererRef.current.render(sceneRef.current, cameraRef.current);
    const dataUrl = rendererRef.current.domElement.toDataURL('image/png');
    const a = document.createElement('a');
    a.href = dataUrl;
    a.download = `jewelforge_studio_${Date.now()}.png`;
    a.click();
  };

  const toggleFullscreen = () => {
    const el = containerRef.current;
    if (!el) return;
    if (!document.fullscreenElement) {
      el.requestFullscreen().catch(() => {});
    } else {
      document.exitFullscreen().catch(() => {});
    }
  };

  const handleLocalFileImport = (ev: React.ChangeEvent<HTMLInputElement>) => {
    const file = ev.target.files?.[0];
    if (!file) return;
    const ext = file.name.split('.').pop()?.toLowerCase();
    const url = URL.createObjectURL(file);

    if (ext === 'glb' || ext === 'gltf') {
      new GLTFLoader().load(url, (gltf) => {
        installLoadedObject(gltf.scene, `Imported ${file.name}`);
        URL.revokeObjectURL(url);
      });
    } else if (ext === 'obj') {
      new OBJLoader().load(url, (obj) => {
        installLoadedObject(obj, `Imported ${file.name}`);
        URL.revokeObjectURL(url);
      });
    } else if (ext === 'stl') {
      new STLLoader().load(url, (geo) => {
        const mesh = new THREE.Mesh(
          geo,
          new THREE.MeshPhysicalMaterial({ color: 0xebc158, metalness: 1.0, roughness: 0.12 })
        );
        mesh.name = file.name;
        const grp = new THREE.Group();
        grp.add(mesh);
        installLoadedObject(grp, `Imported STL ${file.name} (geometry only — no PBR metadata)`);
        URL.revokeObjectURL(url);
      });
    }
    ev.target.value = '';
  };

  return (
    <div className="viewer-wrap" ref={containerRef}>
      {/* Top HUD Bar: Camera Views + Shading Modes + Tools */}
      <div className="viewer-hud-top">
        <div className="hud-group">
          {(['hero', 'front', 'back', 'left', 'right', 'top', 'bottom'] as const).map((v) => (
            <button key={v} className="btn btn-sm" onClick={() => setCameraPreset(v)}>
              {v.toUpperCase()}
            </button>
          ))}
          <button className="btn btn-sm" onClick={() => setCameraPreset('hero')} title="Reset Camera">
            <RotateCcw size={13} />
          </button>
        </div>

        <div className="hud-group">
          <button
            className={`btn btn-sm ${viewMode === 'material' ? 'chip-active' : ''}`}
            onClick={() => setViewMode('material')}
          >
            PBR Studio
          </button>
          <button
            className={`btn btn-sm ${viewMode === 'solid' ? 'chip-active' : ''}`}
            onClick={() => setViewMode('solid')}
          >
            Solid
          </button>
          <button
            className={`btn btn-sm ${viewMode === 'wireframe' ? 'chip-active' : ''}`}
            onClick={() => setViewMode('wireframe')}
          >
            Wireframe
          </button>
          <button
            className={`btn btn-sm ${autoRotate ? 'chip-active' : ''}`}
            onClick={() => setAutoRotate((v) => !v)}
            title="360° Turntable"
          >
            <RotateCw size={13} /> 360°
          </button>
          <button
            className={`btn btn-sm ${showBbox ? 'chip-active' : ''}`}
            onClick={() => setShowBbox((v) => !v)}
            title="Bounding Box"
          >
            <Box size={13} />
          </button>
          <button
            className={`btn btn-sm ${clipEnabled ? 'chip-active' : ''}`}
            onClick={() => setClipEnabled((v) => !v)}
            title="Cross-Section Cut"
          >
            <Scissors size={13} />
          </button>
          <button
            className={`btn btn-sm ${measureMode ? 'chip-active' : ''}`}
            onClick={() => {
              setMeasureMode((v) => !v);
              setMeasurePts([]);
              setMeasureDistMm(null);
            }}
            title="3D Point-to-Point Caliper (mm)"
          >
            <Ruler size={13} />
          </button>
          <button className="btn btn-sm" onClick={captureScreenshot} title="Capture PNG Screenshot">
            <Camera size={13} />
          </button>
          <button className="btn btn-sm" onClick={() => fileInputRef.current?.click()} title="Import Local GLB/OBJ/STL">
            <Upload size={13} />
          </button>
          <button className="btn btn-sm" onClick={toggleFullscreen} title="Fullscreen">
            <Maximize2 size={13} />
          </button>
          <input
            ref={fileInputRef}
            type="file"
            accept=".glb,.gltf,.obj,.stl"
            style={{ display: 'none' }}
            onChange={handleLocalFileImport}
          />
        </div>
      </div>

      {/* Bottom HUD: Live Dimensions, Clipping Slider, Measurement Readout & Component Visibility */}
      <div className="viewer-hud-bottom">
        <div className="hud-group" style={{ flexDirection: 'column', gap: 6, minWidth: 220 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, fontSize: 11 }}>
            <span style={{ color: '#94a3b8' }}>{loadStatus}</span>
            {bboxDims && (
              <span style={{ color: '#e5be5c', fontWeight: 700 }}>
                {bboxDims.x} × {bboxDims.y} × {bboxDims.z} mm
              </span>
            )}
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 11 }}>
            <span style={{ color: '#94a3b8' }}>Exposure</span>
            <input
              type="range"
              min={0.6}
              max={1.9}
              step={0.05}
              value={exposure}
              onChange={(e) => setExposure(parseFloat(e.target.value))}
              style={{ width: 95 }}
            />
            <span>{exposure.toFixed(2)}</span>
          </div>
          {clipEnabled && (
            <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 11 }}>
              <span style={{ color: '#e5be5c' }}>Section</span>
              {(['x', 'y', 'z'] as const).map((ax) => (
                <button
                  key={ax}
                  className={`btn btn-sm ${clipAxis === ax ? 'chip-active' : ''}`}
                  onClick={() => setClipAxis(ax)}
                >
                  {ax.toUpperCase()}
                </button>
              ))}
              <input
                type="range"
                min={-15}
                max={15}
                step={0.25}
                value={clipOffset}
                onChange={(e) => setClipOffset(parseFloat(e.target.value))}
                style={{ width: 90 }}
              />
              <span>{clipOffset.toFixed(1)}mm</span>
            </div>
          )}
          {measureMode && (
            <div style={{ fontSize: 11, color: '#7dd3fc' }}>
              {measureDistMm !== null
                ? `3D Distance: ${measureDistMm.toFixed(3)} mm (click to measure again)`
                : measurePts.length === 1
                ? 'Click second surface point on model...'
                : 'Caliper Active: click two surface points on 3D geometry'}
            </div>
          )}
        </div>

        {/* Component Visibility Mini-Drawer */}
        {components.length > 0 && (
          <div className="hud-group" style={{ flexDirection: 'column', maxHeight: 165, overflowY: 'auto', minWidth: 205 }}>
            <div style={{ fontSize: 10, fontWeight: 700, color: '#e5be5c', textTransform: 'uppercase' }}>
              Assembly Components ({components.length})
            </div>
            {components.map((c) => (
              <div
                key={c.id}
                onClick={() => onSelectComponent && onSelectComponent(c.id)}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 6,
                  padding: '2px 4px',
                  borderRadius: 4,
                  cursor: 'pointer',
                  background: selectedComponentId === c.id ? 'rgba(229,190,92,0.18)' : 'transparent',
                  fontSize: 11,
                }}
              >
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: 145 }}>
                  {c.isGem ? '◆ ' : '● '}
                  {c.name}
                </span>
                <button
                  className="btn btn-sm"
                  style={{ padding: '2px 4px' }}
                  onClick={(e) => {
                    e.stopPropagation();
                    toggleComponentVisibility(c.id);
                  }}
                >
                  {c.visible ? <Eye size={11} /> : <EyeOff size={11} />}
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
