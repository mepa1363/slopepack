import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const {buildSurface, surfaceHeight, groundAt} = await import(pathToFileURL(process.argv[2]));
const {sites} = JSON.parse(readFileSync(new URL('../benchmark.json',import.meta.url)));
function raster(minX,maxX,slope,stepFace=false){
  const cell=0.5,nx=Math.round((maxX-minX)/cell)+1,nz=41;
  const h=(i)=>{const x=minX+(i%nx)*cell;return x*slope+(stepFace && x>=0 ? 0.8:0);};
  return {minX,minZ:-10,cell,nx,nz,heights:Float32Array.from({length:nx*nz},(_,i)=>h(i))};
}
const results=[];
for(const [name,{site,siteHash}] of Object.entries(sites)){
  for(const resolution of [0.5,2,8]){
    const whole=buildSurface(raster(-12,12,site.slope),resolution);
    const left=buildSurface(raster(-12,0,site.slope),resolution);
    const right=buildSurface(raster(0,12,site.slope),resolution);
    const sampleXs=Array.from({length:49},(_,i)=>-12+i/2);
    const errors=sampleXs.map(x=>Math.abs(surfaceHeight(whole,x,0)-x*site.slope));
    const stepped=buildSurface(raster(-12,12,site.slope,true),resolution);
    results.push({name,siteHash,meshCellM:resolution,edgeMaxErrorM:Math.max(...errors),
      seamMismatchM:Math.abs(surfaceHeight(left,0,0)-surfaceHeight(right,0,0)),
      observedRiseAcross2mmM:surfaceHeight(stepped,.001,0)-surfaceHeight(stepped,-.001,0),
      expectedRiseAcross2mmM:.8+.002*site.slope,
      outsideHeightM:surfaceHeight(whole,300,0)});
  }
}
console.log(JSON.stringify({rows:results,unloadedGroundM:groundAt(2,2)}));
