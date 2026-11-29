import * as T from 'three';

const views={
 overview:['全城鸟瞰',[579,-912,410],[0,9,69],42],
 eaves:['长廊檐瓦近观',[159.05,51.98,96.84],[157.94,53.82,96.48],38],
 paving:['廊内铺地近观',[158.85,54.85,80.0],[157.94,54.78,79.53],38],
 bank:['东镜池 · 灯影',[110,-143.4,81.15],[116,-152.8,79.45],38],
 bankWest:['西镜池 · 灯影',[-38,-143.4,81.15],[-32,-152.8,79.45],38],
 gallery:['擎云长廊 · 侧立面',[222,-122,86],[220,64,72],55],
 colonnade:['巨柱下仰望',[231,3,34],[200,66,76],64],
 walk:['高廊内平视',[164,66,86],[280,64,110],65],
 mirror:['双池水岸',[115,-154,84],[-15,-54,88],54],
 axis:['南天门中轴',[84,-522,126],[0,134,95],56],
 court:['朝会大殿',[70,-32,94],[0,72,104],53],
 summit:['北部上宫',[175,203,198],[0,349,155],53],
 islands:['悬阁离岛',[525,-352,181],[234,82,92],54]
};
const vec=([x,y,z])=>new T.Vector3(x,z,-y);
export class PalaceTour {
 constructor(viewer){
   this.v=viewer;
   const panel=document.createElement('section');panel.id='palace-tour';panel.className='insp-section building-tour';panel.hidden=true;
   const title=document.createElement('h3');title.textContent='云海天宫导览';
   const label=document.createElement('label');label.className='building-tour-row';label.textContent='游览位置';
   this.select=document.createElement('select');this.select.id='palace-view';this.select.setAttribute('aria-label','游览位置');
   for(const [key,[text]] of Object.entries(views))this.select.add(new Option(text,key));
   label.append(this.select);this.select.onchange=()=>this.view(this.select.value);
   const cloudLabel=document.createElement('label');this.cloud=document.createElement('input');this.cloud.type='checkbox';this.cloud.id='palace-mist';
   cloudLabel.append(this.cloud,document.createTextNode(' 显示云海'));this.cloud.onchange=()=>{if(this.mist)this.mist.visible=this.cloud.checked;};
   const links=document.createElement('div');links.style.cssText='display:flex;gap:.6rem;flex-wrap:wrap';
   for(const [key,text] of [['island-gallery','整条长廊'],['skywalk-bent','双柱排架'],['titan-pier','单根巨柱']]){
     const a=document.createElement('a');a.href='?asset=architecture.cloud_palace&part='+key;a.textContent=text;links.append(a);
   }
   this.structure=document.createElement('a');this.structure.textContent='无云构造立面';this.structure.target='_blank';this.structure.rel='noopener';links.append(this.structure);
   this.photos=document.createElement('details');const summ=document.createElement('summary');summ.textContent='模型摄影';this.photos.append(summ);
   this.photoGrid=document.createElement('div');this.photoGrid.style.cssText='display:grid;grid-template-columns:repeat(2,1fr);gap:.4rem';this.photos.append(this.photoGrid);
   this.photos.ontoggle=()=>{if(!this.config||!this.photos.open||this.photoGrid.children.length)return;
     for(const [key,[text]] of Object.entries(views)){
       const a=document.createElement('a');a.href=this.config.base+'/photos/'+key+'.jpg';a.target='_blank';a.rel='noopener';
       const img=document.createElement('img');img.src=a.href;img.alt=text;img.loading='lazy';img.style.width='100%';a.append(img,document.createTextNode(text));this.photoGrid.append(a);
     }
   };
   panel.append(title,label,cloudLabel,links,this.photos);document.querySelector('.insp-section').before(panel);this.panel=panel;
 }
 mount(config){
   const v=this.v;this.config=config;this.structure.href=config.base+'/photos/skywalk-structure.jpg';
   this.saved={fov:v.camera.fov,near:v.camera.near,far:v.camera.far,min:v.controls.minDistance,max:v.controls.maxDistance,grid:v._gridHelper?.visible,floor:v._shadowFloor?.visible,background:v.scene.background};
   this.root=v._currentModel;this.mist=this.root.getObjectByName('mist');this.cloud.checked=true;this.panel.hidden=false;
   if(v._gridHelper)v._gridHelper.visible=false;if(v._shadowFloor)v._shadowFloor.visible=false;
   this.mist?.traverse(o=>{if(o.isMesh){o.castShadow=false;o.receiveShadow=false;for(const m of [].concat(o.material))m.depthWrite=false;}});
   const token=this.generation=(this.generation||0)+1;
   new T.TextureLoader().load(config.base+'/realm-sky.jpg',texture=>{
     if(token!==this.generation){texture.dispose();return;}texture.colorSpace=T.SRGBColorSpace;texture.mapping=T.EquirectangularReflectionMapping;
     this.sky=texture;v.scene.background=texture;
   });
   this.skins=[];this.surfaces=[];this.root.updateMatrixWorld(true);
   this.root.traverse(o=>{
     if(/^bay-skin-/.test(o.name))this.skins.push(o);
     if(/^live-water-/.test(o.name))this.surfaces.push(o);
   });
   this.nearby=new T.Vector3();
   this.onMove=()=>this.updateCloseRange();
   v.controls.addEventListener('change',this.onMove);
   import(new URL(config.base+'/pool-water.js',document.baseURI).href).then(module=>{
     if(this.generation===token){this.waterModule=module;this.updateCloseRange();}
   }).catch(error=>console.error('镜池水面载入失败',error));
   const initial=new URL(location.href).searchParams.get('skyview');
   this.view(Object.hasOwn(views,initial)?initial:'overview');
 }
 updateCloseRange(){
   const v=this.v,eye=v.camera.position;
   let nearest=null,shortest=31;
   for(const skin of this.skins){
     skin.getWorldPosition(this.nearby);this.nearby.y+=10;
     const distance=eye.distanceTo(this.nearby);
     if(distance<shortest){nearest=skin;shortest=distance;}
   }
   if(nearest&&!this.high&&!this.highRequest){
     const generation=this.generation;
     this.highRequest=v.loader.loadAsync(this.config.base+'/detail/near-bay-skin.glb').then(g=>{
       if(generation!==this.generation){v._disposeObjectTree(g.scene);return;}
       this.high=g.scene;this.high.traverse(o=>{if(o.isMesh){o.castShadow=true;o.receiveShadow=true;}});
       this.high.matrixAutoUpdate=false;v.scene.add(this.high);this.updateCloseRange();
     }).catch(error=>console.error('长廊近景载入失败',error));
   }
   if(this.high){
     if(this.hiddenSkin)this.hiddenSkin.visible=true;
     this.hiddenSkin=nearest;this.high.visible=!!nearest;
     if(nearest){nearest.visible=false;this.high.matrix.copy(nearest.matrixWorld);this.high.matrixWorldNeedsUpdate=true;}
   }
   let pool=null,min=90;
   for(const surface of this.surfaces){
     surface.getWorldPosition(this.nearby);
     const dx=Math.max(0,Math.abs(eye.x-this.nearby.x)-46.25),dz=Math.max(0,Math.abs(eye.z-this.nearby.z)-54.75);
     const above=eye.y-this.nearby.y,distance=Math.hypot(dx,dz,above);
     if(above>0&&distance<min){pool=surface;min=distance;}
   }
   if(this.waterModule&&pool!==this.pool){
     this.water?.dispose();this.pool=pool;
     this.water=pool?this.waterModule.mountWater(v.scene,v.renderer,pool):null;
   }
 }
 view(key){
   this.select.value=key;const v=this.v,[,pos,aim,fov]=views[key],lo=key==='overview'||key==='islands';
   const target=vec(aim),eye=vec(pos);if(key==='overview'&&v.camera.aspect<.94)eye.sub(target).multiplyScalar(.94/Math.max(v.camera.aspect,.48)).add(target);
   v.camera.fov=fov;v.camera.near=.15;v.camera.far=7000;v.camera.updateProjectionMatrix();
   v.controls.minDistance=.25;v.controls.maxDistance=3400;v.camera.position.copy(eye);v.controls.target.copy(target);v.controls.update();
   v._updateShadowFrustum(target,lo?520:key==='walk'?68:175);
 }
 clear(){
   if(!this.saved)return;
   const v=this.v,s=this.saved;v.camera.fov=s.fov;v.camera.near=s.near;v.camera.far=s.far;v.camera.updateProjectionMatrix();v.controls.minDistance=s.min;v.controls.maxDistance=s.max;
   if(v._gridHelper)v._gridHelper.visible=s.grid;if(v._shadowFloor)v._shadowFloor.visible=s.floor;
   if(this.sky){if(v.scene.background===this.sky)v.scene.background=s.background;this.sky.dispose();this.sky=null;}
   v.controls.removeEventListener('change',this.onMove);
   this.water?.dispose();this.water=null;this.pool=null;this.waterModule=null;
   if(this.hiddenSkin)this.hiddenSkin.visible=true;this.hiddenSkin=null;
   if(this.high){this.high.removeFromParent();v._disposeObjectTree(this.high);}
   this.high=null;this.highRequest=null;this.skins=[];this.surfaces=[];
   this.generation++;this.panel.hidden=true;this.photos.open=false;this.photoGrid.replaceChildren();this.root=null;this.mist=null;this.config=null;this.saved=null;
 }
}
