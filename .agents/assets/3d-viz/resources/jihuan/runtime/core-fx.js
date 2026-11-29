import * as T from 'three';

// A direction field on the sphere avoids a longitudinal seam as the plasma moves.
const fragment = `
uniform float uTime;
uniform float uCharge;
varying vec3 direction;
varying vec3 eyeNormal;
varying vec3 eyeVector;
varying vec3 viewInLocal;
void main() {
  vec3 p = normalize(direction);
  vec3 towardsEye=normalize(viewInLocal);
  vec3 tangent=p-dot(p,towardsEye)*towardsEye;
  p=normalize(p + uCharge*(0.60*tangent + 0.40*cross(towardsEye,tangent)));
  float t = uTime * 0.52;
  vec3 bend = sin(2.5*p.yzx + vec3(t, -0.69*t, 0.45*t));
  vec3 q = p + 0.33*bend + 0.14*sin(4.4*p.zxy - 1.35*bend + 0.6*t);
  vec3 eddy = sin(7.0*q.zxy + 1.8*sin(4.4*q.yzx - 0.7*t) + vec3(0.74,-0.43,0.32)*t);
  q += 0.14*eddy + 0.038*sin(17.0*q.yzx + 2.5*eddy + 0.81*t);
  float tide = sin(5.2*q.x + 2.7*q.y - t) + 0.77*cos(5.8*q.z - 2.6*q.y + 0.83*t);
  float ribbon = exp(-5.5*abs(tide));
  float strand = exp(-14.0*abs(tide + 0.24*sin(13.0*q.y + 6.0*q.z + t)));
  float laces = exp(-10.0*abs(sin(13.4*q.z + 5.2*eddy.x + 0.45*t)
                               + 0.65*cos(17.2*q.x + 2.3*eddy.y - 0.6*t)));
  float depth = 0.5+0.5*sin(3.6*q.x + 3.2*q.z + t);
  float face = max(0.0, dot(normalize(eyeNormal), normalize(eyeVector)));
  float edge = pow(1.0-face, 2.7);
  // During buildup the visible filament pattern converges on the projected heart.
  float hot = pow(face, mix(2.0, 9.0, uCharge));
  float wave = smoothstep(-0.65,0.8,cos(14.0*(1.0-face) + 8.0*uCharge));
  vec3 color = mix(vec3(0.003,0.036,0.24),vec3(0.016,0.32,0.85),depth);
  color += vec3(0.08,1.05,2.55)*ribbon + vec3(1.15,2.45,3.1)*strand;
  color += vec3(0.055,0.41,0.93)*laces*(0.35+0.65*depth);
  color += vec3(0.09,0.65,1.25)*edge;
  color *= 0.89 + 0.12*sin(t*1.55);
  color += uCharge*(vec3(0.04,0.23,0.55) + vec3(1.9,3.4,4.2)*hot*(0.70+0.30*wave));
  gl_FragColor = vec4(color,1.0);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}`;

function coronaTexture() {
  const n=96, data=new Uint8Array(n*n*4);
  for(let j=0;j<n;j++)for(let i=0;i<n;i++){
    const r=Math.hypot((i+0.5)*2/n-1,(j+0.5)*2/n-1);
    const k=4*(j*n+i);
    data[k]=data[k+1]=data[k+2]=255;
    data[k+3]=Math.round(255*Math.exp(-3.8*r*r)*T.MathUtils.smoothstep(1-r,0,.22));
  }
  const tex=new T.DataTexture(data,n,n);
  tex.magFilter=tex.minFilter=T.LinearFilter;
  tex.needsUpdate=true;
  return tex;
}

export function createCoreFX(root) {
  const core=root.getObjectByName('core-orb');
  if(!core)return null;
  const surface=core.isMesh?core:core.getObjectByProperty('isMesh',true);
  if(!surface)return null;
  const original=surface.material;
  const uniforms={uTime:{value:0},uCharge:{value:0}};
  const plasma=new T.ShaderMaterial({
    uniforms,fragmentShader:fragment,vertexShader:`
      varying vec3 direction;
      varying vec3 eyeNormal;
      varying vec3 eyeVector;
varying vec3 viewInLocal;
      void main(){
        vec4 eye=modelViewMatrix*vec4(position,1.0);
        direction=normal;
        eyeNormal=normalMatrix*normal;
        eyeVector=-eye.xyz;
        viewInLocal=vec3(dot(-eye.xyz,normalize(modelViewMatrix[0].xyz)),
                         dot(-eye.xyz,normalize(modelViewMatrix[1].xyz)),
                         dot(-eye.xyz,normalize(modelViewMatrix[2].xyz)));
        gl_Position=projectionMatrix*eye;
      }`
  });
  surface.material=plasma;
  const tex=coronaTexture();
  const haze=new T.SpriteMaterial({map:tex,color:0x43bcff,opacity:.62,
    blending:T.AdditiveBlending,depthWrite:false,toneMapped:false});
  const halo=new T.Sprite(haze);
  halo.scale.setScalar(2.15);
  halo.renderOrder=1;
  core.add(halo);
  const light=new T.PointLight(0x51c8ff,4,4.1,2);
  core.add(light);
  function update(idleSec,pulseSec=-1){
    const rise=T.MathUtils.smoothstep(pulseSec,0,.43);
    const release=1-T.MathUtils.smoothstep(pulseSec,.48,.94);
    const charge=rise*release;
    uniforms.uTime.value=idleSec;
    uniforms.uCharge.value=charge;
    light.intensity=4.6+0.65*Math.sin(idleSec*.85)+charge*9.2;
    haze.opacity=.61+.06*Math.sin(idleSec*.85)+charge*.30;
    halo.scale.setScalar(2.14+charge*.34);
  }
  function dispose(){
    surface.material=original;
    core.remove(halo,light);
    plasma.dispose();haze.dispose();tex.dispose();light.dispose();
  }
  update(0);
  return {update,dispose};
}

export function animateCorePreview(viewer) {
  const fx=createCoreFX(viewer._currentModel);
  if(!fx)return null;
  let frame=0, elapsed=0, last=performance.now();
  function tick(now) {
    if(!viewer.isPaused())elapsed+=Math.min(.1,(now-last)/1000);
    last=now;fx.update(elapsed);frame=requestAnimationFrame(tick);
  }
  frame=requestAnimationFrame(tick);
  return ()=>{cancelAnimationFrame(frame);fx.dispose();};
}
