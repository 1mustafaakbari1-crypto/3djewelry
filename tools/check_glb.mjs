// Parse a GLB with the SAME three.js GLTFLoader the viewer uses, and report what a browser
// would see. GLTFLoader imports the bare specifier "three", so this script maps it with a
// node loader hook that rewrites "three" to the vendored module (the browser does the same
// thing with the importmap in jf/web/index.html).
//
// Usage:  node tools/check_glb.mjs <file.glb>
import { readFileSync } from 'fs';
import { pathToFileURL } from 'url';
import { register } from 'module';

const VENDOR = new URL('../jf/web/vendor/', import.meta.url);
register('data:text/javascript,' + encodeURIComponent(`
  export async function resolve(specifier, context, next) {
    if (specifier === 'three') {
      return { url: ${JSON.stringify(VENDOR.href + 'three.module.min.js')}, shortCircuit: true };
    }
    return next(specifier, context);
  }
`));

const { GLTFLoader } = await import(VENDOR.href + 'GLTFLoader.js');
const buf = readFileSync(process.argv[2]);
const gltf = await new Promise((res, rej) => {
  new GLTFLoader().parse(
    buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength), '', res, rej);
});
let meshes = 0, tris = 0; const mats = new Set();
gltf.scene.traverse((o) => {
  if (!o.isMesh) return;
  meshes++;
  const g = o.geometry;
  tris += (g.index ? g.index.count : g.attributes.position.count) / 3;
  const m = o.material;
  mats.add(`${m.name}: metalness=${m.metalness} roughness=${m.roughness}` +
    (m.transmission ? ` transmission=${m.transmission} ior=${m.ior}` : ''));
});
console.log(JSON.stringify({ meshes, triangles: Math.round(tris), materials: [...mats] }, null, 1));
