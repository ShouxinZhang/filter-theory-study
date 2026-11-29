import * as T from 'three';

const views = {
  hero: ['东南全景', [44,-142,28],[0,-4,13],44],
  south: ['南立面', [0,-135,14],[0,0,15],45],
  stone: ['御路与月台', [18,-66,8],[5,-27,9],50],
  timber: ['外檐斗栱', [11,-30,13],[6,-17,16.8],48],
  interior: ['宝座与座屏', [2.75,-1.95,12.05],[0,4.12,11.03],48],
  throne: ['宝座正面近观', [.05,.47,11.52],[0,3.82,10.93],36],
  caisson: ['仰看藻井', [1.5,1.4,13.8],[0,3.8,21],58],
  roof: ['上檐脊饰', [40,-29,29],[25,-11,26],46],
  section: ['木架剖视', [44,-75,52],[0,0,13],48]
};
const layers = {
  upper: ['上檐屋面', /^zone-roof-upper$/],
  lower: ['下檐屋面', /^zone-roof-lower$/],
  facade: ['南、东外檐', /^zone-(timber-(south|east)|finish-(upper|lower)-(south|east)|plaque-nameboard)$/],
  ceiling: ['天花、藻井', /^zone-in-(ceiling|caisson)$/],
  attic: ['上部木架', /^zone-(timber-(upper|attic)|finish-upper-.*)$/]
};
const vec=([x,y,z])=>new T.Vector3(x,z,-y);
export class TaiheTour {
  constructor(viewer){
    this.viewer=viewer;
    const p=document.createElement('section');p.className='insp-section building-tour';p.id='taihe-tour';p.hidden=true;
    const heading=document.createElement('h3');heading.textContent='太和殿导览';p.append(heading);
    const select=document.createElement('select');select.id='taihe-view';select.setAttribute('aria-label','太和殿视角');
    for(const [id,[label]] of Object.entries(views))select.add(new Option(label,id));
    this.select=select;p.append(select);select.onchange=()=>this.show(select.value);
    const controls=document.createElement('div');controls.style.cssText='display:flex;flex-wrap:wrap;gap:.25rem .6rem;margin-top:.5rem';
    this.checks={};
    for(const [id,[text]] of Object.entries(layers)){
      const label=document.createElement('label'),box=document.createElement('input');box.type='checkbox';box.checked=true;
      label.append(box,document.createTextNode(text));controls.append(label);this.checks[id]=box;box.onchange=()=>this.filter();
    }
    p.append(controls);document.querySelector('.insp-section').before(p);this.panel=p;
  }
  updateDetail(){
    if(!this.saved)return;
    const v=this.viewer,c=v.camera.position;
    const close=this.select.value==='roof'||(this.select.value!=='section'&&c.y>16&&Math.abs(c.x)<46&&Math.abs(c.z)<38);
    this.wantsDetail=close;
    if(close&&!this.detail&&!this.detailRequest){
      const epoch=this.epoch;
      this.detailRequest=v.loader.loadAsync(this.config.roofDetail).then(g=>{
        if(this.epoch!==epoch){v._disposeObjectTree(g.scene);return;}
        this.detail=g.scene;this.detail.traverse(o=>{if(o.isMesh){o.castShadow=true;o.receiveShadow=true;}});
        v.scene.add(this.detail);this.updateDetail();
      }).catch(()=>{if(this.epoch===epoch)this.detailRequest=null;});
    }
    const near=!!this.detail&&close;
    if(this.detail){this.detail.visible=near;this.detail.traverse(o=>{
      for(const id of ['lower','upper'])if(o.name==='zone-roof-'+id)o.visible=this.checks[id].checked;
    });}
    v._currentModel?.traverse(o=>{if(/^roof-(upper|lower)-(long|end)-geometry/.test(o.name))o.visible=!near;});
  }
  mount(config){
    this.config=config;this.onOrbit=()=>this.updateDetail();this.viewer.controls.addEventListener('change',this.onOrbit);

    const v=this.viewer;this.saved={fov:v.camera.fov,near:v.camera.near,min:v.controls.minDistance};
    const epoch=this.epoch=(this.epoch||0)+1;
    new T.TextureLoader().load(config.sky,texture=>{
      if(this.epoch!==epoch){texture.dispose();return;}
      texture.colorSpace=T.SRGBColorSpace;texture.mapping=T.EquirectangularReflectionMapping;
      this.sky=texture;v.scene.background=texture;
    });
    const ground=new T.Mesh(new T.PlaneGeometry(1500,1500),new T.MeshStandardMaterial({color:0x958c80,roughness:.98}));
    ground.rotation.x=-Math.PI/2;ground.position.y=-.34;ground.receiveShadow=true;v.scene.add(ground);this.ground=ground;
    this.photos?.remove();this.photos=document.createElement('details');
    const title=document.createElement('summary');title.textContent='建筑摄影 · 九个机位';this.photos.append(title);
    const grid=document.createElement('div');grid.style.cssText='display:grid;grid-template-columns:1fr 1fr;gap:.35rem;margin-top:.4rem';this.photos.append(grid);
    this.photos.ontoggle=()=>{if(!this.photos.open||grid.children.length)return;
      for(const [name,label] of [['hero','东南全景'],['south','南立面'],['stone','月台石作'],['timber','重檐木作'],['axis','殿内中轴'],['interior','金漆宝座'],['caisson','盘龙藻井'],['roof','垂脊与瓦陇'],['section','木架剖视']]){
        const a=document.createElement('a');a.href=config.photos+'/'+name+'.jpg';a.target='_blank';a.rel='noopener';
        const im=document.createElement('img');im.src=a.href;im.alt=label;im.loading='lazy';im.style.width='100%';a.append(im,document.createTextNode(label));grid.append(a);
      }
    };
    const downloads=document.createElement('div');downloads.style.cssText='display:flex;gap:.6rem;flex-wrap:wrap;margin-top:.5rem';
    for(const [file,label] of [['taihe-hall-complete.glb','完整 GLB'],['taihe-hall.blend','Blender'],['taihe-authoring.zip','生成源'],['taihe-gallery.mp4','操作录像']]){
      const link=document.createElement('a');link.href=config.photos+'/../downloads/'+file;link.textContent=label;link.download=file;downloads.append(link);
    }
    this.photos.append(downloads);
    this.panel.append(this.photos);this.panel.hidden=false;this.lights=new T.Group();v.scene.add(this.lights);
    for(const [eye,power,tint] of [[[-3,-6,15],180,0xffedd2],[[5,4,14],90,0xffead2],[[0,4,16],60,0xffecd2]]){
      const lamp=new T.PointLight(tint,power,25);lamp.position.copy(vec(eye));this.lights.add(lamp);
    }
    if(v._gridHelper)v._gridHelper.visible=false;
    const preset=new URL(location.href).searchParams.get('hallview');
    this.show(Object.hasOwn(views,preset)?preset:'hero');
  }
  clear(){
    if(!this.saved)return;
    const v=this.viewer;v.camera.fov=this.saved.fov;v.camera.near=this.saved.near;v.controls.minDistance=this.saved.min;
    if(v._gridHelper)v._gridHelper.visible=true;
    this.viewer.controls.removeEventListener('change',this.onOrbit);this.epoch++;
    if(this.detail){this.detail.removeFromParent();v._disposeObjectTree(this.detail);}this.detail=null;this.detailRequest=null;
    this.ground.removeFromParent();this.ground.geometry.dispose();this.ground.material.dispose();
    if(this.sky){if(v.scene.background===this.sky)v.scene.background=new T.Color(0xb8c6d0);this.sky.dispose();this.sky=null;}
    v.camera.updateProjectionMatrix();this.lights.removeFromParent();this.saved=null;this.panel.hidden=true;
  }
  filter(){
    this.viewer._currentModel?.traverse(o=>{
      const matches=Object.entries(layers).filter(([,rule])=>rule[1].test(o.name));
      if(matches.length)o.visible=matches.every(([id])=>this.checks[id].checked);
    });this.updateDetail();
  }
  show(id){
    this.select.value=id;const [,eye,at,fov]=views[id],v=this.viewer;
    for(const box of Object.values(this.checks))box.checked=id!=='section';
    this.filter();v.camera.position.copy(vec(eye));v.controls.target.copy(vec(at));v.camera.fov=fov;
    v.camera.near=.04;v.controls.minDistance=.07;v.camera.updateProjectionMatrix();v.controls.update();this.updateDetail();
  }
}
