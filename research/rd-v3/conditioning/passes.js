// Evaluated in the benchmark page after the fixed-camera colour frame has been saved.
async ({width,height}) => {
  const T = await import(performance.getEntriesByType('resource').find(
    r=>new URL(r.name).pathname.endsWith('/deps/three.js')).name);
  const {scene,renderer,camera} = lab.art;
  if(!renderer.getContext().getExtension('EXT_color_buffer_float'))throw Error('Float passes unavailable');
  const ids={terrain:1,house:2,'deck-1':3,'path-1':4,'patio-1':5,'bench-1':6,'wall-study':7};
  const previous=[],temporary=[];
  const target=new T.WebGLRenderTarget(width,height,{type:T.FloatType,depthBuffer:true});
  const background=scene.background, tone=renderer.toneMapping, shadow=renderer.shadowMap.enabled;
  try {
    renderer.toneMapping=T.NoToneMapping;renderer.shadowMap.enabled=false;
    scene.background=new T.Color(0);
    scene.traverse(o=>{
      if(!o.isMesh || !o.visible)return;
      let p=o,id=null;
      while(p && !id){id=ids[p.userData.surface]??ids[p.userData.id]??ids[p.name];p=p.parent;}
      previous.push([o,o.material,o.visible]);
      if(!id){o.visible=false;return;}
      const mat=new T.ShaderMaterial({
        uniforms:{objectId:{value:id}},side:T.DoubleSide,
        vertexShader:`varying vec3 n; varying float z;
        void main(){vec4 v=modelViewMatrix*vec4(position,1.); n=normalMatrix*normal;z=-v.z;gl_Position=projectionMatrix*v;}`,
        fragmentShader:`varying vec3 n; varying float z;uniform float objectId;
        void main(){vec3 a=normalize(n); if(!gl_FrontFacing)a=-a;
        gl_FragColor=vec4(objectId,z,a.x,a.y);}`
      });temporary.push(mat);o.material=mat;
    });
    // Encode the complete signed view-space normal separately (two components cannot recover its sign).
    function read(){
      const data=new Float32Array(width*height*4);
      renderer.setRenderTarget(target);renderer.render(scene,camera);
      renderer.readRenderTargetPixels(target,0,0,width,height,data);
      const bytes=new Uint8Array(data.buffer);let chunks='';
      for(let i=0;i<bytes.length;i+=16384)chunks+=String.fromCharCode(...bytes.subarray(i,i+16384));
      return btoa(chunks);
    }
    const packed=read();
    for(const m of temporary){
      m.fragmentShader='varying vec3 n; void main(){gl_FragColor=vec4(normalize(n)*(gl_FrontFacing?1.:-1.),1.);}';
      m.needsUpdate=true;
    }
    return {ids,packed,normals:read(),camera:lab.art.cameraRecord(),geometryHash:await lab.geometryHash()};
  } finally {
    for(const [o,m,v] of previous){o.material=m;o.visible=v;}
    renderer.setRenderTarget(null);renderer.toneMapping=tone;renderer.shadowMap.enabled=shadow;scene.background=background;
    temporary.forEach(m=>m.dispose());target.dispose();renderer.render(scene,camera);
  }
}
