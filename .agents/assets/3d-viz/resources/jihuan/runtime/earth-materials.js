import * as THREE from 'three';

/** Install the optical layers on a loaded Earth GLB. Input is the world direction toward the Sun. */
export function installEarthMaterials(root) {
  const surface = root.getObjectByName('EarthSurface');
  const clouds = root.getObjectByName('EarthClouds');
  const air = root.getObjectByName('EarthAtmosphere');
  if (!surface || !clouds || !air) throw new Error('Earth requires its surface, cloud and atmosphere shells');
  const sun = { value: new THREE.Vector3(.25, .45, .86).normalize() };
  const terrain = surface.material;
  const originalSurfaceHook = terrain.onBeforeCompile;
  terrain.onBeforeCompile = function (shader, renderer) {
    originalSurfaceHook.call(this, shader, renderer);
    shader.uniforms.earthSunDir = sun;
    shader.uniforms.earthCloudAlpha = { value: clouds.material.map };
    shader.vertexShader = 'varying vec3 earthWorldNormal;\n' + shader.vertexShader.replace(
      '#include <worldpos_vertex>',
      '#include <worldpos_vertex>\nearthWorldNormal = inverseTransformDirection(transformedNormal, viewMatrix);'
    );
    shader.fragmentShader = 'varying vec3 earthWorldNormal; uniform vec3 earthSunDir; uniform sampler2D earthCloudAlpha;\n' +
      shader.fragmentShader.replace('#include <emissivemap_fragment>', `
        #include <emissivemap_fragment>
        float earthNdotL = dot(normalize(earthWorldNormal), earthSunDir);
        float earthCloud = texture2D(earthCloudAlpha, vMapUv).a;
        totalEmissiveRadiance *= (1. - smoothstep(-.18, .05, earthNdotL)) * (1. - .72*earthCloud);
        diffuseColor.rgb *= 1. - .11 * earthCloud * smoothstep(-.05,.3,earthNdotL);
      `);
  };
  terrain.customProgramCacheKey = () => 'earth-surface-v1';
  terrain.needsUpdate = true;
  clouds.material.transparent = true;
  clouds.material.depthWrite = false;
  clouds.material.side = THREE.FrontSide;
  clouds.renderOrder = 1;
  // The portable shell remains usable with a standard glTF renderer in isolation.
  const portableShell = air.material;
  air.material = new THREE.ShaderMaterial({
    name: 'Earth atmospheric limb',
    uniforms: { earthSunDir: sun },
    transparent: true,
    depthWrite: false,
    side: THREE.FrontSide,
    vertexShader: `
      varying vec3 earthNormal;
      varying vec3 eyeDirection;
      void main() {
        vec4 world = modelMatrix * vec4(position, 1.);
        earthNormal = normalize(mat3(modelMatrix) * normal);
        eyeDirection = cameraPosition - world.xyz;
        gl_Position = projectionMatrix * viewMatrix * world;
      }
    `,
    fragmentShader: `
      uniform vec3 earthSunDir;
      varying vec3 earthNormal;
      varying vec3 eyeDirection;
      void main() {
        vec3 n = normalize(earthNormal);
        float day = dot(n, earthSunDir);
        float rim = 1. - max(dot(n, normalize(eyeDirection)), 0.);
        float sunlit = smoothstep(-.24, .4, day);
        float dusk = exp(-pow((day + .015) * 7., 2.));
        vec3 sky = mix(vec3(.022,.16,.62), vec3(.095,.42,1.), sunlit);
        sky = mix(sky, vec3(.85,.29,.095), dusk * .27);
        float opacity = (.055 + .67*sunlit + .13*dusk) * pow(rim, 3.7);
        gl_FragColor = vec4(sky, opacity);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }
    `
  });
  air.renderOrder = 2;
  portableShell.dispose();
  return function updateSun(direction) {
    if (direction.lengthSq() > 0) sun.value.copy(direction).normalize();
  };
}
