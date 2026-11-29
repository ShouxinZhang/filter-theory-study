import * as THREE from 'three';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';

const stage=document.querySelector('#stage');
const renderer=new THREE.WebGLRenderer({antialias:true,alpha:false,preserveDrawingBuffer:true});
renderer.setPixelRatio(Math.min(window.devicePixelRatio,1.7));
renderer.toneMapping=THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure=.87;
renderer.outputColorSpace=THREE.SRGBColorSpace;
stage.prepend(renderer.domElement);
const camera=new THREE.PerspectiveCamera(27,1,.0005,.7);
const radiance=new Float32Array(512*256*4);
const strip=(d,w)=>Math.exp(-(d*d)/(w*w));
for(let y=0;y<256;y++)for(let x=0;x<512;x++){
 const lon=((x+.5)/512-.5)*2*Math.PI,lat=((y+.5)/256-.5)*Math.PI;
 const a=Math.cos(lat)*Math.cos(lon),b=Math.sin(lat),z=Math.cos(lat)*Math.sin(lon);
 const window=Math.max(0,z)*strip(a+.51*b-.32,.1)*5;
 const warm=Math.max(0,z)*strip(a-.47*b+.48,.19)*3.8;
 const fill=.135+.37*Math.max(0,b)+.15*Math.abs(z);
 radiance.set([fill+window*.95+warm*1.05,fill+window+warm*.92,fill+window*1.12+warm*.77,1],(y*512+x)*4);
}
const hdr=new THREE.DataTexture(radiance,512,256,THREE.RGBAFormat,THREE.FloatType);
hdr.mapping=THREE.EquirectangularReflectionMapping;hdr.needsUpdate=true;
const baker=new THREE.PMREMGenerator(renderer);
const env=baker.fromEquirectangular(hdr);hdr.dispose();baker.dispose();
const targets={card:[0,0,.097],crown:[-.009,.019,.032],bird:[.0145,.024,.0215]};
let mode='crown',paused=false,phase=.4,manual=null;
const scenes=[];
function draw(t=phase){
 const w=stage.clientWidth,h=stage.clientHeight, half=Math.floor(w/2);
 if(!w || !h || scenes.length!==2)return;
 renderer.setSize(w,h,false);renderer.setScissorTest(true);
 for(let side=0;side<2;side++){
  const {scene,figure}=scenes[side];const rectWidth=side?w-half:half;
  const [cx,cy,span]=targets[mode];const aspect=rectWidth/h;
  // Pivot about the photographed detail, as on a tiltable specimen mount.
  figure.children[0].position.set(-cx,-cy,0);
  figure.rotation.set(manual?.[1]??(.05+.12*Math.cos(t)),manual?.[0]??(.52*Math.sin(t)),.012);
  camera.aspect=aspect;
  const distance=(span/2)/Math.tan(THREE.MathUtils.degToRad(camera.fov/2))*(mode==='card'?Math.max(1,.71/aspect):1/Math.min(1.32,aspect));
  camera.position.set(0,0,distance);camera.lookAt(0,0,0);camera.updateProjectionMatrix();
  renderer.setScissor(side?half:0,0,rectWidth,h);renderer.setViewport(side?half:0,0,rectWidth,h);
  renderer.render(scene,camera);
 }
}
try{
 const loader=new GLTFLoader();
 const files=await Promise.all(['SQ-original.glb','SQ-relief.glb'].map(f=>loader.loadAsync(f)));
 for(const gltf of files){
  const scene=new THREE.Scene();scene.background=new THREE.Color(0x1a2227);scene.environment=env.texture;
  scene.environmentIntensity=.87;
  const key=new THREE.DirectionalLight(0xffedda,1.35);key.position.set(-.65,.4,.9);scene.add(key);
  const edge=new THREE.DirectionalLight(0xb3d7ff,1.2);edge.position.set(.8,.35,.65);scene.add(edge);
  const figure=new THREE.Group();figure.add(gltf.scene);scene.add(figure);
  scenes.push({scene,figure});
 }
 const surfaces=scenes.map(({figure})=>{
   let art;figure.traverse(o=>{if(o.isMesh && o.material.name==='art-SQ')art=o;});
   const inspection=art.geometry.clone();
   const pos=inspection.getAttribute('position');
   for(let i=0;i<pos.count;i++)pos.setZ(i,pos.getZ(i)*12);
   inspection.computeVertexNormals();inspection.computeBoundingSphere();
   return {art,geom:art.geometry,paint:art.material,inspection};
 });
 const porcelain=new THREE.MeshStandardMaterial({color:0x9eacaa,metalness:.45,roughness:.31});
 let expanded=false;
 function inspect(enabled){
   expanded=enabled;
   for(const {art,geom,paint,inspection} of surfaces){
     art.geometry=enabled?inspection:geom;
     art.material=enabled?porcelain:paint;
   }
   document.querySelector('#clay').setAttribute('aria-pressed',String(enabled));
   document.querySelector('.b').textContent=enabled?'右 · 素胚高度放大 12 倍':'右 · 人物与青鸟浮雕';
   document.querySelector('.a').textContent=enabled?'左 · 平面素胚':'左 · 原版壁画';
   draw();
 }
 document.querySelector('#clay').onclick=()=>inspect(!expanded);
 document.querySelector('#status').hidden=true;
 const playback=document.querySelector('#play');
 function playState(){playback.textContent=paused?'自动转动':'暂停转动';}
 playback.onclick=()=>{paused=!paused;manual=null;playState();draw();};
 for(const b of document.querySelectorAll('[data-mode]'))b.onclick=()=>{
  mode=b.dataset.mode;for(const x of document.querySelectorAll('[data-mode]'))x.setAttribute('aria-pressed',String(x===b));draw();
 };
 let drag;
 stage.onpointerdown=e=>{
  drag=[e.clientX,e.clientY,manual?.[0]??.52*Math.sin(phase),manual?.[1]??.05+.12*Math.cos(phase)];
  paused=true;playState();stage.setPointerCapture(e.pointerId);
 };
 stage.onpointermove=e=>{if(drag){manual=[drag[2]+(e.clientX-drag[0])*.009,drag[3]+(e.clientY-drag[1])*.008];draw();}};
 stage.onpointerup=stage.onpointercancel=()=>{drag=null};
 new ResizeObserver(()=>draw()).observe(stage);
 let prev=0;renderer.setAnimationLoop(ms=>{if(!paused){if(prev)phase+=Math.min(.10,(ms-prev)/1000)*.9;draw();}prev=ms;});
 window.proof={inspect,capture(modeId,t){mode=modeId;paused=true;manual=null;draw(t);return renderer.domElement.toDataURL('image/png').split(',')[1];}};
 draw();
}catch(error){document.querySelector('#status').textContent='样张载入失败 · '+error.message;throw error;}
