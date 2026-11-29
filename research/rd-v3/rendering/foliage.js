// An original, deterministic ornamental canopy. Heights are evidence inputs;
// this generic shape does not identify the species or the actual crown.
import * as THREE from 'three';

function randomSequence(seed) {
  let state = seed;
  return () => {
    state = (Math.imul(1664525, state) + 1013904223) >>> 0;
    return state / 4294967296;
  };
}
function instanceSet(geometry, material, transforms) {
  const mesh = new THREE.InstancedMesh(geometry, material, transforms.length);
  for (const [i, item] of transforms.entries()) {
    mesh.setMatrixAt(i, item.matrix);
    if (item.color) mesh.setColorAt(i, item.color);
  }
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}
const compose = (p,q,s) => new THREE.Matrix4().compose(p,q,s);
const v = (x,y,z) => new THREE.Vector3(x,y,z);
const yAxis = v(0,1,0);

function sprayTexture() {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 128;
  const ctx = canvas.getContext('2d');
  const rand = randomSequence(7341);
  ctx.strokeStyle = '#73765a';
  ctx.lineWidth = 2;
  ctx.beginPath(); ctx.moveTo(61,123); ctx.quadraticCurveTo(54,57,67,8); ctx.stroke();
  for (let i=0;i<21;i++) {
    const x=63+(i%2?1:-1)*(9+16*rand()), y=9+i*4.8;
    ctx.lineWidth=1;
    ctx.beginPath(); ctx.moveTo(60,y+9); ctx.lineTo(x,y); ctx.stroke();
    ctx.save(); ctx.translate(x,y); ctx.rotate((i%2?.7:-.7)+rand()*.4);
    ctx.fillStyle = 'hsl('+ (66+rand()*14) + ' 28% ' + (42+rand()*22) + '%)';
    ctx.beginPath(); ctx.moveTo(0,8); ctx.quadraticCurveTo(-8,0,0,-13);
    ctx.quadraticCurveTo(8,-2,0,8); ctx.fill(); ctx.restore();
  }
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

export function vegetation(trees,slope) {
  const foliage = new THREE.Group();
  foliage.name='Illustrative vegetation';
  const rand=randomSequence(18231);
  const bark=new THREE.MeshStandardMaterial({color:0x6f604b,roughness:1});
  const atlas=sprayTexture();
  const leaf=new THREE.MeshStandardMaterial({map:atlas,alphaTest:.37,side:THREE.DoubleSide,roughness:1});
  const farLeaf=new THREE.MeshStandardMaterial({color:0x71824a,roughness:1,flatShading:true});
  const grass=new THREE.MeshStandardMaterial({color:0x869451,roughness:1,side:THREE.DoubleSide});
  const barkSegments=[],blades=[];
  const branch=(a,b,r)=>{
    const dir=b.clone().sub(a);
    const orientation=new THREE.Quaternion().setFromUnitVectors(yAxis,dir.clone().normalize());
    barkSegments.push({matrix:compose(a.clone().lerp(b,.5),orientation,v(r,dir.length(),r))});
  };
  for (const tree of trees) {
    const {east,north,heightM:h}=tree;
    const root=v(east,east*slope,-north), cards=[],clouds=[];
    const local=(x,y,z)=>v(x*h,y*h,z*h).add(root);
    branch(root,local(.008,.83,-.015),h*.023);
    for(let j=0;j<21;j++) {
      const angle=j*2.39996+rand()*.5;
      const t=j/21, y=.39+t*.51;
      const radius=.23*Math.sqrt(Math.max(.05,1-((y-.66)/.35)**2))*(.72+rand()*.42);
      const tip=local(Math.cos(angle)*radius,y,Math.sin(angle)*radius);
      branch(local(.002,y-.21,0),tip,h*(.009-.005*t));
      const color=new THREE.Color().setHSL(.20+rand()*.025,.30,.38+rand()*.14);
      clouds.push({matrix:compose(tip,new THREE.Quaternion(),v(h*.10,h*.13,h*.10)),color});
      for(let k=0;k<38;k++) {
        const a=rand()*6.283, dy=rand()*2-1, d=Math.sqrt(1-dy*dy)*h*.105;
        const p=tip.clone().add(v(Math.cos(a)*d,dy*h*.093,Math.sin(a)*d));
        const q=new THREE.Quaternion().setFromEuler(new THREE.Euler(rand()*2-.9,a,rand()-.5));
        cards.push({matrix:compose(p,q,v(h*.145,h*.163,1)),color});
      }
    }
    // LOD thresholds are in actual world metres and camera distance.
    const lod=new THREE.LOD();
    lod.position.copy(root);
    const near=instanceSet(new THREE.PlaneGeometry(1,1),leaf,cards);
    const far=instanceSet(new THREE.IcosahedronGeometry(1,0),farLeaf,clouds);
    near.position.copy(root).multiplyScalar(-1); far.position.copy(near.position);
    lod.addLevel(near,0); lod.addLevel(far,28,.12);
    foliage.add(lod);
    // Decorative underplanting occupies only the vicinity of candidate roots.
    for(let i=0;i<190;i++) {
      const a=rand()*6.283,r=Math.sqrt(rand())*h*.25;
      const x=east+Math.cos(a)*r,z=-north+Math.sin(a)*r;
      const blade=.09+.17*rand();
      const q=new THREE.Quaternion().setFromEuler(new THREE.Euler(rand()*.6,a,rand()*.7-.35));
      blades.push({matrix:compose(v(x,x*slope+blade/2,z),q,v(.025+rand()*.03,blade,.025))});
    }
  }
  if(trees.length) {
    foliage.add(instanceSet(new THREE.CylinderGeometry(.65,1,1,6),bark,barkSegments));
    foliage.add(instanceSet(new THREE.ConeGeometry(1,1,3),grass,blades));
  }
  return foliage;
}
