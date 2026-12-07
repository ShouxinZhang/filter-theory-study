// The baked curves share the blade's glTF coordinate system, with +Y up.
import * as THREE from 'three';

function currentSheet(data) {
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(data.positions, 3));
  geometry.setAttribute('uv', new THREE.Float32BufferAttribute(data.uv, 2));
  geometry.setIndex(data.indices);
  const material = new THREE.ShaderMaterial({
    uniforms: { phase: { value: 0 }, lane: { value: data.lane } },
    side: THREE.DoubleSide, transparent: true, depthWrite: false,
    blending: THREE.AdditiveBlending,
    vertexShader: `
      varying vec2 ribbon;
      void main() {
        ribbon = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.);
      }`,
    fragmentShader: `
      varying vec2 ribbon;
      uniform float phase, lane;
      void main() {
        float wave = cos(6.2831853 * (1.8 * ribbon.y - phase + lane * .25));
        float crest = pow(.5 + .5 * wave, 9.);
        float core = max(0., 1. - abs(ribbon.x - .37) / .105);
        float edge = max(0., 1. - abs(ribbon.x - .81) / .045);
        vec3 violet = mix(vec3(.32,.013,1.), vec3(.49,.029,.92), lane);
        vec3 color = mix(violet, vec3(.91,.56,1.), core * (.32 + .67 * crest));
        float alpha = (.16 * sin(3.14159265 * ribbon.x) + core + .51 * edge) * (.55 + .53 * crest);
        gl_FragColor = vec4(color * (2.7 + 6.8 * crest), clamp(alpha, 0., 1.));
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`,
  });
  const mesh = new THREE.Mesh(geometry, material);
  mesh.name = '流光 ' + (data.lane + 1);
  return mesh;
}

const SIDES = 6;
function tube(data, width) {
  const centers = [];
  for (let i = 0; i < data.positions.length; i += 3) {
    centers.push(new THREE.Vector3().fromArray(data.positions, i));
  }
  const positions = [], indices = [];
  const along = new THREE.Vector3(), across = new THREE.Vector3(), up = new THREE.Vector3();
  const perpendicular = new THREE.Vector3(0, 0, 1);
  for (let i = 0; i < centers.length; i++) {
    const p = centers[i];
    along.subVectors(centers[Math.min(i+1, centers.length-1)], centers[Math.max(0,i-1)]).normalize();
    // Transport the cross section along the jagged path without twisting at corners.
    if (Math.abs(perpendicular.dot(along)) > .98) {
      perpendicular.set(1, 0, 0);
      if (Math.abs(along.x) > .98) perpendicular.set(0, 1, 0);
    }
    across.crossVectors(along, perpendicular).normalize();
    up.crossVectors(across, along).normalize();
    perpendicular.copy(up);
    for (let j = 0; j < SIDES; j++) {
      const angle = Math.PI * 2 * j / SIDES;
      const a = Math.cos(angle) * data.radii[i] * width;
      const b = Math.sin(angle) * data.radii[i] * width;
      positions.push(p.x+a*across.x+b*up.x, p.y+a*across.y+b*up.y, p.z+a*across.z+b*up.z);
      if (i === 0) continue;
      const next = (j+1) % SIDES;
      const base = (i-1)*SIDES;
      indices.push(base+j, base+j+SIDES, base+next, base+next, base+j+SIDES, base+next+SIDES);
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geometry.setIndex(indices);
  return geometry;
}

const impulse = [0.25, 1, .6, .24, .41, .25, .09, .045, 0];
function discharge(rotor, data) {
  const group = new THREE.Group();
  group.name = '放电 ' + data.id;
  rotor.add(group);
  const layers = [
    {width: 1.15, material: new THREE.MeshBasicMaterial({ color: 0xffc8ff })},
    {width: 3.8, material: new THREE.MeshBasicMaterial({ color: 0xad55ff })},
  ];
  for (const {material} of layers) {
    material.transparent = true;
    material.depthWrite = false;
    material.blending = THREE.AdditiveBlending;
    material.side = THREE.DoubleSide;
    material.toneMapped = false;
  }
  const arcs = data.arcs.map(arc => {
    const meshes = layers.map(({material,width}) => {
      const mesh = new THREE.Mesh(tube(arc, width), material);
      group.add(mesh);
      return mesh;
    });
    return {start: arc.start, meshes};
  });
  const pts = data.arcs[0].positions;
  const midpoint = new THREE.Vector3().fromArray(pts, 3*Math.floor(pts.length/6));
  return {group, arcs, layers, midpoint, start: data.start};
}

function setStrike(strike, frame) {
  const age = frame - strike.start;
  strike.group.visible = age >= 0 && age < 8;
  if (!strike.group.visible) return 0;
  const i = Math.floor(age);
  const power = THREE.MathUtils.lerp(impulse[i], impulse[i+1], age-i);
  strike.layers[0].material.opacity = Math.sqrt(power);
  strike.layers[1].material.opacity = .23 * power;
  for (const arc of strike.arcs) {
    const growth = THREE.MathUtils.clamp((frame - arc.start + .16)/1.7, 0, 1);
    for (const mesh of arc.meshes) {
      const triangles = mesh.geometry.index.count / 3;
      mesh.geometry.setDrawRange(0, 3 * Math.floor(triangles * growth));
    }
  }
  return power;
}

export default function zidianSword() {
  let data, video, overlay, root, rotor, bounce, strips, strikes, toast;
  let mode = 'live', elapsed = 0;
  let stagePlanes = [], previousStyle;
  let request = 0, previousTime = null;
  const resetClock = () => { previousTime = null; };

  function sample() {
    const phase = elapsed * data.fps / data.frames;
    rotor.rotation.y = -2*Math.PI*phase;
    for (const strip of strips) strip.material.uniforms.phase.value = phase*2;
    let strongest = 0;
    for (const strike of strikes) {
      const power = setStrike(strike, 1+phase*data.frames);
      if (power > strongest) {
        strongest = power;
        bounce.position.copy(strike.midpoint);
      }
    }
    bounce.intensity = 4*strongest;
  }

  function show(next) {
    mode = next;
    resetClock();
    root.visible = next === 'live';
    overlay.hidden = next === 'live';
    if (next === 'live') video.pause();
    else video.play().catch(error => {
      if (error.name !== 'AbortError' && mode === 'video') toast('请点击播放键查看 GPU 渲染');
    });
  }

  return {
    async prepare() {
      const response = await fetch(new URL('./fx.json', import.meta.url), {cache:'no-cache'});
      if (!response.ok) throw new Error('紫电剑光效数据加载失败');
      data = await response.json();
    },
    mount(ctx) {
      root = ctx.viewer._currentModel;
      rotor = new THREE.Group();
      rotor.name = '紫电流光';
      root.add(rotor);
      strips = data.sheets.map(currentSheet);
      rotor.add(...strips);
      strikes = data.strikes.map(s => discharge(rotor,s));
      bounce = new THREE.PointLight(0xb175ff, 0, 3);
      rotor.add(bounce);
      stagePlanes = [ctx.viewer._shadowFloor, ctx.viewer._gridHelper].filter(Boolean)
        .map(obj => ({obj, y:obj.position.y}));
      for (const {obj,y} of stagePlanes) obj.position.y = ctx.viewer._modelBBox.min.y-.09+y;

      overlay = ctx.overlayEl;
      toast = ctx.onToast;
      previousStyle = overlay.style.cssText;
      overlay.style.zIndex = 'var(--fs-z-canvas)';
      overlay.style.pointerEvents = 'auto';
      video = document.createElement('video');
      video.src = new URL('./storm.mp4', import.meta.url).href;
      video.loop = true;
      video.muted = true;
      video.playsInline = true;
      video.controls = true;
      video.preload = 'none';
      video.setAttribute('aria-label','紫电剑 Cycles GPU 渲染');
      video.style.cssText = 'display:block;width:100%;height:100%;object-fit:contain;background:var(--fs-bg);pointer-events:auto';
      overlay.replaceChildren(video);
      show('live');
      sample();
      // The host clamps its simulation timestep. Sample this four-second clip
      // against the display clock so a slow GPU skips frames without slowing it down.
      function tick(now) {
        const delta = previousTime === null ? 0 : (now - previousTime)/1000;
        previousTime = now;
        if (mode === 'live' && !document.hidden && !ctx.viewer.isPaused()) {
          elapsed = (elapsed + delta) % (data.frames/data.fps);
          sample();
        }
        request = requestAnimationFrame(tick);
      }
      document.addEventListener('visibilitychange', resetClock);
      request = requestAnimationFrame(tick);
    },
    getActions() {
      return [
        {id:'live', label:'实时三维', active:mode==='live', onClick:()=>show('live')},
        {id:'video', label:'GPU 渲染', active:mode==='video', onClick:()=>show('video')},
      ];
    },
    dispose() {
      mode = 'closed';
      cancelAnimationFrame(request);
      document.removeEventListener('visibilitychange', resetClock);
      if (video) {
        video.pause();
        video.removeAttribute('src');
        video.load();
        video.remove();
      }
      if (overlay) {
        overlay.style.cssText = previousStyle;
        overlay.hidden = true;
      }
      if (root) root.visible = true;
      for (const {obj,y} of stagePlanes) obj.position.y = y;
      if (rotor) {
        rotor.removeFromParent();
        const materials = new Set();
        rotor.traverse(obj => {
          obj.geometry?.dispose();
          if (obj.material) materials.add(obj.material);
        });
        for (const material of materials) material.dispose();
        bounce?.dispose();
      }
    },
  };
}
