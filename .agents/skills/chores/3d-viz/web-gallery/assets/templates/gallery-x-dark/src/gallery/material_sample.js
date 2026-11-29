import * as THREE from 'three';

const sampleStudios = new WeakMap();

function studioFor(viewer) {
  if (!sampleStudios.has(viewer)) {
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0x596271);
    const light = new THREE.DirectionalLight(0xffffff, 2);
    light.position.set(-2, 3, 4);
    scene.add(light);
    const camera = new THREE.PerspectiveCamera(35, 1, 0.1, 10);
    camera.position.z = 3.7;
    sampleStudios.set(viewer, { scene, camera });
  }
  return sampleStudios.get(viewer);
}

// Use the viewer's studio environment and GL context; the inspected model stays untouched.
export function drawMaterialSample(viewer, material, canvas) {
  const size = 80;
  const target = new THREE.WebGLRenderTarget(size, size, { colorSpace: THREE.SRGBColorSpace });
  const geometry = new THREE.SphereGeometry(1, 48, 32);
  for (let i = 1; i <= 3; i++) geometry.setAttribute('uv' + i, geometry.attributes.uv);
  const sample = material.clone();
  const original = viewer._emissiveBackup.get(material);
  if (original) {
    sample.emissive.copy(original.color);
    sample.emissiveIntensity = original.intensity;
  }
  if ('wireframe' in sample) sample.wireframe = false;
  const { scene, camera } = studioFor(viewer);
  scene.environment = viewer.scene.environment;
  const mesh = new THREE.Mesh(geometry, sample);
  scene.add(mesh);
  const renderer = viewer.renderer;
  const previous = renderer.getRenderTarget();
  try {
    renderer.setRenderTarget(target);
    renderer.render(scene, camera);
    const pixels = new Uint8Array(size * size * 4);
    renderer.readRenderTargetPixels(target, 0, 0, size, size, pixels);
    canvas.width = canvas.height = size;
    const ctx = canvas.getContext('2d');
    const frame = ctx.createImageData(size, size);
    for (let y = 0; y < size; y++) {
      const offset = (size - 1 - y) * size * 4;
      frame.data.set(pixels.subarray(offset, offset + size * 4), y * size * 4);
    }
    ctx.putImageData(frame, 0, 0);
    canvas.setAttribute('aria-label', '材质球');
    return true;
  } finally {
    renderer.setRenderTarget(previous);
    target.dispose();
    geometry.dispose();
    sample.dispose();
    scene.remove(mesh);
    scene.environment = null;
  }
}
