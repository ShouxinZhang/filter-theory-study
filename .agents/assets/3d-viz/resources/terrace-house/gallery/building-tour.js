import * as THREE from 'three';
import {MeshoptDecoder} from './meshopt_decoder.module.js';

const heights=[0,5.4,9.6,12.75,15.90,19.05,22.20,25.35,28.50,31.65];
const pos=([x,y,z],h=0)=>new THREE.Vector3(x,z+h,-y);
const cameras={
  street:[[39,-56,14],[0,0,15]],lobby:[[-7.6,-11.55,1.65],[3.2,-2.15,2.05]],
  salon:[[-10,-8.5,1.65],[-3,-3.4,1.38]],garden:[[-17.7,-6.98,1.64],[-7.2,-10.77,2.09]],
  pergola:[[15.10,-10.50,1.69],[-5,-8.0,1.53]],stairs:[[-14.50,3.79,1.66],[-14.81,6.39,2.34]],
  lift:[[-3,1.4,1.6],[-.35,5.05,1.52]],homeA:[[8.05,8.16,1.54],[13.65,11.28,1.13]],
  homeB:[[8.10,.02,1.54],[13.10,-3.35,1.0]],bed:[[3.30,8.56,1.50],[1.55,11.4,.95]],
  kitchen:[[8.9,8.65,1.45],[11.09,5.50,1.12]],bath:[[4.54,6.88,1.53],[3.86,5.37,1.02]],
  bedB:[[3.3,-.56,1.50],[1.55,-3.40,.95]],kitchenB:[[12.48,.25,1.53],[10.60,2.57,1.09]],bathB:[[4.08,1.06,1.59],[4.74,2.64,1.14]]
};
const unitViews=[['homeA','北户客餐厅'],['homeB','南户客餐厅'],['bed','北户卧室'],['kitchen','北户厨房'],['bath','北户卫浴'],['bedB','南户卧室'],['kitchenB','南户厨房'],['bathB','南户卫浴']];
function choices(select,entries){
 select.replaceChildren(...entries.map(([val,label])=>new Option(label,val)));
}
function button(text,action){const el=document.createElement('button');el.type='button';el.textContent=text;el.className='tb-btn';el.onclick=action;return el;}
export class BuildingTour{
 constructor(viewer){
   this.v=viewer;viewer.loader.setMeshoptDecoder(MeshoptDecoder);
   this.generation=0;this.viewRequest=0;this.raf=0;
   const el=document.createElement('section');this.panel=el;el.hidden=true;el.className='insp-section building-tour';
   const title=document.createElement('div');title.className='insp-sec-title';title.textContent='楼内导览';el.append(title);
   const line=(caption,id)=>{
     const l=document.createElement('label');l.className='building-tour-row';l.append(caption);
     const s=document.createElement('select');s.id=id;l.append(s);el.append(l);return s;
   };
   this.floor=line('楼层','tower-floor');this.view=line('视角','tower-view');this.wing=line('住宅位置','tower-wing');
   choices(this.wing,[['1','东侧'],['-1','西侧镜像户']]);
   this.dest=line('电梯目的层','tower-destination');
   this.rideButton=button('乘坐电梯',()=>this.ride());this.rideButton.id='tower-ride';
   this.homeButton=button('返回整楼',()=>this.select(0));this.homeButton.id='tower-home';
   const buttons=document.createElement('div');buttons.className='building-actions';buttons.append(this.rideButton,this.homeButton);
   this.status=document.createElement('small');this.status.setAttribute('role','status');el.append(buttons,this.status);
   document.querySelector('.insp-section').before(el);
   choices(this.floor,[[0,'整栋建筑'],...heights.map((_,i)=>[i+1,i===0?'1F · 售楼大厅':i===1?'2F · 空中花园':(i+1)+'F · 公寓'])]);
   choices(this.dest,heights.map((_,i)=>[i+1,(i+1)+'F']));this.dest.value='2';
   this.floor.onchange=()=>this.select(+this.floor.value);
   this.view.onchange=()=>this.select(+this.floor.value,this.view.value);
   this.wing.onchange=()=>this.select(+this.floor.value,this.view.value);
 }
 clear(){
   if(this.sky){if(this.v.scene.background===this.sky)this.v.scene.background=new THREE.Color(0);this.sky.dispose();this.sky=null;}
   if(this.site){this.site.removeFromParent();this.v._disposeObjectTree(this.site);this.site=null;}
   if(this.config){this.v.camera.fov=this.defaultFov;this.v.camera.near=this.defaultNear;this.v.camera.updateProjectionMatrix();this.v.controls.minDistance=this.defaultMin;if(this.v._gridHelper)this.v._gridHelper.visible=true;}
   this.generation++;this.viewRequest++;cancelAnimationFrame(this.raf);this.riding=false;
   if(this.detail){this.detail.removeFromParent();this.detail.clear();}
   if(this.lightGroup)this.lightGroup.removeFromParent();
   if(this.cache)for(const promise of this.cache.values())promise.then(o=>this.v._disposeObjectTree(o)).catch(()=>{});
   this.cache=new Map();this.panel.hidden=true;this.config=null;
 }
 mount(config){
   this.config=config;
   const generation=this.generation;
   new THREE.TextureLoader().load(config.sky,texture=>{
     if(this.generation!==generation){texture.dispose();return;}
     texture.colorSpace=THREE.SRGBColorSpace;texture.mapping=THREE.EquirectangularReflectionMapping;
     this.sky=texture;this.v.scene.background=texture;
   });
   this.siteReady=this.v.loader.loadAsync(config.site).then(g=>{
     if(this.generation!==generation){this.v._disposeObjectTree(g.scene);return;}
     this.site=g.scene;
     this.site.traverse(o=>{if(o.isMesh){o.receiveShadow=true;o.castShadow=false;}});
     this.v.scene.add(this.site);
   }).catch(()=>{});
   this.root=this.v._currentModel;this.panel.hidden=false;this.current=1;
   this.detail=new THREE.Group();this.detail.name='Interior view';this.v.scene.add(this.detail);
   this.lightGroup=new THREE.Group();this.v.scene.add(this.lightGroup);
   this.fixed=new Map();for(const o of this.root.children)this.fixed.set(o.name,o.position.clone());
   this.defaultMin=this.v.controls.minDistance;
   this.defaultNear=this.v.camera.near;
   this.defaultFov=this.v.camera.fov;
   this.select(0);
 }
 setView(eye,at,h,fov=61,reflection=1){
   const v=this.v;v.controls.minDistance=.06;v.camera.near=.035;v.camera.fov=fov;v.camera.updateProjectionMatrix();
   const e=pos(eye,h),t=pos(at,h);e.x*=reflection;t.x*=reflection;
   v.camera.position.copy(e);v.controls.target.copy(t);v.controls.update();
 }
 moveCabin(z,open,station){
   for(const o of this.root.children){
     if(o.name.startsWith('Car1_')){
       const p=this.fixed.get(o.name);o.position.copy(p);o.position.y+=z;
       if(o.name.endsWith('DoorL'))o.position.x-=.72*open;
       if(o.name.endsWith('DoorR'))o.position.x+=.72*open;
     }
     const match=o.name.match(/^F(\d\d)_Lift1_Door([LR])$/);
     if(match){o.position.copy(this.fixed.get(o.name));if(+match[1]===station)o.position.x+=(match[2]==='L'?-.72:.72)*open;}
   }
 }
 filter(floor,kind){
   const interior=!['plan','whole','street'].includes(kind);
   for(const o of this.root.children){
     const name=o.name,m=name.match(/^F(\d\d)_/); const n=m?+m[1]:0;
     let visible=true;
     if(floor){
       if(name.startsWith('Roof'))visible=interior && floor===10;
       else if(n)visible=n<=floor || (interior && n===floor+1 && name.endsWith('_Structure'));
       if(n===floor&&name.includes('_Proxy_'))visible=false;
       if(floor===1&&name.includes('_ProxyLobby_'))visible=false;
       if(floor===2&&name.includes('GardenPreview'))visible=false;
       if(floor===1 && kind==='plan' && name.includes('ArrivalCanopy'))visible=false;
     }
     o.visible=visible;
   }
   if(this.v._gridHelper)this.v._gridHelper.visible=false;
   if(this.sky)this.v.scene.background=this.sky;
 }
 pack(name){
   if(!this.cache.has(name)){
     const p=this.v.loader.loadAsync(this.config.packs[name]).then(g=>{
       g.scene.traverse(o=>{if(o.isMesh){o.castShadow=true;o.receiveShadow=true;}});return g.scene;
     }).catch(e=>{if(this.cache.get(name)===p)this.cache.delete(name);throw e;});
     this.cache.set(name,p);
   }return this.cache.get(name);
 }
 lights(floor,kind){
   this.lightGroup.clear();
   if(!floor||['plan','garden','pergola'].includes(kind))return;
   const points=floor===1?[[0,-3,4.6],[7,-2,4.3],[-8,-5,4.3],[-1.2,6.3,2.19]]:floor===2?[[0,3,3.6]]:[[11,9,2.68],[11,-1.1,2.68],[-11,9,2.68],[-11,-1.1,2.68],[1.9,11,2.6],[0,4,2.64]];
   for(const p of points){const l=new THREE.PointLight(0xffe6c7,floor===1?58:23,floor===1?17:10,2);l.position.copy(pos(p,heights[floor-1]));this.lightGroup.add(l);}
 }
 async select(floor,kind){
   if(!this.config)return;
   const rev=++this.viewRequest;cancelAnimationFrame(this.raf);this.riding=false;
   this.rideButton.disabled=false;this.floor.value=String(floor);
   let list=floor===0?[['whole','整楼鸟瞰'],['street','街边立面']]:floor===1?[['lobby','入口与沙盘'],['salon','洽谈区'],['plan','剖面俯视']]:floor===2?[['garden','花园步道'],['pergola','露台坐席'],['plan','剖面俯视']]:[['plan','本层俯视'],...unitViews];
   if(floor)list.push(['lift','候梯厅'],['stairs','西侧楼梯']);
   if(floor&&floor<10)list.push(['walk','沿楼梯上行一层']);
   choices(this.view,list);kind=kind||list[0][0];this.view.value=kind;
   this.wing.parentElement.hidden=!unitViews.some(([v])=>v===kind);
   this.filter(floor,kind);this.detail.clear();this.lights(floor,kind);
   const h=floor?heights[floor-1]:0, v=this.v;
   if(kind==='walk'){this.walk(floor);return;}
   if(kind==='whole'){
     v.controls.minDistance=this.defaultMin;v.camera.near=this.defaultNear;v.camera.fov=this.defaultFov;v.camera.updateProjectionMatrix();v.resetView();
   }else if(kind==='plan'){
     this.setView([0,-12,39],[0,2.6,0],h,53);
   }else{
     this.setView(...cameras[kind],h,kind==='street'?47:65,unitViews.some(([a])=>a===kind)?+this.wing.value:1);
   }
   if(floor)this.current=floor;
   this.moveCabin(heights[this.current-1],1,this.current);
   this.status.textContent='';
   if(!floor)return;
   this.status.textContent='正在载入本层细节…';
   try{
     const assets=await Promise.all((floor===1?['lobby']:floor===2?['garden']:['home-a','home-b']).map(k=>this.pack(k)));
     if(this.viewRequest!==rev)return;
     for(const [i,asset] of assets.entries())for(const sign of floor>=3?[1,-1]:[1]){
       const o=asset.clone(true);o.name=floor>=3?'F'+String(floor).padStart(2,'0')+'_'+(i?'B':'A')+'_'+(sign===1?'E':'W'):'Public';
       o.scale.x*=sign;o.position.y+=h;this.detail.add(o);
     }
     this.status.textContent=floor+'F · '+this.view.selectedOptions[0].textContent;
   }catch(err){if(this.viewRequest===rev)this.status.textContent='本层载入失败，重新选择楼层可重试';}
 }
 walk(floor){
   const z=heights[floor-1],rise=heights[floor]-z,count=floor===1?4:2;
   this.filter(0,'whole');this.current=floor;this.riding=true;this.rideButton.disabled=true;
   const points=[[-15.19,3.78,z+1.55],[-15.19,4.54,z+1.55]];
   for(let f=0;f<count;f++){
     const out=f%2===0,x=out?-15.19:-13.81,y=out?7.05:4.54,h=z+1.55+rise*(f+1)/count;
     points.push([x,y,h],[x,y+(out?.40:-.40),h]);
     if(f+1<count)points.push([out?-13.81:-15.19,y+(out?.40:-.40),h],[out?-13.81:-15.19,y,h]);
   }
   points.push([-13.54,3.94,z+rise+1.55],[-12.65,3.94,z+rise+1.55]);
   const curve=new THREE.CatmullRomCurve3(points.map(p=>pos(p)),false,'centripetal'),len=curve.getLength();
   const start=performance.now();this.status.textContent=floor+'F → '+(floor+1)+'F · 西侧楼梯';
   const tick=now=>{
     if(!this.riding)return;
     const t=Math.max(0,Math.min(1,(now-start)/(len*620)));
     if(t===1){this.select(floor+1,'stairs');return;}
     const eye=curve.getPointAt(t),next=curve.getPointAt(Math.min(1,t+.035));
     const v=this.v;v.camera.near=.035;v.camera.fov=72;v.camera.updateProjectionMatrix();v.controls.minDistance=.02;
     v.camera.position.copy(eye);v.controls.target.copy(next);v.controls.update();
     this.raf=requestAnimationFrame(tick);
   };tick(start);
 }
 ride(){
   if(!this.config||this.riding)return;
   const arrival=+this.dest.value, departure=this.current;
   if(arrival===departure){this.select(arrival,'lift');return;}
   this.viewRequest++;this.riding=true;this.rideButton.disabled=true;
   this.detail.clear();this.lightGroup.clear();this.filter(0,'whole');
   const sceneLight=new THREE.PointLight(0xffe9c4,9,4,2);this.lightGroup.add(sceneLight);
   const a=heights[departure-1],b=heights[arrival-1],travel=1000+Math.abs(a-b)*110,t0=performance.now();
   const camera=z=>{this.setView([-1.20,7.00,1.60],[-1.20,4.55,1.42],z,74);sceneLight.position.copy(pos([-1.25,6.15,2.2],z));};
   const tick=now=>{
     if(!this.riding)return;
     const t=Math.max(0,now-t0);
     let z=a,open=0,station=0;
     if(t<800){open=1-t/800;station=departure;}
     else if(t<800+travel){const u=(t-800)/travel;z=a+(b-a)*(u*u*(3-2*u));}
     else{z=b;station=arrival;open=Math.min(1,(t-800-travel)/800);}
     this.moveCabin(z,open,station);camera(z);
     const nearest=heights.reduce((best,h,i)=>Math.abs(h-z)<Math.abs(heights[best]-z)?i:best,0);
     this.status.textContent='轿厢 '+(nearest+1)+'F → '+arrival+'F';
     if(t>=2000+travel){this.current=arrival;this.select(arrival,'lift');return;}
     this.raf=requestAnimationFrame(tick);
   };tick(performance.now());
 }
}
