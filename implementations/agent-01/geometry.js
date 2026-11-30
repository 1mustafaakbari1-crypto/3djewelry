// All coordinates in mm. Components are independent closed triangle meshes.
export function ring(p) {
 const {diameter:d, width:w, thickness:t, stone:s, prong:r}=p;
 if (![d,w,t,s,r].every(Number.isFinite) || d<10 || d>30 || w<1 || w>12 || t<0.6 || t>5 || s<2 || s>12 || r<0.3 || r>2) throw Error('Parameters outside supported ranges.');
 const n=96, v=[], f=[]; const R=d/2;
 // four corners of rectangular annulus, shared vertices for topological checks
 for(let i=0;i<n;i++){let a=2*Math.PI*i/n; for(const [rad,z] of [[R,-w/2],[R+w*0+t,-w/2],[R+t,w/2],[R,w/2]]) v.push([rad*Math.cos(a),rad*Math.sin(a),z]);}
 for(let i=0;i<n;i++) for(let j=0;j<4;j++){let a=4*i+j,b=4*((i+1)%n)+j,c=4*((i+1)%n)+(j+1)%4,e=4*i+(j+1)%4; f.push([a,b,c],[a,c,e]);}
 const band=orient({name:'Shank',material:'metal',vertices:v,faces:f});
 const parts=[band];
 // The setting is conceptual: separate, intersecting solids, not a union or a stone seat.
 const center=R+t+s*0.38;
 const gv=[],gf=[], seg=32; // closed faceted gemstone: table, girdle, pavilion point
 for(let k=0;k<2;k++) for(let i=0;i<seg;i++){let a=2*Math.PI*i/seg, rad=s*(k===0?0.30:0.5), y=center+(k===0?s*0.24:0);gv.push([rad*Math.cos(a),y,rad*Math.sin(a)]);}
 gv.push([0,center+s*0.24,0],[0,center-s*0.48,0]);
 for(let i=0;i<seg;i++){let j=(i+1)%seg;gf.push([64,i,j],[i,seg+i,seg+j],[i,seg+j,j],[65,seg+j,seg+i]);}
 parts.push(orient({name:'Stone',material:'gem',vertices:gv,faces:gf}));
 for(let k=0;k<4;k++){let a=Math.PI/4+k*Math.PI/2, x=Math.cos(a)*s*0.48,z=Math.sin(a)*s*0.48;parts.push(cylinder('Prong '+(k+1),x,z,R+t-0.35,center+s*0.24,r/2));}
 return parts;
}
function cylinder(name,x,z,y0,y1,r){let v=[],f=[],n=24;for(let k=0;k<2;k++)for(let i=0;i<n;i++){let a=2*Math.PI*i/n;v.push([x+r*Math.cos(a),k?y1:y0,z+r*Math.sin(a)]);}v.push([x,y0,z],[x,y1,z]);for(let i=0;i<n;i++){let j=(i+1)%n;f.push([i,j,n+j],[i,n+j,n+i],[2*n,j,i],[2*n+1,n+i,n+j]);}return orient({name,material:'metal',vertices:v,faces:f});}
function volume(m){return m.faces.reduce((sum,[a,b,c])=>{let [x,y,z]=m.vertices[a], [u,v,w]=m.vertices[b], [q,r,s]=m.vertices[c];return sum+(x*(v*s-w*r)-y*(u*s-w*q)+z*(u*r-v*q))/6},0)}
function orient(m){if(volume(m)<0)m.faces=m.faces.map(([a,b,c])=>[a,c,b]);return m;}
export function inspect(m){let edges=new Map(),degenerate=0,area=0;for(const face of m.faces){let [a,b,c]=face.map(i=>m.vertices[i]);let u=b.map((x,i)=>x-a[i]),v=c.map((x,i)=>x-a[i]);let cross=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]];let ar=Math.hypot(...cross)/2;area+=ar;if(ar<1e-10)degenerate++;for(let i=0;i<3;i++){let x=face[i],y=face[(i+1)%3], key=x<y?`${x},${y}`:`${y},${x}`;edges.set(key,(edges.get(key)||0)+1);}}return {vertices:m.vertices.length,triangles:m.faces.length,boundaryEdges:[...edges.values()].filter(x=>x===1).length,nonManifoldEdges:[...edges.values()].filter(x=>x!==2).length,degenerate,volumeMm3:volume(m),areaMm2:area};}
export function stl(parts){let faces=parts.flatMap(m=>m.faces.map(f=>f.map(i=>m.vertices[i]))),buffer=new ArrayBuffer(84+50*faces.length),view=new DataView(buffer);view.setUint32(80,faces.length,true);let off=84;for(const [a,b,c] of faces){let u=b.map((x,i)=>x-a[i]),v=c.map((x,i)=>x-a[i]),n=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]],len=Math.hypot(...n);for(const x of [...n.map(x=>x/len),...a,...b,...c]){view.setFloat32(off,x,true);off+=4;}view.setUint16(off,0,true);off+=2;}return buffer;}
