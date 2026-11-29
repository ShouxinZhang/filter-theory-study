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
const targets={card:[0,0,.097],crown:[-.012,.022,.031],bird:[.0145,.024,.0215]};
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
 const files=await Promise.all(['SQ-original.glb','SQ-ssr.glb'].map(f=>loader.loadAsync(f)));
 for(const gltf of files){
  const scene=new THREE.Scene();scene.background=new THREE.Color(0x1a2227);scene.environment=env.texture;
  scene.environmentIntensity=.87;
  const key=new THREE.DirectionalLight(0xffedda,1.35);key.position.set(-.65,.4,.9);scene.add(key);
  const edge=new THREE.DirectionalLight(0xb3d7ff,1.2);edge.position.set(.8,.35,.65);scene.add(edge);
  const figure=new THREE.Group();figure.add(gltf.scene);scene.add(figure);
  scenes.push({scene,figure});
 }
 // Printed pigment and an embossed diffraction foil share a UV registration.
 for(const [side,{figure}] of scenes.entries()){
   figure.traverse(object=>{
     const paint=object.material;
     if(!object.isMesh || paint?.name!=='art-SQ')return;
     paint.toneMapped=false;
     const foil=side===1?paint.iridescenceMap:null;
     paint.customProgramCacheKey=()=>foil?'registered-diffraction-v1':'registered-print-v1';
     paint.onBeforeCompile=shader=>{
       let finish="";
       if(foil){
         shader.uniforms.spotFoil={value:foil};
         shader.vertexShader="varying vec3 vFoilHalf;\n"+shader.vertexShader;
         shader.vertexShader=shader.vertexShader.replace('#include <project_vertex>',`#include <project_vertex>
           vec3 halfDir=normalize(normalize(-mvPosition.xyz)+normalize(vec3(-.65,.4,.9)));
           vFoilHalf=vec3(dot(halfDir,normalize(modelViewMatrix[0].xyz)),dot(halfDir,normalize(modelViewMatrix[1].xyz)),dot(halfDir,normalize(modelViewMatrix[2].xyz)));`);
         shader.fragmentShader="varying vec3 vFoilHalf; uniform sampler2D spotFoil;\n"+shader.fragmentShader;
         finish=`
           vec2 coord=vMapUv.y>.5?1.-vMapUv:vMapUv;
           vec2 stamp=texture2D(spotFoil,vMapUv).rg;
           // A local change of grating direction splits the reflection into metallic ribbons.
           float grating=coord.x*.82+coord.y*.93+.07*sin(coord.x*15.-coord.y*9.);
           float incidence=dot(normalize(vFoilHalf).xy,vec2(.95,.33));
           float travel=grating*1.25+incidence*1.52+stamp.g*.16;
           float lobe=pow(.5+.5*cos(6.2831853*(travel-.23)),3.8);
           float narrow=pow(.5+.5*cos(6.2831853*(travel-.23)),19.);
           vec3 spectral=.5+.5*cos(6.2831853*(travel*1.28+stamp.g*.27+vec3(.08,.75,.43)));
           spectral=pow(spectral,vec3(1.65));
           vec3 reflection=mix(vec3(.75,.53,.30),spectral*.94+.055,.84);
           float mask=smoothstep(.16,1.,stamp.r);
           float pigment=dot(diffuseColor.rgb,vec3(.25,.58,.17));
           float etching=.72+.28*smoothstep(.12,.8,pigment);
           float grooves=.9+.1*cos((coord.x*.85+coord.y*.36)*970.);
           reflection*=etching*grooves;
           outgoingLight=mix(outgoingLight, reflection*(.32+lobe*1.22)+vec3(1.,.92,.68)*narrow*.42, mask*(.12+.75*lobe));
         `;
       }
       // Match the original printed pigment outside the foil regions, under both comparison lights.
       shader.fragmentShader=shader.fragmentShader.replace('#include <opaque_fragment>',
         'outgoingLight=mix(diffuseColor.rgb,outgoingLight,.16);\n'+finish+'\n#include <opaque_fragment>');
     };
     paint.needsUpdate=true;
   });
 }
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
 window.proof={capture(modeId,t){mode=modeId;paused=true;manual=null;draw(t);return renderer.domElement.toDataURL('image/png').split(',')[1];}};
 draw();
}catch(error){document.querySelector('#status').textContent='样张载入失败 · '+error.message;throw error;}
