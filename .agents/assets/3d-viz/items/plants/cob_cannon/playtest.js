import * as T from 'three';
import {fetchRegistry, resolveAssetUrl, disposeObject3D} from '@viz3d/kit-registry';

const phaseNames = {ready:'请选择落点', marked:'落点已选', windup:'苞叶张开', flight:'整穗飞行', bloom:'爆米花绽放', growing:'新穗生长'};
const smooth = u => u*u*(3-2*u);
function landingMarker() {
  const group = new T.Group();
  const gold = new T.MeshBasicMaterial({color:0xffce41, side:T.DoubleSide, depthWrite:false});
  const green = new T.MeshBasicMaterial({color:0x377d45, side:T.DoubleSide, depthWrite:false});
  for (const [a,b,mat] of [[.49,.57,gold],[.59,.62,green]]) {
    const ring=new T.Mesh(new T.RingGeometry(a,b,60),mat);
    ring.rotation.x=-Math.PI/2;group.add(ring);
  }
  group.name='CobLandingMarker';return group;
}
class CobActor {
  id='plants.cob_cannon';
  actorKind='turret';
  recommendedWorlds=['firing-range'];
  badges=['两格植物','玉米落点','立体爆米花'];
  controlsHint='点地面选择落点 · 空格发射 · 可用近点或远点试投 · 拖动环看';
  cameraOptions={targetHeight:.83,defaultDist:6.1,minDist:2.6,maxDist:24,yawOffset:-1.1,pitch:-.32};
  phase='ready'; age=0; elapsed=0; spawn={};
  point=new T.Vector3(); start=new T.Vector3(); focus=new T.Vector3(); offset=new T.Vector3();
  tangent=new T.Vector3(); direction=new T.Vector3(); xAxis=new T.Vector3(1,0,0);
  ray=new T.Raycaster(); pointer=new T.Vector2(); scratch=new T.Vector3();
  flightScale=new T.Vector3(); initialQ=new T.Quaternion(); endQ=new T.Quaternion();
  constructor() {this.trackPointer=e=>this.pointer.set(e.clientX,e.clientY);}
  async mount(ctx) {
    this.ctx=ctx;this.world=ctx.world;
    this.ear=ctx.modelRoot.getObjectByName('CobEar');
    if(!this.ear)throw Error('缺少玉米穗模型');
    this.earScale=this.ear.scale.clone();
    const registry=await fetchRegistry();
    const resource=registry.getAsset('plants.popcorn_burst');
    if(!resource)throw Error('缺少爆米花效果资产');
    const fx=await ctx.gltfLoader.loadAsync(resolveAssetUrl(resource.glb));
    this.fx=fx.scene;this.fx.name='CobLandingBloom';
    this.fxMixer=new T.AnimationMixer(this.fx);
    this.pop=this.fxMixer.clipAction(T.AnimationClip.findByName(fx.animations,'Pop'));
    this.pop.setLoop(T.LoopOnce,1);this.pop.clampWhenFinished=true;
    this.marker=landingMarker();this.flying=this.ear.clone(true);this.flying.name='CobInFlight';
    this.marker.visible=this.fx.visible=this.flying.visible=false;
    ctx.scene.add(this.marker,this.flying,this.fx);
    this.mixer=new T.AnimationMixer(ctx.modelRoot);this.actions={};
    for(const clip of ctx.animations)this.actions[clip.name]=this.mixer.clipAction(clip);
    this.actions.Toss.setLoop(T.LoopOnce,1);this.actions.Toss.clampWhenFinished=true;
    this.canvas=ctx.renderer.domElement;this.canvas.addEventListener('pointerup',this.trackPointer,true);
    this.reset();
  }
  reset() {
    this.phase='ready';this.age=0;this.elapsed=0;this.selectedTarget=null;
    this.marker.visible=this.flying.visible=this.fx.visible=false;
    this.ear.visible=true;this.ear.scale.copy(this.earScale);
    this.pop.stop();this.mixer.stopAllAction();this.actions.Idle.reset().play();this.mixer.update(0);
    this.focus.copy(this.ctx.root.position);
  }
  placeAtSpawn(s) {
    this.spawn={...s};this.ctx.root.position.set(s.x,s.y,s.z);this.ctx.root.rotation.y=s.yaw||0;this.reset();
  }
  resetPosition(){this.placeAtSpawn(this.spawn);}
  setWorld(world){this.world=world;this.reset();}
  available(){return this.phase==='ready'||this.phase==='marked';}
  mark(p,target=null) {
    if(!this.available())return;
    const b=this.world.getBounds(), o=this.ctx.root.position;
    if(p.x<b.minX||p.x>b.maxX||p.z<b.minZ||p.z>b.maxZ||Math.hypot(p.x-o.x,p.z-o.z)<1.8){
      this.ctx.ui.toast('请选择车外的场地');return;
    }
    this.point.copy(p);this.selectedTarget=target;this.marker.position.copy(p);
    this.marker.position.y=this.world.queryGround(p.x,p.z,p.y)+.035;this.marker.visible=true;
    this.ctx.root.rotation.y=-Math.atan2(p.z-o.z,p.x-o.x);
    this.phase='marked';
  }
  preset(distance) {
    const s=this.spawn;this.scratch.set(s.x+Math.cos(s.yaw||0)*distance,s.y,s.z-Math.sin(s.yaw||0)*distance);
    this.scratch.y=this.world.queryGround(this.scratch.x,this.scratch.z,s.y);this.mark(this.scratch);
  }
  onPrimaryClick() {
    if(!this.available())return;
    const r=this.canvas.getBoundingClientRect();
    const coords=this.ctx.cameraRig.isPointerLocked?this.pointer.set(0,0):this.pointer.set(
      2*(this.pointer.x-r.left)/r.width-1,1-2*(this.pointer.y-r.top)/r.height);
    this.ray.setFromCamera(coords,this.ctx.camera);
    const ray=this.ray.ray;
    let nearest=Infinity, target=null;
    for(const t of this.world.getTargets()){
      if(!t.hitBox||t.hit||!ray.intersectBox(t.hitBox,this.scratch))continue;
      const distance=this.scratch.distanceTo(ray.origin);
      if(distance<nearest){nearest=distance;target=t;}
    }
    // Sample the world's terrain along the cursor ray; also respect nearer ground before a target.
    let prior=0;
    for(let t=.25;t<=90;t+=.4){
      ray.at(t,this.scratch);
      if(t>=nearest){ray.at(nearest,this.scratch);this.mark(this.scratch,target);return;}
      if(this.scratch.y<=this.world.queryGround(this.scratch.x,this.scratch.z,this.scratch.y)){
        let a=prior,b=t;
        for(let i=0;i<8;i++){const m=(a+b)/2;ray.at(m,this.scratch);if(this.scratch.y>this.world.queryGround(this.scratch.x,this.scratch.z,this.scratch.y))a=m;else b=m;}
        ray.at(b,this.scratch);this.mark(this.scratch);return;
      }
      prior=t;
    }
    this.ctx.ui.toast('点击场地，或使用近点、远点选取落点');
  }
  fire(){
    if(this.phase!=='marked'){if(this.phase==='ready')this.ctx.ui.toast('先点击地面选择落点');return;}
    this.phase='windup';this.age=0;this.elapsed=0;
    this.mixer.stopAllAction();this.actions.Toss.reset().play();
  }
  detach(){
    this.ear.updateWorldMatrix(true,false);
    this.ear.matrixWorld.decompose(this.start,this.initialQ,this.flightScale);
    this.flying.position.copy(this.start);this.flying.quaternion.copy(this.initialQ);
    this.flying.scale.copy(this.flightScale);this.ear.visible=false;this.flying.visible=true;
    this.offset.subVectors(this.point,this.start);
    this.arc=Math.min(5,1.65+.12*this.offset.length());
    this.phase='flight';this.age=0;
  }
  impact(){
    this.flying.visible=this.marker.visible=false;this.fx.position.copy(this.point);
    this.fx.visible=true;this.pop.reset().play();this.fxMixer.update(0);
    if(this.selectedTarget)this.world.onTargetHit(this.selectedTarget,this.point);
    this.selectedTarget=null;this.phase='bloom';this.age=0;
  }
  update(dt){
    this.elapsed+=dt;this.age+=dt;this.mixer.update(dt);
    if(this.phase==='windup'&&this.age>=.75)this.detach();
    else if(this.phase==='flight'){
      const t=Math.min(this.age/1.12,1);
      this.flying.position.copy(this.start).addScaledVector(this.offset,t);
      this.flying.position.y+=4*this.arc*t*(1-t);
      this.tangent.copy(this.offset);this.tangent.y+=4*this.arc*(1-2*t);
      this.endQ.setFromUnitVectors(this.xAxis,this.tangent.normalize());
      this.flying.quaternion.slerpQuaternions(this.initialQ,this.endQ,Math.min(1,t*4));
      if(t>=1)this.impact();
    }else if(this.phase==='bloom'){
      this.fxMixer.update(dt);
      if(this.age>=this.pop.getClip().duration){
        this.fx.visible=false;this.pop.stop();this.ear.scale.copy(this.earScale).multiplyScalar(.002);
        this.ear.visible=true;this.phase='growing';this.age=0;
      }
    }else if(this.phase==='growing'){
      const u=Math.min(1,this.age/.55);this.ear.scale.copy(this.earScale).multiplyScalar(Math.max(.002,smooth(u)));
      if(u===1)this.reset();
    }
    const point=this.phase==='bloom'?this.point:this.phase==='flight'?this.flying.position:this.ctx.root.position;
    this.focus.lerp(point,1-Math.exp(-dt*5));
  }
  getPosition(out){return out.copy(this.focus);}
  getActions(){return [
    {id:'fire-cob',label:'发射玉米 [Space]',variant:'primary',hotkey:'Space',onClick:()=>this.fire()},
    {id:'near',label:'近点试投',onClick:()=>this.preset(4)},
    {id:'far',label:'远点试投',onClick:()=>this.preset(8)}
  ];}
  getTelemetry(){return {speed:0,headingYaw:this.ctx.root.rotation.y,statusText:phaseNames[this.phase]};}
  dispose(){
    this.canvas?.removeEventListener('pointerup',this.trackPointer,true);
    if(this.mixer){this.mixer.stopAllAction();this.mixer.uncacheRoot(this.ctx.modelRoot);}
    if(this.fxMixer){this.fxMixer.stopAllAction();this.fxMixer.uncacheRoot(this.fx);}
    this.flying?.removeFromParent();
    for(const node of [this.fx,this.marker])if(node){node.removeFromParent();disposeObject3D(node);}
  }
}
export default {createActor:()=>new CobActor()};
