import * as T from 'three';
import {createCoreFX} from './core-fx.js';
import {sampleOrbit} from './orbit-state.js';
import {installEarthMaterials} from './earth-materials.js';

const R_EARTH=6371, R_MOON=1737.4, DIST=384400;
const stationMode=mode=>['station','barrel','core','front'].includes(mode);
const modes={station:'整星近景',barrel:'炮管侧视',core:'能量核心近景',front:'护片正视',actual:'地月同比例',diagram:'地月示意',earth:'地球',moon:'月球',tycho:'第谷坑'};
const labels={station:'整星近景 · 米制',barrel:'炮管侧视 · 米制',core:'能量核心 · 近景',front:'护片 · 轴向正视',actual:'平均圆轨道 · 同比例',diagram:'示意 · 间距压缩、天体放大',earth:'地球 · 近景',moon:'月球 · 近景',tycho:'第谷坑 · 地形近景'};
const vec=(x=0,y=0,z=0)=>new T.Vector3(x,y,z);
function circle(color){
  const pts=[];
  for(let i=0;i<240;i++){const a=2*Math.PI*i/240;pts.push(vec(Math.cos(a),0,-Math.sin(a)));}
  return new T.LineLoop(new T.BufferGeometry().setFromPoints(pts),new T.LineBasicMaterial({color,transparent:true,opacity:.66}));
}
function starField(){
  let seed=321913;
  const rand=()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/4294967296;};
  const geom=new T.BufferGeometry(), xyz=[], colors=[];
  for(let i=0;i<2100;i++){
    const y=rand()*2-1,a=rand()*Math.PI*2,r=Math.sqrt(1-y*y);
    xyz.push(r*Math.cos(a),y,r*Math.sin(a));
    const l=.17+.65*rand()**4;colors.push(l*(.85+rand()*.15),l,l*(.92+rand()*.18));
  }
  geom.setAttribute('position',new T.Float32BufferAttribute(xyz,3));geom.setAttribute('color',new T.Float32BufferAttribute(colors,3));
  return new T.Points(geom,new T.PointsMaterial({size:1.4,vertexColors:true,sizeAttenuation:false,depthWrite:false,toneMapped:false}));
}
function buildPanel(){
  const panel=document.createElement('section');panel.className='insp-section ji-panel';panel.hidden=true;
  panel.innerHTML=`<div class="insp-sec-title">地月展陈</div>
    <label>视角<select id="ji-mode"></select></label>
    <button class="tb-btn" id="ji-pulse" type="button">播放射击流光</button>
    <label>时间倍率<select id="ji-speed"><option value=".015">慢速 · 0.015 天/秒</option><option value=".25">0.25 天/秒</option><option value="1">1 天/秒</option></select></label>
    <label>演示日 <output id="ji-date">0.00</output><input id="ji-time" type="range" min="0" max="27.322" value="0" step=".001"></label>
    <div class="ji-actions"><button class="tb-btn" id="ji-play" type="button">暂停天文时钟</button><button class="tb-btn" id="ji-reset" type="button">复位</button></div>
    <small id="ji-status" role="status"></small>`;
  const mode=panel.querySelector('#ji-mode');for(const [key,label] of Object.entries(modes))mode.add(new Option(label,key));
  document.querySelector('.insp-section').before(panel);return panel;
}
// Local frame of the measured Tycho height field. Its GLB axes are east, up, south.
const latitude=T.MathUtils.degToRad(-43.3),longitude=T.MathUtils.degToRad(348.5);
const cos=Math.cos,sin=Math.sin;
const east=vec(sin(longitude),0,cos(longitude));
const up=vec(-cos(latitude)*cos(longitude),sin(latitude),cos(latitude)*sin(longitude));
const north=vec(sin(latitude)*cos(longitude),cos(latitude),-sin(latitude)*sin(longitude));
const northPole=vec(0,1,0);
export class OrbitalScene{
  constructor(viewer){
    this.v=viewer;this.panel=buildPanel();
    const el=id=>this.panel.querySelector('#ji-'+id);
    this.modeSelect=el('mode');this.speed=el('speed');this.time=el('time');this.date=el('date');this.status=el('status');this.play=el('play');
    this.pulseButton=el('pulse');
    this.pulseButton.onclick=()=>{
      if(!this.pulseAction)return;
      if(!stationMode(this.mode))this.select('barrel');
      this.pulseAction.reset().setLoop(T.LoopOnce,1).play();
    };
    this.modeSelect.onchange=()=>this.select(this.modeSelect.value);
    this.time.oninput=()=>{this.days=Number(this.time.value);this.update();};
    this.play.onclick=()=>{if(!this.running && this.days>=27.322)this.days=0;this.running=!this.running;this.updatePlay();};
    el('reset').onclick=()=>{this.days=0;this.speed.value='.015';this.running=true;this.pulseAction?.stop();this.cameras.clear();this.frame(this.mode);this.updatePlay();this.update();};
    this.marker=document.createElement('button');this.marker.type='button';this.marker.textContent='霁环 ↗';this.marker.className='ji-marker';this.marker.hidden=true;
    viewer.container.parentElement.append(this.marker);this.marker.onclick=()=>this.select('station');
    this.planetButtons={};
    for(const [key,label] of [['earth','地球'],['moon','月球']]){
      const button=document.createElement('button');button.type='button';button.textContent=label;
      button.className='ji-marker ji-'+key;button.hidden=true;button.onclick=()=>this.select(key);
      viewer.container.parentElement.append(button);this.planetButtons[key]=button;
    }
    this.rev=0;this.sun=vec();this.satDir=vec();this.projected=vec();this.incident=vec();this.ray=vec();this.closest=vec();
    this.dialog=document.querySelector('#composition-dialog');
  }
  updatePlay(){this.play.textContent=this.running?'暂停天文时钟':'继续天文时钟';}
  async mount(config){
    this.clear();const rev=this.rev,v=this.v;
    this.config=config;this.days=0;this.running=true;this.cameras=new Map();this.cache=new Map();
    document.body.classList.add('ji-active');
    v.camera.aspect=Math.max(1,v.container.clientWidth)/Math.max(1,v.container.clientHeight);
    this.panel.hidden=false;this.mode=null;this.modeSelect.value='station';this.speed.value='.015';this.updatePlay();
    this.original={fov:v.camera.fov,shadow:v._shadowFloor.visible,grid:v._gridHelper.visible,background:v.scene.background,
      shadowEnabled:v.keyLight.castShadow,far:v.camera.far,near:v.camera.near,env:v.scene.environmentIntensity};
    this.group=new T.Group();v.scene.add(this.group);this.star=starField();this.group.add(this.star);
    this.orbit=circle(0x718caa);this.group.add(this.orbit);
    this.dot=new T.Mesh(new T.SphereGeometry(1,12,8),new T.MeshBasicMaterial({color:0xffcf83}));this.group.add(this.dot);
    this.station=v._currentModel;this.coreTime=0;this.coreFX=createCoreFX(this.station);this.radius=v._modelSphere.radius;this.center=v._modelSphere.center.clone();
    v.keyLight.castShadow=false;v._gridHelper.visible=false;v._shadowFloor.visible=false;
    v.scene.background=new T.Color(0x060a13);v.scene.environmentIntensity=.52;
    const pulseClip=v._clips.find(clip=>clip.name==='HaloPulse');
    this.pulseAction=pulseClip?v._mixer.clipAction(pulseClip):null;
    // Sample three positions on the actual rotating strip to light the glass below it.
    this.pulseStrip=this.station.getObjectByName('halo-pulse');
    this.reflections=[];
    const sampled=new Set();
    this.pulseStrip?.traverse(mesh=>{
      if(!mesh.isMesh||!['Halo enamel 05','Halo enamel 23','Halo enamel 37'].includes(mesh.material?.name))return;
      if(sampled.has(mesh.material))return;
      sampled.add(mesh.material);
      mesh.geometry.computeBoundingSphere();
      const light=new T.PointLight(mesh.material.emissive,0,4,2);
      this.group.add(light);
      this.reflections.push({mesh,light,center:mesh.geometry.boundingSphere.center.clone()});
    });
    this.pulseButton.disabled=!this.pulseAction;
    const wingIndex=v._clips.findIndex(clip=>clip.name==='WingDeployment');
    if(wingIndex>=0 && v._activeAction?.getClip()!==v._clips[wingIndex])v.playAnimation(wingIndex);
    const idleClip=v._clips.find(clip=>clip.name==='CoreIdle');
    this.idleAction=idleClip?v._mixer.clipAction(idleClip):null;
    this.idleAction?.play();
    const requested=new URLSearchParams(location.search).get('scene');
    this.last=performance.now();this.select(stationMode(requested)?requested:'station');
    const tick=now=>{
      if(rev!==this.rev)return;
      const dt=Math.min(.1,Math.max(0,(now-this.last)/1000));this.last=now;
      const modal=this.dialog.open;
      if(v._activeAction && (modal || this.wasModal))v._activeAction.paused=modal || v._paused || !v._animPlaying;
      if(this.pulseAction && this.pulseAction!==v._activeAction)this.pulseAction.paused=modal;
      if(this.idleAction&&this.idleAction!==v._activeAction){
        if(!this.idleAction.isScheduled())this.idleAction.play();
        this.idleAction.paused=modal||!stationMode(this.mode);
      }
      this.wasModal=modal;
      if(!modal&&!v.isPaused()&&stationMode(this.mode))this.coreTime+=dt;
      if(!modal&&this.running&&!v.isPaused()){
        this.days=Math.min(27.322,this.days+dt*Number(this.speed.value));
        if(this.days===27.322){this.running=false;this.updatePlay();}
      }
      this.update();this.raf=requestAnimationFrame(tick);
    };this.raf=requestAnimationFrame(tick);
  }
  load(key){
    if(this.cache.has(key))return this.cache.get(key);
    const rev=this.rev;
    const request=this.v.loader.loadAsync(this.config[key]).then(async gltf=>{
      const obj=gltf.scene;
      if(rev!==this.rev){this.v._disposeObjectTree(obj);return;}
      if(key==='earth'||key==='earthHigh')obj.userData.sunUpdate=await installEarthMaterials(obj);
      if(rev!==this.rev){this.v._disposeObjectTree(obj);return;}
      obj.traverse(child=>{if(child.isMesh){child.castShadow=key==='tycho';child.receiveShadow=key==='tycho';}});
      obj.visible=false;this.group.add(obj);this[key]=obj;this.update();
      return obj;
    }).catch(error=>{
      if(rev===this.rev){this.cache.delete(key);this.status.textContent='资源读取失败 · '+key+' · '+error.message;}
    });
    this.cache.set(key,request);return request;
  }
  frame(mode){
    const v=this.v,r=this.radius;
    const poses={core:[1.65,.68,4.7],front:[9.8,0,0],barrel:[2.4,1.00,9.65],station:[r*.95,r*.78,r*2.12],actual:[27,111,107],diagram:[5.8,24,24],earth:[2.12,.62,-1.93],moon:[-2.28,.52,-1.48],tycho:[.17,2.36,2.27]};
    const pose=vec(...poses[mode]),target=mode==='station'?this.center:mode==='barrel'?vec(4.55,0,0):mode==='core'?vec(3.16,0,0):mode==='front'?vec(5.2,0,0):vec();
    if(['front','core','barrel'].includes(mode))pose.multiplyScalar(Math.max(1,1.20/v.camera.aspect));
    if(mode==='actual'||mode==='diagram')pose.multiplyScalar(Math.max(1,1.50/v.camera.aspect));
    if(mode==='station')pose.multiplyScalar(Math.max(1,1.22/v.camera.aspect));
    if(mode==='moon'||mode==='earth')pose.multiplyScalar(Math.max(1.12,1.1/v.camera.aspect));
    v.controls.target.copy(target);v.camera.position.copy(target).add(pose);
    v.camera.fov=stationMode(mode)?37:42;
    v.camera.near=stationMode(mode)?.04:.001;v.camera.far=stationMode(mode)?r*10000:1500;
    v.controls.minDistance=mode==='station'?r*.25:mode==='actual'?8:.2;
    v.controls.maxDistance=Math.max(pose.length()*1.5,mode==='station'?r*12:mode==='actual'?300:mode==='diagram'?80:9);
    v._frameHomePos.copy(v.camera.position);v._frameHomeTarget.copy(v.controls.target);
    v.camera.updateProjectionMatrix();v.controls.update();
    const saved=this.cameras.get(mode);
    if(saved){v.camera.position.copy(saved.eye);v.controls.target.copy(saved.target);v.controls.update();}
  }
  select(mode){
    if(!this.config||!Object.hasOwn(modes,mode))return;
    if(this.mode!==null)this.cameras.set(this.mode,{eye:this.v.camera.position.clone(),target:this.v.controls.target.clone()});
    if(!stationMode(mode))this.pulseAction?.stop();
    this.mode=mode;
    this.v.keyLight.castShadow=mode==='tycho';
    if(mode==='tycho'){
      const shadow=this.v.keyLight.shadow.camera;
      Object.assign(shadow,{left:-1.6,right:1.6,bottom:-1.6,top:1.6,near:35,far:45});shadow.updateProjectionMatrix();
    }
    this.v.scene.environmentIntensity=mode==='station'?.55:stationMode(mode)?.75:.035;
    this.modeSelect.value=mode;this.status.textContent=labels[mode];this.frame(mode);this.update();
    if(mode==='earth')this.load('earthHigh');
    if(mode!=='tycho')this.load('earth');
    if(['actual','diagram','moon'].includes(mode))this.load('moon');
    if(mode==='tycho')this.load('tycho');
  }
  update(){
    if(!this.config)return;
    const v=this.v,m=this.mode,state=sampleOrbit(this.days),nearStation=stationMode(m),overview=m==='actual'||m==='diagram';
    const displayingPulse=this.pulseAction?.enabled&&this.pulseAction.isScheduled();
    this.coreFX?.update(this.coreTime,displayingPulse?this.pulseAction.time:-1);
    this.sun.fromArray(state.sun).normalize();this.incident.copy(this.sun);
    if(m==='tycho'){
      this.ray.copy(this.sun).applyAxisAngle(northPole,-state.moonAngle);
      this.incident.set(this.ray.dot(east),this.ray.dot(up),-this.ray.dot(north));
    }
    v.keyLight.target.position.set(0,0,0);v.keyLight.target.updateMatrixWorld();
    v.keyLight.position.copy(this.incident).multiplyScalar(40);v.keyLight.intensity=m==='tycho'?3.4:2.35;
    v.hemiLight.intensity=nearStation?.27:.045;v.fillLight.intensity=nearStation?.16:.022;v.rimLight.intensity=nearStation?.28:.009;
    if(this.reflections.length){
      const lift=T.MathUtils.clamp((this.pulseStrip.scale.y-.982)/.018,0,1);
      for(const {light,mesh,center} of this.reflections){
        light.intensity=nearStation?1.65*lift:0;
        if(light.intensity>0)mesh.localToWorld(light.position.copy(center));
      }
    }
    const phase=this.days*Math.PI*2/3.7;
    this.satDir.set(.15*Math.cos(phase)+.98*Math.sin(phase),.88*Math.cos(phase),-.46*Math.cos(phase)+.25*Math.sin(phase)).normalize();
    this.orbit.visible=this.dot.visible=overview;this.station.visible=nearStation;
    this.star.position.copy(v.camera.position);this.star.scale.setScalar(nearStation?this.radius*8500:1200);
    const er=m==='actual'?1:m==='diagram'?1.8:nearStation?this.radius*90:1;
    const axis=m==='actual'?DIST/R_EARTH:13;
    for(const obj of [this.earth,this.earthHigh,this.moon,this.tycho])if(obj)obj.visible=false;
    const earth=m==='earth'&&this.earthHigh?this.earthHigh:this.earth;
    if(earth&&m!=='moon'&&m!=='tycho'){
      earth.visible=true;earth.scale.setScalar(er);earth.position.set(0,0,0);
      if(nearStation)earth.position.copy(this.satDir).multiplyScalar(-er*1.55);
      earth.rotation.y=state.earthAngle;earth.userData.sunUpdate?.(this.sun);
    }
    if(this.moon&&(overview||m==='moon')){
      this.moon.visible=true;this.moon.scale.setScalar(m==='moon'?1:m==='diagram'?.62:R_MOON/R_EARTH);
      this.moon.position.fromArray(state.moon).multiplyScalar(overview?axis/DIST:0);
      this.moon.rotation.y=state.moonAngle;
    }
    if(m==='tycho'&&this.tycho){this.tycho.visible=true;}
    this.orbit.scale.setScalar(axis);
    for(const [key,btn] of Object.entries(this.planetButtons)){
      const obj=key==='earth'?earth:this.moon;btn.hidden=!overview||!obj;
      if(overview&&obj){
        this.projected.copy(obj.position).project(v.camera);
        btn.hidden=Math.abs(this.projected.x)>1||Math.abs(this.projected.y)>1||Math.abs(this.projected.z)>1;
        btn.style.left=(50+50*this.projected.x)+'%';btn.style.top=(50-50*this.projected.y)+'%';
      }
    }
    if(overview){
      this.dot.position.copy(this.satDir).multiplyScalar(m==='actual'?1.55:2.95);this.dot.scale.setScalar(m==='actual'?.13:.10);
      this.projected.copy(this.dot.position).project(v.camera);
      const earthOccludes=this.ray.copy(this.dot.position).sub(v.camera.position);
      const t=-v.camera.position.dot(earthOccludes)/earthOccludes.lengthSq();
      const blocked=t>0&&t<1&&this.closest.copy(v.camera.position).addScaledVector(earthOccludes,t).length()<er;
      this.marker.hidden=blocked||Math.abs(this.projected.x)>1||Math.abs(this.projected.y)>1||Math.abs(this.projected.z)>1;
      this.marker.style.left=(50+50*this.projected.x)+'%';this.marker.style.top=(50-50*this.projected.y)+'%';
    }else this.marker.hidden=true;
    const day=this.days.toFixed(2);
    if(this.date.textContent!==day){this.date.textContent=day;if(document.activeElement!==this.time)this.time.value=this.days;}
    const badge=document.getElementById('vp-scale-badge');if(badge.textContent!==labels[m])badge.textContent=labels[m];
  }
  clear(){
    this.rev++;cancelAnimationFrame(this.raf);if(!this.config)return;
    document.body.classList.remove('ji-active');
    const v=this.v,o=this.original;
    this.idleAction?.stop();this.idleAction=null;
    this.coreFX?.dispose();this.coreFX=null;
    this.pulseAction?.stop();this.pulseAction=null;this.pulseStrip=null;this.reflections=[];
    v.scene.remove(this.group);v._disposeObjectTree(this.group);
    v.camera.fov=o.fov;v.camera.near=o.near;v.camera.far=o.far;v.camera.updateProjectionMatrix();
    v._shadowFloor.visible=o.shadow;if(v._gridHelper)v._gridHelper.visible=o.grid;
    v.keyLight.castShadow=o.shadowEnabled;v.setLightingPreset(v._lightingPreset);this.station.visible=true;
    for(const button of Object.values(this.planetButtons))button.hidden=true;
    this.panel.hidden=this.marker.hidden=true;this.config=null;this.wasModal=false;
    this.earth=this.earthHigh=this.moon=this.tycho=null;this.cache?.clear();
  }
}
