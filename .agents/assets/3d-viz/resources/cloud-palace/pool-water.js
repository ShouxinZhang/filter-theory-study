import * as THREE from 'three';
import {Reflector} from './vendor/Reflector.js';

// Both targets see actual geometry. The surface pass samples the scene without
// the water for transmission, and the plane-clipped mirrored scene for reflection.
export function mountWater(scene, renderer, mesh) {
  const rect = new THREE.Box3().setFromObject(mesh);
  const center = rect.getCenter(new THREE.Vector3()), size = rect.getSize(new THREE.Vector3());
  const shader = {
    uniforms:{color:{value:null},tDiffuse:{value:null},textureMatrix:{value:null},
      under:{value:null},elapsed:{value:0},halfSize:{value:new THREE.Vector2(size.x/2,size.z/2)},
      originXZ:{value:new THREE.Vector2(center.x,center.z)}},
    vertexShader:`uniform mat4 textureMatrix;
      varying vec4 mirrorUv,clip; varying vec3 world;
      void main(){
        world=(modelMatrix*vec4(position,1.)).xyz;
        mirrorUv=textureMatrix*vec4(position,1.);
        clip=projectionMatrix*modelViewMatrix*vec4(position,1.); gl_Position=clip;
      }`,
    fragmentShader:`uniform sampler2D tDiffuse,under; uniform float elapsed;
      uniform vec2 halfSize,originXZ; varying vec4 mirrorUv,clip; varying vec3 world;
      void main(){
        vec2 p=world.xz-originXZ;
        vec2 wall=halfSize-abs(p); float shore=max(0.,min(wall.x,wall.y));
        float depth=mix(.33,.45,smoothstep(0.,.7,shore))+.38*smoothstep(.7,1.85,shore)
                   +.82*smoothstep(1.85,4.05,shore)+1.04*smoothstep(4.05,7.25,shore);
        float t=elapsed;
        vec2 d1=normalize(vec2(.92,.42)),d2=normalize(vec2(-.37,.93));
        vec2 slopes=.019*d1*cos(dot(p,d1)*4.6-t*1.22+.36*sin(p.y*.84))+
                    .009*d2*cos(dot(p,d2)*9.2+t*1.78)+.004*cos(p.yx*21.+t*2.1);
        vec2 lamp=abs(p)-vec2(41.,49.5); float dist=length(lamp);
        slopes+=.012*normalize(lamp+.0001)*sign(p)*cos(dist*15.-t*2.4)*exp(-dist*.59);
        vec3 n=normalize(vec3(-slopes.x,1.,-slopes.y));
        vec3 v=normalize(cameraPosition-world);
        float nv=clamp(dot(v,n),0.,1.); float fres=.0204+.9796*pow(1.-nv,5.);
        vec2 uv=clip.xy/clip.w*.5+.5;
        vec2 offset=slopes*min(depth,1.2)*.13;
        vec3 bottom=texture2D(under,clamp(uv+offset,.001,.999)).rgb;
        vec3 tr=exp(-vec3(.58,.25,.19)*depth/max(.65,nv));
        vec3 transmitted=bottom*tr+vec3(.042,.138,.127)*(1.-tr);
        vec3 reflection=texture2D(tDiffuse,clamp(mirrorUv.xy/mirrorUv.w+slopes*vec2(.21,.14),.001,.999)).rgb;
        gl_FragColor=vec4(mix(transmitted,reflection,fres),1.);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`
  };
  const transmission = new THREE.WebGLRenderTarget(768,512,{type:THREE.HalfFloatType});
  const water=new Reflector(new THREE.PlaneGeometry(size.x,size.z),{shader,textureWidth:1024,textureHeight:768,multisample:0,clipBias:.001});
  water.rotation.x=-Math.PI/2; water.position.copy(center);
  mesh.visible=false;scene.add(water);
  water.material.uniforms.under.value=transmission.texture;
  const reflect=water.onBeforeRender;
  water.onBeforeRender=function(r,s,c,...args) {
    water.material.uniforms.elapsed.value=performance.now()*.001;
    const old=r.getRenderTarget(), auto=r.shadowMap.autoUpdate;
    const canvas=r.domElement;
    const w=Math.max(1,Math.round(canvas.width*.75)),h=Math.max(1,Math.round(canvas.height*.75));
    if(transmission.width!==w || transmission.height!==h) transmission.setSize(w,h);
    this.visible=false;r.shadowMap.autoUpdate=false;
    try { r.setRenderTarget(transmission);r.clear();r.render(s,c); }
    finally { r.setRenderTarget(old);this.visible=true;r.shadowMap.autoUpdate=auto; }
    reflect.call(this,r,s,c,...args);
  };
  return {update(t){water.material.uniforms.elapsed.value=t;},dispose(){
    scene.remove(water);water.dispose();water.geometry.dispose();transmission.dispose();mesh.visible=true;
  }};
}
