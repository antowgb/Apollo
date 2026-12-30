// Shader du trou noir.
const VERTEX = `
attribute vec2 aPos;
void main() {
  gl_Position = vec4(aPos, 0.0, 1.0);
}
`;
const FRAGMENT = `
precision highp float;
uniform vec2 uRes;
uniform float uTime;
uniform vec2 uOffset;
uniform float uScale;
uniform vec3 uColor;
uniform float uWarp;
uniform vec2 uPointer;
uniform float uPulse;

float hash21(vec2 p) {
  p = fract(p * vec2(123.34, 456.21));
  p += dot(p, p + 45.32);
  return fract(p.x * p.y);
}

float noise(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  vec2 u = f * f * (3.0 - 2.0 * f);
  return mix(
    mix(hash21(i + vec2(0.0, 0.0)), hash21(i + vec2(1.0, 0.0)), u.x),
    mix(hash21(i + vec2(0.0, 1.0)), hash21(i + vec2(1.0, 1.0)), u.x),
    u.y
  );
}

float fbm(vec2 p) {
  float v = 0.0;
  float a = 0.5;
  for (int i = 0; i < 3; i++) {
    v += a * noise(p);
    p *= 2.05;
    a *= 0.5;
  }
  return v;
}

float starLayer(vec2 uv, float scale, float thresh) {
  vec2 gv = fract(uv * scale) - 0.5;
  vec2 id = floor(uv * scale);
  float rnd = hash21(id);
  if (rnd < thresh) return 0.0;
  vec2 off = vec2(fract(rnd * 31.7) - 0.5, fract(rnd * 97.3) - 0.5) * 0.65;
  float d = length(gv - off);
  return smoothstep(0.085, 0.0, d) * (0.45 + 0.55 * fract(rnd * 13.1));
}

vec3 acesToneMap(vec3 x) {
  return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0);
}

void main() {
  vec2 uv = (gl_FragCoord.xy - 0.5 * uRes) / min(uRes.x, uRes.y);
  vec2 cUv = (uv - uOffset - uPointer * 0.014) / max(uScale, 0.35);

  const float cr = 0.990216;
  const float sr = -0.139543;
  vec2 rUv = vec2(cUv.x * cr - cUv.y * sr, cUv.x * sr + cUv.y * cr);

  float rSphere = length(rUv);
  vec2 dUv = vec2(rUv.x, (rUv.y + 0.012) * (5.8 + uPointer.y * 0.25) + rUv.x * (uPointer.x * 0.03));
  float rDisk = length(dUv);

  // Keplerian differential rotation & laminar plasma noise
  float tRot = uTime * (0.36 + uWarp * 1.15);
  float swirl = 1.75 / max(rDisk, 0.16) - tRot;
  float cs = cos(swirl), sn = sin(swirl);
  vec2 rotDisk = vec2(dUv.x * cs - dUv.y * sn, dUv.x * sn + dUv.y * cs);
  float plasma = fbm(rotDisk * 4.2);

  // Lensed halo flow around the photon sphere
  float haloAng = atan(rUv.y, rUv.x) - tRot * 0.55 + 1.4 / max(rSphere, 0.18);
  float haloNoise = fbm(vec2(rSphere * 7.5, haloAng * 2.2));

  // Subtle relativistic Doppler beaming (keeps ring visually balanced while nodding to spin)
  float doppler = clamp(1.0 + 0.08 * (-rUv.x / max(rSphere, 0.24)), 0.92, 1.08);

  // Pure event horizon shadow dead-center at (0, 0)
  float horizon = smoothstep(0.198, 0.212, rSphere);

  // Razor-thin critical photon ring (b_c)
  float photonRing = exp(-pow((rSphere - 0.211) * 48.0, 2.0)) * (0.86 + 0.08 * doppler);

  // Symmetrical upper & lower gravitationally lensed arches around the shadow
  float archTop = smoothstep(-0.02, 0.09, rUv.y) * exp(-pow((rSphere - 0.256) * 11.5, 2.0));
  float archBot = smoothstep(0.02, -0.09, rUv.y) * exp(-pow((rSphere - 0.250) * 12.0, 2.0)) * 0.78;
  float lensedArches = (archTop + archBot) * (0.58 + 0.55 * haloNoise) * doppler * horizon;

  // Sleek foreground equatorial accretion ribbon slicing across the equator
  float ringCore = exp(-pow((rDisk - 0.37) * 6.8, 2.0));
  float ringOuter = exp(-pow((rDisk - 0.54) * 3.4, 2.0)) * 0.28;
  float diskEnergy = (ringCore * (0.58 + 0.72 * plasma) + ringOuter * plasma) * doppler;
  float frontRibbon = smoothstep(0.03, -0.02, rUv.y) * smoothstep(-0.12, -0.04, rUv.y);
  float frontOverShadow = mix(horizon, 1.0, frontRibbon);
  diskEnergy *= frontOverShadow * smoothstep(0.16, 0.24, rDisk);

  // Einstein-lensed background starfield
  vec2 starUv = uv - uPointer * 0.018 - rUv * (0.028 / max(rSphere * rSphere, 0.055));
  float stars = starLayer(starUv, 18.0 - uWarp * 3.5, 0.942) + starLayer(starUv + 0.37, 29.0, 0.95) * 0.58;
  stars *= horizon;

  // Blackbody-inspired palette ramp
  vec3 warmCore = mix(uColor, vec3(1.0, 0.96, 0.90), 0.62);
  vec3 deepGlow = uColor * 0.82;
  vec3 col = vec3(0.008, 0.009, 0.014);

  col += mix(deepGlow, warmCore, clamp(lensedArches * 0.75, 0.0, 1.0)) * lensedArches * 1.15;
  col += warmCore * photonRing * 0.92;
  col += mix(deepGlow, warmCore, clamp(ringCore * doppler * 0.85, 0.0, 1.0)) * diskEnergy * 1.25;
  col += vec3(0.94, 0.95, 0.99) * stars * 0.74;

  // Whisper-subtle gravitational shimmer on app switch
  float pulseRing = exp(-pow((rSphere - (0.24 + (1.0 - uPulse) * 0.48)) * 9.5, 2.0)) * uPulse * 0.11;
  col += warmCore * pulseRing;

  col = acesToneMap(col);
  col = pow(col, vec3(0.95));
  gl_FragColor = vec4(col, 1.0);
}
`;
