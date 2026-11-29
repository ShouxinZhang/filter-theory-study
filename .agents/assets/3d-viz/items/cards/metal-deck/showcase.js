import * as THREE from 'three';
import { registerPreviewFx } from '@viz3d/kit-composition';

const stackView = new THREE.Vector3(.42, 1.12, .70).normalize();
const faceView = new THREE.Vector3(.012, .008, 1).normalize();
const rootId = 'deck-54';

const finishedMaterials = new WeakSet();

// Both UV channels refer to the same registered foil stamp, including enamel meshes without a pigment map.
const foilVertex = `
  vDeckFoilAxisX = normalize(modelViewMatrix[0].xyz);
  vDeckFoilAxisY = normalize(modelViewMatrix[1].xyz);
`;
const foilFragment = `
  vec2 uvFoil = vIridescenceMapUv;
  vec2 coord = deckFoilDuplex > .5 && uvFoil.y > .5 ? 1. - uvFoil : uvFoil;
  vec2 stamp = texture2D(iridescenceMap, uvFoil).rg;
  vec3 viewRay = isOrthographic ? vec3(0., 0., 1.) : normalize(vViewPosition);
  vec3 incident = viewRay;
  #if NUM_DIR_LIGHTS > 0
    vec3 weighted = vec3(0.);
    for (int i = 0; i < NUM_DIR_LIGHTS; i++) {
      vec3 lamp = directionalLights[i].direction;
      float energy = dot(directionalLights[i].color, vec3(.2126, .7152, .0722));
      weighted += lamp * (energy * max(dot(normal, lamp), 0.));
    }
    if (dot(weighted, weighted) > .000001) incident = normalize(weighted);
  #endif
  vec3 halfVector = normalize(viewRay + incident);
  vec2 halfLocal = vec2(dot(halfVector, normalize(vDeckFoilAxisX)), dot(halfVector, normalize(vDeckFoilAxisY)));
  float grating = coord.x * .82 + coord.y * .93 + .07 * sin(coord.x * 15. - coord.y * 9.);
  float incidence = dot(halfLocal, vec2(.95, .33));
  float travel = grating * 1.25 + incidence * 1.52 + stamp.g * .16;
  float wave = .5 + .5 * cos(6.2831853 * (travel - .23));
  float lobe = pow(wave, 3.8);
  float narrow = pow(wave, 19.);
  vec3 spectral = .5 + .5 * cos(6.2831853 * (travel * 1.28 + stamp.g * .27 + vec3(.08, .75, .43)));
  vec3 reflection = mix(vec3(.75, .53, .30), pow(spectral, vec3(1.65)) * .94 + .055, .84);
  float mask = smoothstep(.16, 1., stamp.r);
  float pigment = dot(diffuseColor.rgb, vec3(.25, .58, .17));
  float etching = .72 + .28 * smoothstep(.12, .8, pigment);
  float grooves = .9 + .1 * cos((coord.x * .85 + coord.y * .36) * 970.);
  reflection *= etching * grooves;
  outgoingLight = mix(diffuseColor.rgb, outgoingLight, .16);
  outgoingLight = mix(outgoingLight, reflection * (.32 + lobe * 1.22) + vec3(1., .92, .68) * narrow * .42, mask * (.12 + .75 * lobe));
`;

function registerMaterial(material) {
  if (!material?.userData?.deckFoil || !material.iridescenceMap || finishedMaterials.has(material)) return;
  const previous = material.onBeforeCompile;
  const previousKey = material.customProgramCacheKey();
  const duplex = material.name === 'back' || /^art-[SHCD][JQK]$/.test(material.name);
  const axes = 'varying vec3 vDeckFoilAxisX;\nvarying vec3 vDeckFoilAxisY;\n';
  material.toneMapped = false;
  material.onBeforeCompile = function(shader, renderer) {
    previous.call(this, shader, renderer);
    shader.uniforms.deckFoilDuplex = {value:duplex ? 1 : 0};
    shader.vertexShader = axes + shader.vertexShader.replace('#include <project_vertex>',
      '#include <project_vertex>\n' + foilVertex);
    shader.fragmentShader = axes + 'uniform float deckFoilDuplex;\n' +
      shader.fragmentShader.replace('#include <opaque_fragment>',
        '#ifdef USE_IRIDESCENCEMAP\n' + foilFragment + '\n#endif\n#include <opaque_fragment>');
  };
  material.customProgramCacheKey = () => previousKey + '|deck-registered-foil-v2';
  finishedMaterials.add(material);
  material.needsUpdate = true;
}

export function applyDeckFoil(root) {
  root.traverse(object => {
    if (!object.isMesh) return;
    if (Array.isArray(object.material)) object.material.forEach(registerMaterial);
    else registerMaterial(object.material);
  });
}

function fit(viewer, direction) {
  const root = viewer._currentModel;
  root.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(root);
  const center = box.getCenter(new THREE.Vector3());
  const size = box.getSize(new THREE.Vector3());
  const radius = Math.max(size.length() / 2, .0001);
  const aspect = Math.max(.25, viewer.camera.aspect);
  const halfAngle = THREE.MathUtils.degToRad(viewer.camera.fov / 2);
  const stack = direction === stackView;
  const halfSpan = stack ? radius : Math.max(size.y / 2, size.x / (2 * aspect), radius * .28);
  const distance = (stack ? Math.max(1,1/aspect) : 1) * halfSpan * 1.12 / Math.tan(halfAngle) + size.z / 2;
  viewer.camera.near = Math.max(.000002, radius * .045);
  viewer.camera.far = radius * 65;
  viewer.camera.updateProjectionMatrix();
  viewer.controls.minDistance = radius * .15;
  viewer.controls.maxDistance = radius * 25;
  viewer._frameHomeTarget.copy(center);
  viewer._frameHomePos.copy(center).addScaledVector(direction,distance);
  viewer.resetView();
}

function tableLighting(viewer) {
  applyDeckFoil(viewer._currentModel);
  const helpers = [viewer._gridHelper, viewer._shadowFloor, viewer._axesHelper, viewer._humanRef].filter(Boolean);
  const visible = helpers.map(h => h.visible);
  const exposure = viewer.renderer.toneMappingExposure;
  const environment = viewer.scene.environmentIntensity;
  const lamp = viewer.keyLight.intensity;
  viewer.renderer.toneMappingExposure = exposure * .82;
  viewer.scene.environmentIntensity = environment * .73;
  viewer.keyLight.intensity = lamp * .65;
  helpers.forEach(h => {h.visible = false;});
  viewer._currentModel.traverse(obj => {
    if (obj.isMesh) {obj.castShadow = false;obj.receiveShadow = false;}
  });
  return () => {
    helpers.forEach((h,i) => {h.visible = visible[i];});
    viewer.renderer.toneMappingExposure = exposure;
    viewer.scene.environmentIntensity = environment;
    viewer.keyLight.intensity = lamp;
  };
}

registerPreviewFx('cards.metal_deck', (viewer, {part}) => {
  const restore = tableLighting(viewer);
  fit(viewer, part.id === rootId ? stackView : faceView);
  return restore;
});

let cards = [];
let expanded = false;
let reverse = false;
let restoreLighting;
const halfTurn = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), Math.PI);

function arrange(viewer) {
  const families = new Map();
  const groupRotation = new THREE.Quaternion();
  for (const {obj, pos, quat} of cards) {
    const family = obj.parent;
    if (!families.has(family)) families.set(family, []);
    families.get(family).push(obj);
    obj.position.copy(pos);
    obj.quaternion.copy(quat);
  }
  if (expanded) {
    // Invert each stack group's world transform so every rank keeps its actual dimensions.
    let row = 0;
    for (const [family, members] of families) {
      family.getWorldQuaternion(groupRotation).invert();
      members.forEach((obj,col) => {
        const position = new THREE.Vector3((col - (members.length-1)/2)*.068, (.19 - row*.094), 0);
        obj.position.copy(family.worldToLocal(position));
        obj.quaternion.copy(groupRotation);
      });
      row++;
    }
  }
  if (reverse) cards.forEach(({obj}) => obj.quaternion.multiply(halfTurn));
  fit(viewer, expanded ? faceView : stackView);
}

export default {
  id: 'cards.metal_deck',
  mount({viewer}) {
    expanded = reverse = false;
    cards = [];
    viewer._currentModel.traverse(obj => {
      if (/^card-(?:[SHCD](?:10|[A2-9JQK])|joker-(?:red|black))$/.test(obj.name)) {
        cards.push({obj, pos:obj.position.clone(), quat:obj.quaternion.clone()});
      }
    });
    restoreLighting = tableLighting(viewer);
    fit(viewer, stackView);
  },
  getActions({viewer}) {
    return [
      {id:'spread', label:expanded?'收拢成叠':'摊开 54 张', active:expanded, onClick:() => {expanded=!expanded;arrange(viewer);}},
      {id:'reverse', label:reverse?'看正面':'看牌背', active:reverse, onClick:() => {reverse=!reverse;arrange(viewer);}},
      {id:'source', label:'下载建模源文件', onClick:() => {
        const link=document.createElement('a');
        link.href=new URL('../../../resources/metal-deck/downloads/metal-deck-source.zip',import.meta.url).href;
        link.download='metal-deck-source.zip';link.click();
      }}
    ];
  },
  dispose() {restoreLighting?.(); restoreLighting=undefined; cards=[];}
};
