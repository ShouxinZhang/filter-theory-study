function peak(v) {
  const action=v?._activeAction;
  if(!action)return;
  action.time=10/24;
  if(v._animPlaying)v.toggleAnimationPlay();
  v._mixer.update(0);
}
export default {
 id:'plants.popcorn_burst',
 mount(ctx){this.viewer=ctx.viewer;peak(this.viewer);},
 getActions(){return [
  {id:'pop-once',label:'播放爆开',onClick:()=>{this.viewer.setPaused(false);this.viewer.playAnimation(0);}},
  {id:'peak',label:'查看盛开造型',onClick:()=>peak(this.viewer)}
 ];},
 dispose(){this.viewer=null;}
};
