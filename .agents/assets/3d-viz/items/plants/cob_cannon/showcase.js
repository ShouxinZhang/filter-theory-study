import {registerPreviewFx} from '@viz3d/kit-composition';

// In the single-wheel inspection view, slide the six layers apart along their axle.
registerPreviewFx('pvz-wheel-exploded',viewer=>{
  const wheel=viewer._currentModel.getObjectByName('CartWheelBackLeft');
  if(!wheel)return;
  const gaps={Felloe:.05,Tyre:.22,Spokes:-.12,Hub:-.26,Bushing:-.39,Cap:.39};
  const pieces=Object.entries(gaps).map(([suffix,gap])=>{
    const part=wheel.getObjectByName('CartWheelBackLeft'+suffix);
    return {part,gap,z:part.position.z};
  });
  viewer.camera.position.sub(viewer.controls.target).multiplyScalar(1.35).add(viewer.controls.target);
  viewer.controls.update();
  let id=0,previous=performance.now(),time=0;
  function tick(now){
    if(!viewer.isPaused())time+=Math.min(.08,(now-previous)/1000);
    previous=now;
    const spread=.5-.5*Math.cos(time*Math.PI/3);
    for(const {part,gap,z} of pieces)part.position.z=z+gap*spread;
    id=requestAnimationFrame(tick);
  }
  id=requestAnimationFrame(tick);
  return ()=>{cancelAnimationFrame(id);for(const {part,z} of pieces)part.position.z=z;};
});
export default {id:'plants.cob_cannon',dispose(){}};
