// The gallery follows internal reflections through the cut stored in each GLB.
// Other glTF viewers still use its ordinary transmission and IOR materials.
function applyOptics(material, planes) {
  const count = planes.length / 4;
  material.customProgramCacheKey = () => 'cut-optics-' + count;
  material.onBeforeCompile = shader => {
    shader.uniforms.cutPlanes = { value: new Float32Array(planes) };
    shader.vertexShader = `
      varying vec3 cutPosition;
      varying mat3 cutToView;
    ` + shader.vertexShader.replace('#include <begin_vertex>', `
      #include <begin_vertex>
      cutPosition = position;
      cutToView = mat3(modelViewMatrix);
    `);
    shader.fragmentShader = `
      varying vec3 cutPosition;
      varying mat3 cutToView;
      uniform vec4 cutPlanes[${count}];
    ` + shader.fragmentShader.replace('#include <opaque_fragment>', `
      vec3 incident = normalize(inverse(cutToView) * -vViewPosition);
      vec3 faceNormal = normalize(cross(dFdx(cutPosition), dFdy(cutPosition)));
      faceNormal = faceforward(faceNormal, incident, faceNormal);
      vec3 ray = refract(incident, faceNormal, 1.0 / ior);
      vec3 hit = cutPosition;
      vec3 exitRay = ray;
      float opticalPath = 0.0;
      for (int bounce = 0; bounce < 7; ++bounce) {
        float nearest = 1e6;
        vec3 exitNormal = faceNormal;
        for (int j = 0; j < ${count}; ++j) {
          vec4 plane = cutPlanes[j];
          float rate = dot(plane.xyz, ray);
          if (rate > 0.00001) {
            float dist = (plane.w - dot(plane.xyz, hit)) / rate;
            if (dist > 0.0001 && dist < nearest) { nearest = dist; exitNormal = plane.xyz; }
          }
        }
        if (nearest > 100.0) break;
        hit += ray * nearest;
        opticalPath += nearest;
        exitRay = refract(ray, -exitNormal, ior);
        if (dot(exitRay, exitRay) > 0.01) break;
        ray = reflect(ray, exitNormal);
        exitRay = ray;
      }
      vec3 direction = inverseTransformDirection(normalize(cutToView * exitRay), viewMatrix);
      vec3 cutDirection = normalize(cutToView * exitRay);
      vec3 cutRadiance = getIBLRadiance(cutDirection, cutDirection, roughness);
      // Narrow stripboxes and black flags give the facets contrast as the stone turns.
      float a = atan(direction.z, direction.x);
      float strip = smoothstep(0.50, 0.78, sin(a * 5.0 + direction.y * 4.0));
      cutRadiance = cutRadiance * mix(0.18, 1.2, strip) + vec3(0.06 + 1.6 * strip);
      vec3 tint = pow(max(diffuseColor.rgb, vec3(0.001)), vec3(0.7 + 0.34 * opticalPath));
      float fresnel = 0.05 + 0.95 * pow(1.0 - abs(dot(-incident, faceNormal)), 5.0);
      outgoingLight = (1.0 - fresnel) * cutRadiance * tint +
        0.18 * reflectedLight.directSpecular + 0.65 * reflectedLight.indirectSpecular + totalEmissiveRadiance;
      #include <opaque_fragment>
    `);
  };
  material.needsUpdate = true;
}

export function createShowcase() {
  const backups = new Map();
  return {
    mount({ viewer }) {
      viewer._currentModel.traverse(object => {
        const material = object.material;
        if (!material?.userData.cutPlanes || backups.has(material)) return;
        backups.set(material, [material.onBeforeCompile, material.customProgramCacheKey]);
        applyOptics(material, material.userData.cutPlanes);
      });
    },
    getActions({ asset }) {
      const slug = asset.path.split('/').pop().replace(/\.glb$/, '');
      return [{ label: '影棚原图', onClick: () => window.open('./resources/jewelry/' + slug + '.png', '_blank', 'noopener') }];
    },
    dispose() {
      for (const [material, previous] of backups) {
        [material.onBeforeCompile, material.customProgramCacheKey] = previous;
        material.needsUpdate = true;
      }
      backups.clear();
    }
  };
}
