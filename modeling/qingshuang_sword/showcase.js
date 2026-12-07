import * as THREE from 'three';

const TAU = 2 * Math.PI;
function windMaterial(lane) {
  return new THREE.ShaderMaterial({
    uniforms: { phase: {value:0}, lane: {value:lane} },
    transparent:true, depthWrite:false, side:THREE.DoubleSide, blending:THREE.AdditiveBlending,
    vertexShader:`
      varying vec2 strand;
      void main() {
        strand = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.);
      }`,
    fragmentShader:`
      varying vec2 strand;
      uniform float phase, lane;
      float ridge(float x,float c,float w) { return max(0.,1.-abs(x-c)/w); }
      void main() {
        float q = strand.x, u = strand.y;
        float crest = pow(.5 + .5*cos(6.2831853*(1.7*u-phase+.31*lane)),5.);
        float rib = ridge(q,.30,.14);
        float vein = ridge(q,.64+.15*sin(6.2831853*(3.3*u+.27*lane)),.065);
        float threads = rib+.60*vein+.58*ridge(q,.91,.045);
        float alpha = (.18*sin(3.1415927*q) + threads) * (.65+.35*crest);
        vec3 blue = mix(vec3(.18,.61,1.),vec3(.40,.82,1.),lane);
        vec3 color = mix(blue,vec3(.84,1.,1.),rib*(.37+.63*crest));
        gl_FragColor = vec4(color*(1.65+4.9*crest),clamp(alpha,0.,1.));
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`,
  });
}

function buildMesh(part) {
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position',new THREE.Float32BufferAttribute(part.positions,3));
  geo.setIndex(part.indices);
  let material;
  if (part.kind === 'sheet') {
    geo.setAttribute('uv',new THREE.Float32BufferAttribute(part.uv,2));
    material = windMaterial(part.lane);
  } else {
    material = new THREE.MeshBasicMaterial({
      color:new THREE.Color(...part.color).multiplyScalar(part.strength), side:THREE.DoubleSide,
      transparent:true, depthWrite:false, blending:THREE.AdditiveBlending,
    });
  }
  const obj = new THREE.Mesh(geo,material);
  obj.name = part.name;
  return obj;
}

export default function qingshuang() {
  let data,root,group,rotor,overlay,video,toast;
  let mode='live', elapsed=0, previousTime=null, request=0, previousStyle;
  let planes=[], sheets=[], pulses=[];
  const resetClock = () => { previousTime=null; };

  function sample() {
    const phase=elapsed*data.fps/data.frames;
    rotor.rotation.y=-TAU*phase;
    for (const mesh of sheets) mesh.material.uniforms.phase.value=phase;
    for (const {object,peak,width} of pulses) {
      const diff=Math.abs(phase-peak);
      const distance=Math.min(diff,1-diff);
      object.visible=distance<width;
      if (object.visible) object.material.opacity=.5+.5*Math.cos(Math.PI*distance/width);
    }
  }

  function show(next) {
    mode=next;
    resetClock();
    root.visible=next==='live';
    overlay.hidden=next==='live';
    if (next==='live') video.pause();
    else video.play().catch(error=>{
      if(error.name!=='AbortError' && mode==='video') toast('请点击播放键查看 GPU 渲染');
    });
  }

  return {
    async prepare() {
      const response=await fetch(new URL('./fx.json',import.meta.url),{cache:'no-cache'});
      if (!response.ok) throw new Error('青霜剑霜光数据加载失败');
      data=await response.json();
    },
    mount(ctx) {
      root=ctx.viewer._currentModel;
      group=new THREE.Group();
      group.name='青霜流光';
      root.add(group);
      rotor=new THREE.Group();
      rotor.name='冰风环流';
      group.add(rotor);
      for (const part of data.parts) {
        const object=buildMesh(part);
        if (part.kind==='mark') group.add(object);
        else rotor.add(object);
        if (part.kind==='sheet') sheets.push(object);
        else pulses.push({object,peak:part.peak,width:part.width});
      }
      planes=[ctx.viewer._shadowFloor,ctx.viewer._gridHelper].filter(Boolean)
        .map(obj=>({obj,y:obj.position.y}));
      for (const {obj,y} of planes) obj.position.y=ctx.viewer._modelBBox.min.y-.09+y;

      overlay=ctx.overlayEl;
      toast=ctx.onToast;
      previousStyle=overlay.style.cssText;
      overlay.style.zIndex='var(--fs-z-canvas)';
      overlay.style.pointerEvents='auto';
      video=document.createElement('video');
      video.src=new URL('./frost.mp4',import.meta.url).href;
      video.loop=true;
      video.muted=true;
      video.playsInline=true;
      video.controls=true;
      video.preload='none';
      video.setAttribute('aria-label','青霜剑 Cycles GPU 渲染');
      video.style.cssText='display:block;width:100%;height:100%;object-fit:contain;background:var(--fs-bg);pointer-events:auto';
      overlay.replaceChildren(video);
      show('live');
      sample();
      function tick(now) {
        const dt=previousTime===null ? 0 : (now-previousTime)/1000;
        previousTime=now;
        if (mode==='live' && !document.hidden && !ctx.viewer.isPaused()) {
          elapsed=(elapsed+dt)%(data.frames/data.fps);
          sample();
        }
        request=requestAnimationFrame(tick);
      }
      document.addEventListener('visibilitychange',resetClock);
      request=requestAnimationFrame(tick);
    },
    getActions() {
      return [
        {id:'live',label:'实时三维',active:mode==='live',onClick:()=>show('live')},
        {id:'video',label:'GPU 渲染',active:mode==='video',onClick:()=>show('video')},
      ];
    },
    dispose() {
      mode='closed';
      cancelAnimationFrame(request);
      document.removeEventListener('visibilitychange',resetClock);
      if (video) {
        video.pause();
        video.removeAttribute('src');
        video.load();
        video.remove();
      }
      if (overlay) {
        overlay.style.cssText=previousStyle;
        overlay.hidden=true;
      }
      if (root) root.visible=true;
      for (const {obj,y} of planes) obj.position.y=y;
      group?.removeFromParent();
      group?.traverse(obj=>{
        obj.geometry?.dispose();
        obj.material?.dispose();
      });
      sheets=[]; pulses=[];
    },
  };
}
