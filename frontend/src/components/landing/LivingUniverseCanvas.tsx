"use client";

import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { EarthStaticFallback } from "./EarthStaticFallback";

export type SensorSwathMode = "optical" | "sar";

interface LivingUniverseCanvasProps {
  /** Normalized 0..1 progress across the opening 3-act orbital scroll track */
  missionProgress: number;
  /** Normalized 0..1 progress across the entire landing page */
  pageProgress: number;
  sensorMode: SensorSwathMode;
  divingToEarth: boolean;
}

/* ============================================================================
   PROCEDURAL AEROSPACE TEXTURES (SOLAR CELLS, GOLD KAPTON MLI, SAR WAVEGUIDE)
   ============================================================================ */

function createSolarPanelTexture(): THREE.CanvasTexture {
  const canvas = document.createElement("canvas");
  canvas.width = 512;
  canvas.height = 512;
  const ctx = canvas.getContext("2d")!;

  const grad = ctx.createLinearGradient(0, 0, 512, 512);
  grad.addColorStop(0, "#0b223d");
  grad.addColorStop(0.5, "#153d6b");
  grad.addColorStop(1, "#0d2a4a");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 512, 512);

  const cols = 8;
  const rows = 16;
  const cw = 512 / cols;
  const ch = 512 / rows;

  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      ctx.fillStyle = (r + c) % 2 === 0 ? "rgba(42,110,176,0.2)" : "rgba(12,35,62,0.18)";
      ctx.fillRect(c * cw + 2, r * ch + 2, cw - 4, ch - 4);
      ctx.strokeStyle = "rgba(176, 218, 245, 0.24)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(c * cw + 3, r * ch + ch * 0.5);
      ctx.lineTo((c + 1) * cw - 3, r * ch + ch * 0.5);
      ctx.stroke();
    }
  }

  ctx.strokeStyle = "rgba(215, 236, 250, 0.6)";
  ctx.lineWidth = 2;
  for (let c = 0; c <= cols; c++) {
    ctx.beginPath();
    ctx.moveTo(c * cw, 0);
    ctx.lineTo(c * cw, 512);
    ctx.stroke();
  }
  ctx.strokeStyle = "rgba(195, 224, 244, 0.36)";
  ctx.lineWidth = 1.5;
  for (let r = 0; r <= rows; r++) {
    ctx.beginPath();
    ctx.moveTo(0, r * ch);
    ctx.lineTo(512, r * ch);
    ctx.stroke();
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

function createGoldFoilTexture(): THREE.CanvasTexture {
  const canvas = document.createElement("canvas");
  canvas.width = 256;
  canvas.height = 256;
  const ctx = canvas.getContext("2d")!;
  ctx.fillStyle = "#c89638";
  ctx.fillRect(0, 0, 256, 256);

  let seed = 7731;
  const rand = () => {
    seed = (seed * 1664525 + 1013904223) >>> 0;
    return seed / 4294967296;
  };
  for (let i = 0; i < 240; i++) {
    const x = rand() * 256;
    const y = rand() * 256;
    const s = 10 + rand() * 28;
    ctx.fillStyle =
      rand() > 0.55
        ? `rgba(255, 224, 138, ${0.15 + rand() * 0.22})`
        : `rgba(110, 72, 16, ${0.14 + rand() * 0.24})`;
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(x + (rand() - 0.5) * s, y + (rand() - 0.5) * s);
    ctx.lineTo(x + (rand() - 0.5) * s, y + (rand() - 0.5) * s);
    ctx.closePath();
    ctx.fill();
  }
  ctx.strokeStyle = "rgba(80, 52, 12, 0.34)";
  ctx.lineWidth = 1;
  for (let g = 32; g < 256; g += 32) {
    ctx.beginPath();
    ctx.moveTo(g, 0);
    ctx.lineTo(g, 256);
    ctx.moveTo(0, g);
    ctx.lineTo(256, g);
    ctx.stroke();
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

function createSarWaveguideTexture(): THREE.CanvasTexture {
  const canvas = document.createElement("canvas");
  canvas.width = 512;
  canvas.height = 128;
  const ctx = canvas.getContext("2d")!;
  ctx.fillStyle = "#182430";
  ctx.fillRect(0, 0, 512, 128);
  for (let i = 0; i < 16; i++) {
    const x = i * 32;
    ctx.fillStyle = i % 2 === 0 ? "#203242" : "#1a2936";
    ctx.fillRect(x + 2, 6, 28, 116);
    ctx.strokeStyle = "rgba(105, 214, 164, 0.36)";
    ctx.lineWidth = 1;
    ctx.strokeRect(x + 2, 6, 28, 116);
    ctx.fillStyle = "rgba(185, 220, 232, 0.25)";
    for (let y = 16; y < 114; y += 12) {
      ctx.fillRect(x + 6, y, 20, 2);
    }
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

/* ============================================================================
   CUSTOM GLSL DEEP-SPACE MILKY WAY & ASTRONOMICAL DUST DOME SHADER
   Physically inspired muted astronomical tones (no cartoon purple/neon).
   ============================================================================ */

const COSMO_DOME_VERTEX = /* glsl */ `
  varying vec3 vDir;
  void main() {
    vDir = normalize(position);
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

const COSMO_DOME_FRAGMENT = /* glsl */ `
  uniform float uTime;
  varying vec3 vDir;

  float hash(vec3 p) {
    p = fract(p * 0.3183099 + 0.1);
    p *= 17.0;
    return fract(p.x * p.y * p.z * (p.x + p.y + p.z));
  }

  float noise(vec3 x) {
    vec3 i = floor(x);
    vec3 f = fract(x);
    f = f * f * (3.0 - 2.0 * f);
    return mix(
      mix(mix(hash(i + vec3(0,0,0)), hash(i + vec3(1,0,0)), f.x),
          mix(hash(i + vec3(0,1,0)), hash(i + vec3(1,1,0)), f.x), f.y),
      mix(mix(hash(i + vec3(0,0,1)), hash(i + vec3(1,0,1)), f.x),
          mix(hash(i + vec3(0,1,1)), hash(i + vec3(1,1,1)), f.x), f.y),
      f.z
    );
  }

  float fbm(vec3 p) {
    float v = 0.0;
    float a = 0.5;
    for (int i = 0; i < 4; i++) {
      v += a * noise(p);
      p = p * 2.06 + vec3(11.3, 4.7, 8.1);
      a *= 0.5;
    }
    return v;
  }

  void main() {
    vec3 d = normalize(vDir);

    // Tilted galactic plane normal (diagonally framing deep space)
    vec3 galacticNormal = normalize(vec3(0.36, 0.84, 0.41));
    float planeDist = abs(dot(d, galacticNormal));
    float band = exp(-pow(planeDist * 3.8, 2.0));

    // Multi-octave astronomical dust clouds + dark rift lanes with gentle cosmic drift
    float cloudA = fbm(d * 4.5 + vec3(uTime * 0.0018, uTime * 0.0035, 0.0));
    float cloudB = fbm(d * 9.5 + vec3(3.1 - uTime * 0.0012, -1.7, 2.2));
    float darkRift = smoothstep(0.36, 0.72, fbm(d * 6.8 + vec3(7.2, 1.4, -3.5)));

    // Realistic deep-space base (#04070D)
    vec3 baseSpace = vec3(0.014, 0.025, 0.048);

    // Subtle cool-blue outer galactic halo + muted warm-gold unresolved star core
    vec3 outerMilky = vec3(0.062, 0.122, 0.205) * band * cloudA * 1.22;
    vec3 warmCore = vec3(0.125, 0.115, 0.102) * band * smoothstep(0.42, 0.86, cloudB) * 0.72;
    vec3 faintNebula = vec3(0.036, 0.080, 0.132) * smoothstep(0.55, 0.88, cloudA) * 0.62;

    // Interstellar dust absorption along galactic core
    float dustMask = 1.0 - band * darkRift * 0.58;
    vec3 col = baseSpace + (outerMilky + warmCore) * dustMask + faintNebula;

    gl_FragColor = vec4(col, 1.0);
  }
`;

/* ============================================================================
   CUSTOM GLSL TWINKLING MULTI-DEPTH PHYSICAL STARFIELD SHADER
   ============================================================================ */

const STAR_VERTEX_SHADER = /* glsl */ `
  attribute float aSize;
  attribute float aPhase;
  attribute vec3 aColor;
  uniform float uTime;
  uniform float uPixelRatio;

  varying vec3 vColor;
  varying float vTwinkle;

  void main() {
    vColor = aColor;
    // Gentle, realistic astronomical scintillation
    vTwinkle = 0.76 + 0.24 * sin(uTime * 1.35 + aPhase);
    vec4 mvPos = modelViewMatrix * vec4(position, 1.0);
    gl_PointSize = clamp(aSize * uPixelRatio * (46.0 / max(-mvPos.z, 1.0)), 1.0, 5.5);
    gl_Position = projectionMatrix * mvPos;
  }
`;

const STAR_FRAGMENT_SHADER = /* glsl */ `
  varying vec3 vColor;
  varying float vTwinkle;

  void main() {
    vec2 p = gl_PointCoord - vec2(0.5);
    float d = length(p);
    if (d > 0.5) discard;
    float core = exp(-d * d * 28.0);
    float halo = exp(-d * 4.5) * 0.35;
    float alpha = clamp((core + halo) * vTwinkle, 0.0, 1.0);
    gl_FragColor = vec4(vColor, alpha);
  }
`;

/* ============================================================================
   CUSTOM GLSL EARTH, CLOUDS, ATMOSPHERE & SUNRISE SHADERS
   ============================================================================ */

const EARTH_VERTEX_SHADER = /* glsl */ `
  varying vec2 vUv;
  varying vec3 vNormalWorld;
  varying vec3 vViewDir;

  void main() {
    vUv = uv;
    vec4 worldPos = modelMatrix * vec4(position, 1.0);
    vNormalWorld = normalize(mat3(modelMatrix) * normal);
    vViewDir = normalize(cameraPosition - worldPos.xyz);
    gl_Position = projectionMatrix * viewMatrix * worldPos;
  }
`;

const EARTH_FRAGMENT_SHADER = /* glsl */ `
  uniform sampler2D uDayMap;
  uniform sampler2D uNightMap;
  uniform sampler2D uSpecularMap;
  uniform sampler2D uNormalMap;
  uniform sampler2D uCloudMap;
  uniform vec3 uSunDir;
  uniform float uCloudOffset;

  varying vec2 vUv;
  varying vec3 vNormalWorld;
  varying vec3 vViewDir;

  void main() {
    vec3 N = normalize(vNormalWorld);
    vec3 V = normalize(vViewDir);
    vec3 L = normalize(uSunDir);

    vec3 mapN = texture2D(uNormalMap, vUv).xyz * 2.0 - 1.0;
    vec3 bumpedN = normalize(N + vec3(mapN.x, mapN.y, 0.0) * 0.11);

    float ndotlRaw = dot(N, L);
    float ndotl = dot(bumpedN, L);

    float dayMix = smoothstep(-0.14, 0.22, ndotlRaw);
    float twilight = exp(-pow((ndotlRaw + 0.025) * 8.0, 2.0));

    vec3 dayColor = texture2D(uDayMap, vUv).rgb;
    vec3 nightColor = texture2D(uNightMap, vUv).rgb;
    float specMask = texture2D(uSpecularMap, vUv).r;

    vec2 cloudShadowUv = vec2(fract(vUv.x + uCloudOffset + 0.0026), clamp(vUv.y - 0.0018, 0.001, 0.999));
    float cloudShadow = texture2D(uCloudMap, cloudShadowUv).a * 0.26 * smoothstep(0.0, 0.35, ndotlRaw);

    dayColor = pow(dayColor, vec3(1.01)) * 1.2;

    float diffuse = max(ndotl, 0.0);
    vec3 litDay = dayColor * (0.045 + 1.14 * pow(diffuse, 0.84)) * (1.0 - cloudShadow);

    vec3 H = normalize(L + V);
    float spec = pow(max(dot(bumpedN, H), 0.0), 82.0) * specMask * smoothstep(0.05, 0.45, ndotlRaw);
    litDay += vec3(0.82, 0.94, 1.0) * spec * 0.36;

    vec3 twilightTint = vec3(0.92, 0.48, 0.22) * twilight * 0.24;

    float nightMask = 1.0 - smoothstep(-0.16, 0.08, ndotlRaw);
    vec3 cityLights = pow(nightColor, vec3(1.04)) * vec3(1.6, 1.18, 0.72) * nightMask * 2.45;
    vec3 ambientNight = dayColor * vec3(0.024, 0.042, 0.072) * (1.0 - dayMix);

    vec3 surface = mix(ambientNight + cityLights, litDay, dayMix) + twilightTint;

    float fresnel = pow(1.0 - max(dot(N, V), 0.0), 2.9);
    float sunRimWeight = smoothstep(-0.32, 0.54, ndotlRaw);
    vec3 rimColor = mix(vec3(0.18, 0.46, 0.82), vec3(0.545, 0.847, 0.968), sunRimWeight);
    surface += rimColor * fresnel * (0.18 + 0.8 * sunRimWeight);

    gl_FragColor = vec4(surface, 1.0);
  }
`;

const CLOUDS_VERTEX_SHADER = /* glsl */ `
  varying vec2 vUv;
  varying vec3 vNormalWorld;
  void main() {
    vUv = uv;
    vec4 worldPos = modelMatrix * vec4(position, 1.0);
    vNormalWorld = normalize(mat3(modelMatrix) * normal);
    gl_Position = projectionMatrix * viewMatrix * worldPos;
  }
`;

const CLOUDS_FRAGMENT_SHADER = /* glsl */ `
  uniform sampler2D uCloudMap;
  uniform vec3 uSunDir;
  varying vec2 vUv;
  varying vec3 vNormalWorld;

  void main() {
    vec4 cloudTex = texture2D(uCloudMap, vUv);
    float alpha = smoothstep(0.03, 0.96, cloudTex.a) * 0.58;
    if (alpha < 0.008) discard;

    vec3 N = normalize(vNormalWorld);
    vec3 L = normalize(uSunDir);
    float ndotl = dot(N, L);
    float dayShade = smoothstep(-0.15, 0.34, ndotl);
    float twilight = exp(-pow((ndotl + 0.02) * 7.0, 2.0));

    vec3 cloudColor = mix(vec3(0.04, 0.08, 0.14), vec3(0.97, 0.99, 1.0), dayShade);
    cloudColor += vec3(0.76, 0.46, 0.24) * twilight * 0.24;
    gl_FragColor = vec4(cloudColor, alpha * (0.15 + 0.85 * dayShade));
  }
`;

const ATMOSPHERE_VERTEX_SHADER = /* glsl */ `
  varying vec3 vNormalWorld;
  varying vec3 vViewDir;
  void main() {
    vec4 worldPos = modelMatrix * vec4(position, 1.0);
    vNormalWorld = normalize(mat3(modelMatrix) * normal);
    vViewDir = normalize(cameraPosition - worldPos.xyz);
    gl_Position = projectionMatrix * viewMatrix * worldPos;
  }
`;

const ATMOSPHERE_FRAGMENT_SHADER = /* glsl */ `
  uniform vec3 uSunDir;
  varying vec3 vNormalWorld;
  varying vec3 vViewDir;

  void main() {
    vec3 N = normalize(vNormalWorld);
    vec3 V = normalize(vViewDir);
    vec3 L = normalize(uSunDir);

    float viewDot = dot(-N, V);
    float halo = pow(clamp(0.75 - viewDot, 0.0, 1.0), 3.4);
    float sunFactor = smoothstep(-0.34, 0.68, dot(N, L));

    float sunrisePeak = pow(max(dot(N, L), 0.0), 4.8) * halo;
    vec3 scatterColor = mix(vec3(0.16, 0.44, 0.8), vec3(0.545, 0.847, 0.968), sunFactor);
    scatterColor += vec3(1.0, 0.92, 0.78) * sunrisePeak * 0.64;

    float alpha = halo * (0.16 + 0.94 * sunFactor);
    gl_FragColor = vec4(scatterColor, alpha);
  }
`;

const SUNRISE_FLARE_VERTEX = /* glsl */ `
  varying vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

const SUNRISE_FLARE_FRAGMENT = /* glsl */ `
  uniform float uIntensity;
  varying vec2 vUv;
  void main() {
    vec2 p = vUv * 2.0 - 1.0;
    float d = length(p);
    float core = exp(-d * 6.8) * 0.9;
    float halo = exp(-d * 2.3) * 0.44;
    float streak = exp(-abs(p.y) * 14.0) * exp(-abs(p.x) * 2.0) * 0.34;
    float total = (core + halo + streak) * uIntensity;
    if (total < 0.004) discard;
    vec3 col = mix(vec3(0.545, 0.847, 0.968), vec3(1.0, 0.96, 0.86), clamp(core * 1.45, 0.0, 1.0));
    gl_FragColor = vec4(col, clamp(total, 0.0, 1.0));
  }
`;

/* ============================================================================
   COSMIC SCENE COMPONENTS
   ============================================================================ */

function LivingCosmosDome({ reducedMotion }: { reducedMotion: boolean }) {
  const meshRef = useRef<THREE.Mesh>(null);
  const material = useMemo(
    () =>
      new THREE.ShaderMaterial({
        vertexShader: COSMO_DOME_VERTEX,
        fragmentShader: COSMO_DOME_FRAGMENT,
        side: THREE.BackSide,
        depthWrite: false,
        uniforms: { uTime: { value: 0 } },
      }),
    []
  );

  useEffect(() => () => material.dispose(), [material]);

  useFrame((state, delta) => {
    if (reducedMotion) return;
    material.uniforms.uTime.value = state.clock.elapsedTime;
    if (meshRef.current) {
      meshRef.current.rotation.y += Math.min(delta, 0.05) * 0.0032;
    }
  });

  return (
    <mesh ref={meshRef} material={material}>
      <sphereGeometry args={[92, 32, 32]} />
    </mesh>
  );
}

function LivingStarfield({ reducedMotion }: { reducedMotion: boolean }) {
  const pointsRef = useRef<THREE.Points>(null);
  const { gl } = useThree();

  const { geometry, material } = useMemo(() => {
    const count = 2100;
    const positions = new Float32Array(count * 3);
    const colors = new Float32Array(count * 3);
    const sizes = new Float32Array(count);
    const phases = new Float32Array(count);

    let seed = 42193;
    const rand = () => {
      seed = (seed * 1664525 + 1013904223) >>> 0;
      return seed / 4294967296;
    };

    for (let i = 0; i < count; i++) {
      // Cluster ~45% of stars subtly along the tilted galactic plane for astronomical authenticity
      const inBand = i < count * 0.45;
      const theta = rand() * Math.PI * 2;
      const phi = inBand
        ? Math.PI * 0.5 + (rand() - 0.5) * 0.42
        : Math.acos(2 * rand() - 1);
      const r = 18 + rand() * 58;

      let x = r * Math.sin(phi) * Math.cos(theta);
      let y = r * Math.cos(phi);
      let z = r * Math.sin(phi) * Math.sin(theta);

      // Tilt galactic cluster plane to align with Milky Way dome
      if (inBand) {
        const tilt = 0.56;
        const ny = y * Math.cos(tilt) - x * Math.sin(tilt);
        const nx = y * Math.sin(tilt) + x * Math.cos(tilt);
        x = nx;
        y = ny;
      }

      positions[i * 3] = x;
      positions[i * 3 + 1] = y;
      positions[i * 3 + 2] = z;

      // Physically inspired stellar spectral classes (O/B, A/F, G/K, M)
      const spec = rand();
      const mag = 0.42 + Math.pow(rand(), 2.2) * 0.58;
      if (spec < 0.22) {
        colors[i * 3] = 0.72 * mag;
        colors[i * 3 + 1] = 0.88 * mag;
        colors[i * 3 + 2] = 1.0 * mag;
      } else if (spec < 0.72) {
        colors[i * 3] = 0.93 * mag;
        colors[i * 3 + 1] = 0.96 * mag;
        colors[i * 3 + 2] = 1.0 * mag;
      } else if (spec < 0.92) {
        colors[i * 3] = 1.0 * mag;
        colors[i * 3 + 1] = 0.92 * mag;
        colors[i * 3 + 2] = 0.76 * mag;
      } else {
        colors[i * 3] = 1.0 * mag;
        colors[i * 3 + 1] = 0.78 * mag;
        colors[i * 3 + 2] = 0.62 * mag;
      }

      sizes[i] = 1.1 + Math.pow(rand(), 4.2) * 3.2;
      phases[i] = rand() * Math.PI * 2;
    }

    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    geo.setAttribute("aColor", new THREE.BufferAttribute(colors, 3));
    geo.setAttribute("aSize", new THREE.BufferAttribute(sizes, 1));
    geo.setAttribute("aPhase", new THREE.BufferAttribute(phases, 1));

    const mat = new THREE.ShaderMaterial({
      vertexShader: STAR_VERTEX_SHADER,
      fragmentShader: STAR_FRAGMENT_SHADER,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      uniforms: {
        uTime: { value: 0 },
        uPixelRatio: { value: Math.min(gl.getPixelRatio(), 1.5) },
      },
    });
    return { geometry: geo, material: mat };
  }, [gl]);

  useEffect(() => {
    return () => {
      geometry.dispose();
      material.dispose();
    };
  }, [geometry, material]);

  useFrame((state, delta) => {
    if (reducedMotion) return;
    material.uniforms.uTime.value = state.clock.elapsedTime;
    if (pointsRef.current) {
      const dt = Math.min(delta, 0.05);
      pointsRef.current.rotation.y += dt * 0.0045;
      pointsRef.current.rotation.x += dt * 0.0012;
    }
  });

  return <points ref={pointsRef} geometry={geometry} material={material} />;
}

/**
 * Restrained occasional background micro-meteor gliding across deep space
 * once every ~14 seconds. Disabled automatically under prefers-reduced-motion.
 */
function AmbientMeteor({ reducedMotion }: { reducedMotion: boolean }) {
  const meshRef = useRef<THREE.Mesh>(null);
  const matRef = useRef<THREE.MeshBasicMaterial>(null);

  useFrame((state) => {
    if (!meshRef.current || !matRef.current) return;
    if (reducedMotion) {
      meshRef.current.visible = false;
      return;
    }
    const cycle = state.clock.elapsedTime % 14.5;
    if (cycle < 1.1) {
      const t = cycle / 1.1;
      meshRef.current.visible = true;
      meshRef.current.position.set(-14 + t * 24, 9.5 - t * 6.5, -24);
      matRef.current.opacity = Math.sin(t * Math.PI) * 0.58;
    } else {
      meshRef.current.visible = false;
    }
  });

  return (
    <mesh ref={meshRef} rotation={[0, 0, -0.26]} visible={false}>
      <planeGeometry args={[2.1, 0.022]} />
      <meshBasicMaterial
        ref={matRef}
        color="#d8f2ff"
        transparent
        opacity={0}
        blending={THREE.AdditiveBlending}
        depthWrite={false}
      />
    </mesh>
  );
}

function SignatureSatellite({
  missionProgressRef,
  pageProgressRef,
  sensorMode,
  reducedMotion,
}: {
  missionProgressRef: React.MutableRefObject<number>;
  pageProgressRef: React.MutableRefObject<number>;
  sensorMode: SensorSwathMode;
  reducedMotion: boolean;
}) {
  const groupRef = useRef<THREE.Group>(null);
  const swathMaterialRef = useRef<THREE.MeshBasicMaterial>(null);
  const swathWireMaterialRef = useRef<THREE.LineBasicMaterial>(null);
  const scanBarRef = useRef<THREE.Mesh>(null);
  const footprintRef = useRef<THREE.LineLoop>(null);

  const {
    solarTex,
    goldTex,
    sarTex,
    swathConeGeo,
    swathEdgesGeo,
    footprintGeo,
    orbitLineObj,
    orbitGeo,
    orbitMat,
  } = useMemo(() => {
    const sTex = createSolarPanelTexture();
    const gTex = createGoldFoilTexture();
    const rTex = createSarWaveguideTexture();

    const cone = new THREE.CylinderGeometry(0.045, 0.46, 0.98, 4, 1, true);
    cone.rotateY(Math.PI / 4);
    cone.translate(0, -0.54, 0);
    const edges = new THREE.EdgesGeometry(cone);

    const fpHalf = 0.325;
    const fpGeo = new THREE.BufferGeometry().setFromPoints([
      new THREE.Vector3(-fpHalf, -1.03, -fpHalf),
      new THREE.Vector3(fpHalf, -1.03, -fpHalf),
      new THREE.Vector3(fpHalf, -1.03, fpHalf),
      new THREE.Vector3(-fpHalf, -1.03, fpHalf),
    ]);

    const pts: THREE.Vector3[] = [];
    const r = 1.245;
    for (let i = 0; i <= 140; i++) {
      const a = (i / 140) * Math.PI * 2;
      pts.push(
        new THREE.Vector3(
          Math.cos(a) * r * 0.92,
          Math.sin(a) * r * 0.98,
          Math.sin(a) * r * 0.34
        )
      );
    }
    const oGeo = new THREE.BufferGeometry().setFromPoints(pts);
    const oMat = new THREE.LineBasicMaterial({
      color: "#8BD8F7",
      transparent: true,
      opacity: 0.32,
      depthWrite: false,
    });
    return {
      solarTex: sTex,
      goldTex: gTex,
      sarTex: rTex,
      swathConeGeo: cone,
      swathEdgesGeo: edges,
      footprintGeo: fpGeo,
      orbitLineObj: new THREE.Line(oGeo, oMat),
      orbitGeo: oGeo,
      orbitMat: oMat,
    };
  }, []);

  useEffect(() => {
    return () => {
      solarTex.dispose();
      goldTex.dispose();
      sarTex.dispose();
      swathConeGeo.dispose();
      swathEdgesGeo.dispose();
      footprintGeo.dispose();
      orbitGeo.dispose();
      orbitMat.dispose();
    };
  }, [
    solarTex,
    goldTex,
    sarTex,
    swathConeGeo,
    swathEdgesGeo,
    footprintGeo,
    orbitGeo,
    orbitMat,
  ]);

  const swathColor = sensorMode === "optical" ? "#8BD8F7" : "#69D6A4";

  useFrame((state) => {
    const p = missionProgressRef.current;
    const pg = pageProgressRef.current;
    const act2Focus =
      THREE.MathUtils.smoothstep(p, 0.2, 0.42) *
      (1.0 - THREE.MathUtils.smoothstep(p, 0.72, 0.9));

    if (groupRef.current) {
      // Hide satellite gracefully during final low-orbit sunrise horizon so Earth limb is pure
      groupRef.current.visible = pg < 0.84;
      const t = reducedMotion ? 0 : state.clock.elapsedTime;
      const a = 1.98 - (p - 0.5) * 0.24 + (reducedMotion ? 0 : Math.sin(t * 0.35) * 0.016);
      const r = 1.245;
      groupRef.current.position.set(
        Math.cos(a) * r * 0.92,
        Math.sin(a) * r * 0.98,
        Math.sin(a) * r * 0.34
      );
      const nadirDir = groupRef.current.position.clone().normalize().negate();
      const quat = new THREE.Quaternion().setFromUnitVectors(
        new THREE.Vector3(0, -1, 0),
        nadirDir
      );
      groupRef.current.quaternion.copy(quat);
      groupRef.current.rotateY(0.64);
      groupRef.current.rotateZ(-0.1);
      groupRef.current.scale.setScalar(0.18 + act2Focus * 0.18);
    }

    if (swathMaterialRef.current) {
      swathMaterialRef.current.opacity = 0.02 + act2Focus * 0.14;
    }
    if (swathWireMaterialRef.current) {
      swathWireMaterialRef.current.opacity = 0.1 + act2Focus * 0.7;
    }
    if (footprintRef.current) {
      footprintRef.current.visible = act2Focus > 0.15;
    }
    if (scanBarRef.current) {
      const sweep = reducedMotion ? 0 : Math.sin(state.clock.elapsedTime * 1.65) * 0.26;
      scanBarRef.current.position.z = sweep;
      scanBarRef.current.visible = act2Focus > 0.14;
    }
  });

  return (
    <group>
      <primitive object={orbitLineObj} />
      <group ref={groupRef} position={[-0.45, 1.12, 0.38]} scale={0.34}>
        <mesh>
          <boxGeometry args={[0.38, 0.28, 0.48]} />
          <meshStandardMaterial
            color="#d8e3ee"
            emissive="#1a293a"
            emissiveIntensity={0.35}
            metalness={0.78}
            roughness={0.26}
          />
        </mesh>
        <mesh position={[0, 0.01, 0.246]}>
          <boxGeometry args={[0.34, 0.23, 0.014]} />
          <meshStandardMaterial
            map={goldTex}
            emissive="#54380c"
            emissiveIntensity={0.36}
            metalness={0.86}
            roughness={0.28}
          />
        </mesh>
        <mesh position={[0, 0.01, -0.246]}>
          <boxGeometry args={[0.34, 0.23, 0.014]} />
          <meshStandardMaterial
            map={goldTex}
            emissive="#47300a"
            emissiveIntensity={0.32}
            metalness={0.84}
            roughness={0.3}
          />
        </mesh>
        <mesh position={[0.194, 0.01, 0]}>
          <boxGeometry args={[0.014, 0.21, 0.38]} />
          <meshStandardMaterial
            map={goldTex}
            emissive="#4c340b"
            emissiveIntensity={0.32}
            metalness={0.85}
            roughness={0.28}
          />
        </mesh>
        <mesh position={[-0.194, 0.01, 0]}>
          <boxGeometry args={[0.014, 0.19, 0.34]} />
          <meshStandardMaterial
            color="#eef5fb"
            emissive="#243a4d"
            emissiveIntensity={0.28}
            metalness={0.9}
            roughness={0.18}
          />
        </mesh>
        <mesh position={[0, -0.165, 0.07]}>
          <boxGeometry args={[0.26, 0.085, 0.28]} />
          <meshStandardMaterial color="#182534" metalness={0.55} roughness={0.42} />
        </mesh>
        <mesh position={[0, -0.22, 0.07]}>
          <cylinderGeometry args={[0.062, 0.082, 0.07, 24]} />
          <meshStandardMaterial color="#101a26" metalness={0.75} roughness={0.28} />
        </mesh>
        <mesh position={[0, -0.256, 0.07]} rotation={[Math.PI / 2, 0, 0]}>
          <ringGeometry args={[0.056, 0.072, 24]} />
          <meshStandardMaterial color="#c8d8e8" metalness={0.92} roughness={0.15} />
        </mesh>
        <mesh position={[0, -0.254, 0.07]} rotation={[Math.PI / 2, 0, 0]}>
          <circleGeometry args={[0.055, 24]} />
          <meshBasicMaterial color="#8BD8F7" transparent opacity={0.92} />
        </mesh>
        <mesh position={[0, -0.18, -0.29]} rotation={[0.16, 0, 0]}>
          <boxGeometry args={[0.82, 0.022, 0.16]} />
          <meshStandardMaterial
            map={sarTex}
            emissive={sensorMode === "sar" ? "#1d6e5c" : "#10222f"}
            emissiveIntensity={sensorMode === "sar" ? 0.65 : 0.2}
            metalness={0.72}
            roughness={0.28}
          />
        </mesh>
        <group position={[0.1, 0.19, -0.09]} rotation={[0.32, 0, -0.22]}>
          <mesh>
            <cylinderGeometry args={[0.095, 0.018, 0.048, 24]} />
            <meshStandardMaterial
              color="#e6eff7"
              emissive="#1e3044"
              emissiveIntensity={0.25}
              metalness={0.84}
              roughness={0.22}
            />
          </mesh>
          <mesh position={[0, 0.045, 0]}>
            <cylinderGeometry args={[0.008, 0.008, 0.06, 8]} />
            <meshStandardMaterial color="#9eb4c8" metalness={0.9} roughness={0.2} />
          </mesh>
        </group>
        <mesh position={[-0.12, 0.175, 0.12]} rotation={[-0.42, 0, 0.34]}>
          <cylinderGeometry args={[0.024, 0.014, 0.08, 12]} />
          <meshStandardMaterial color="#304154" metalness={0.78} roughness={0.3} />
        </mesh>
        <mesh position={[0.28, 0, 0]}>
          <boxGeometry args={[0.22, 0.024, 0.036]} />
          <meshStandardMaterial color="#b4c8dc" metalness={0.9} roughness={0.2} />
        </mesh>
        <mesh position={[-0.28, 0, 0]}>
          <boxGeometry args={[0.22, 0.024, 0.036]} />
          <meshStandardMaterial color="#b4c8dc" metalness={0.9} roughness={0.2} />
        </mesh>
        {[0.6, 0.99, 1.38].map((x) => (
          <group key={x} position={[x, 0, 0]} rotation={[0.28, 0, 0]}>
            <mesh>
              <boxGeometry args={[0.37, 0.014, 0.42]} />
              <meshStandardMaterial
                map={solarTex}
                emissive="#103457"
                emissiveIntensity={0.45}
                metalness={0.72}
                roughness={0.18}
              />
            </mesh>
            <mesh position={[0, 0.009, 0]}>
              <boxGeometry args={[0.38, 0.004, 0.02]} />
              <meshStandardMaterial color="#c4d6e8" metalness={0.92} roughness={0.16} />
            </mesh>
          </group>
        ))}
        {[-0.6, -0.99, -1.38].map((x) => (
          <group key={x} position={[x, 0, 0]} rotation={[0.28, 0, 0]}>
            <mesh>
              <boxGeometry args={[0.37, 0.014, 0.42]} />
              <meshStandardMaterial
                map={solarTex}
                emissive="#103457"
                emissiveIntensity={0.45}
                metalness={0.72}
                roughness={0.18}
              />
            </mesh>
            <mesh position={[0, 0.009, 0]}>
              <boxGeometry args={[0.38, 0.004, 0.02]} />
              <meshStandardMaterial color="#c4d6e8" metalness={0.92} roughness={0.16} />
            </mesh>
          </group>
        ))}

        <mesh geometry={swathConeGeo}>
          <meshBasicMaterial
            ref={swathMaterialRef}
            color={swathColor}
            transparent
            opacity={0.05}
            side={THREE.DoubleSide}
            depthWrite={false}
          />
        </mesh>
        <lineSegments geometry={swathEdgesGeo}>
          <lineBasicMaterial
            ref={swathWireMaterialRef}
            color={swathColor}
            transparent
            opacity={0.2}
            depthWrite={false}
          />
        </lineSegments>
        <lineLoop ref={footprintRef} geometry={footprintGeo}>
          <lineBasicMaterial color={swathColor} transparent opacity={0.85} />
        </lineLoop>
        <mesh ref={scanBarRef} position={[0, -1.02, 0]}>
          <boxGeometry args={[0.62, 0.007, 0.018]} />
          <meshBasicMaterial color={swathColor} transparent opacity={0.88} />
        </mesh>
      </group>
    </group>
  );
}

interface UniverseSceneProps {
  missionProgressRef: React.MutableRefObject<number>;
  pageProgressRef: React.MutableRefObject<number>;
  divingRef: React.MutableRefObject<boolean>;
  pointerRef: React.MutableRefObject<{ x: number; y: number }>;
  sensorMode: SensorSwathMode;
  reducedMotion: boolean;
  isMobile: boolean;
  onTexturesReady: () => void;
}

function UniverseScene({
  missionProgressRef,
  pageProgressRef,
  divingRef,
  pointerRef,
  sensorMode,
  reducedMotion,
  isMobile,
  onTexturesReady,
}: UniverseSceneProps) {
  const planetGroupRef = useRef<THREE.Group>(null);
  const earthMeshRef = useRef<THREE.Mesh>(null);
  const cloudMeshRef = useRef<THREE.Mesh>(null);
  const sunriseRef = useRef<THREE.Mesh>(null);
  const { camera, gl } = useThree();

  const sunDirection = useMemo(
    () => new THREE.Vector3(-0.86, 0.26, 0.44).normalize(),
    []
  );

  const textures = useMemo(() => {
    const loader = new THREE.TextureLoader();
    let loaded = 0;
    const bumpReady = () => {
      loaded += 1;
      if (loaded >= 3) onTexturesReady();
    };
    const dayMap = loader.load("/textures/earth/earth_day_2048.jpg", bumpReady);
    const nightMap = loader.load("/textures/earth/earth_night_2048.jpg", bumpReady);
    const cloudMap = loader.load("/textures/earth/earth_clouds_1024.png", bumpReady);
    const normalMap = loader.load("/textures/earth/earth_normal_2048.jpg");
    const specularMap = loader.load("/textures/earth/earth_specular_2048.jpg");

    const maxAniso = Math.min(gl.capabilities.getMaxAnisotropy(), 8);
    [dayMap, nightMap, cloudMap, normalMap, specularMap].forEach((tex) => {
      tex.anisotropy = maxAniso;
      tex.wrapS = THREE.RepeatWrapping;
      tex.wrapT = THREE.ClampToEdgeWrapping;
    });
    dayMap.colorSpace = THREE.SRGBColorSpace;
    nightMap.colorSpace = THREE.SRGBColorSpace;
    return { dayMap, nightMap, cloudMap, normalMap, specularMap };
  }, [gl, onTexturesReady]);

  const earthMaterial = useMemo(
    () =>
      new THREE.ShaderMaterial({
        vertexShader: EARTH_VERTEX_SHADER,
        fragmentShader: EARTH_FRAGMENT_SHADER,
        uniforms: {
          uDayMap: { value: textures.dayMap },
          uNightMap: { value: textures.nightMap },
          uSpecularMap: { value: textures.specularMap },
          uNormalMap: { value: textures.normalMap },
          uCloudMap: { value: textures.cloudMap },
          uSunDir: { value: sunDirection },
          uCloudOffset: { value: 0 },
        },
      }),
    [textures, sunDirection]
  );

  const cloudMaterial = useMemo(
    () =>
      new THREE.ShaderMaterial({
        vertexShader: CLOUDS_VERTEX_SHADER,
        fragmentShader: CLOUDS_FRAGMENT_SHADER,
        transparent: true,
        depthWrite: false,
        uniforms: {
          uCloudMap: { value: textures.cloudMap },
          uSunDir: { value: sunDirection },
        },
      }),
    [textures, sunDirection]
  );

  const atmosphereMaterial = useMemo(
    () =>
      new THREE.ShaderMaterial({
        vertexShader: ATMOSPHERE_VERTEX_SHADER,
        fragmentShader: ATMOSPHERE_FRAGMENT_SHADER,
        transparent: true,
        depthWrite: false,
        side: THREE.BackSide,
        blending: THREE.AdditiveBlending,
        uniforms: { uSunDir: { value: sunDirection } },
      }),
    [sunDirection]
  );

  const sunriseMaterial = useMemo(
    () =>
      new THREE.ShaderMaterial({
        vertexShader: SUNRISE_FLARE_VERTEX,
        fragmentShader: SUNRISE_FLARE_FRAGMENT,
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
        uniforms: { uIntensity: { value: 0.74 } },
      }),
    []
  );

  useEffect(() => {
    return () => {
      textures.dayMap.dispose();
      textures.nightMap.dispose();
      textures.cloudMap.dispose();
      textures.normalMap.dispose();
      textures.specularMap.dispose();
      earthMaterial.dispose();
      cloudMaterial.dispose();
      atmosphereMaterial.dispose();
      sunriseMaterial.dispose();
    };
  }, [textures, earthMaterial, cloudMaterial, atmosphereMaterial, sunriseMaterial]);

  const baseRotationY = -2.02;
  const lookTargetRef = useRef(new THREE.Vector3(0.4, -0.05, 0));

  useFrame((state, delta) => {
    const dt = Math.min(delta, 0.05);
    const t = reducedMotion ? 0 : state.clock.elapsedTime;
    const mp = missionProgressRef.current;
    const pg = pageProgressRef.current;
    const diving = divingRef.current;

    if (earthMeshRef.current && !reducedMotion) {
      earthMeshRef.current.rotation.y += dt * 0.02;
    }
    if (cloudMeshRef.current && !reducedMotion) {
      cloudMeshRef.current.rotation.y += dt * 0.028;
      earthMaterial.uniforms.uCloudOffset.value =
        (cloudMeshRef.current.rotation.y - (earthMeshRef.current?.rotation.y ?? 0)) /
        (Math.PI * 2);
    }

    // Continuous full-page choreography:
    // 1) Hero -> 2) Satellite Close-Up -> 3) Munich Descent -> 4) Deep Cosmic Cruise -> 5) Return to Orbit Sunrise
    const act2T = THREE.MathUtils.smoothstep(mp, 0.22, 0.54);
    const act3T = THREE.MathUtils.smoothstep(mp, 0.68, 0.96);
    const cruiseT = THREE.MathUtils.smoothstep(pg, 0.36, 0.52) * (1.0 - THREE.MathUtils.smoothstep(pg, 0.82, 0.96));
    const finaleT = THREE.MathUtils.smoothstep(pg, 0.84, 0.98);

    let targetX = THREE.MathUtils.lerp(isMobile ? 0.0 : 1.56, isMobile ? 0.14 : -0.32, act2T);
    targetX = THREE.MathUtils.lerp(targetX, 0.0, act3T);
    targetX = THREE.MathUtils.lerp(targetX, isMobile ? 2.4 : 4.2, cruiseT);
    targetX = THREE.MathUtils.lerp(targetX, 0.0, finaleT);

    let targetY = THREE.MathUtils.lerp(isMobile ? -1.62 : -0.18, isMobile ? -2.05 : -2.38, act2T);
    targetY = THREE.MathUtils.lerp(targetY, -2.32, act3T);
    targetY = THREE.MathUtils.lerp(targetY, -3.4, cruiseT);
    targetY = THREE.MathUtils.lerp(targetY, isMobile ? -2.45 : -2.65, finaleT);

    let targetScale = THREE.MathUtils.lerp(isMobile ? 1.62 : 2.44, isMobile ? 1.85 : 2.58, act2T);
    targetScale = THREE.MathUtils.lerp(targetScale, isMobile ? 2.15 : 3.08, act3T);
    targetScale = THREE.MathUtils.lerp(targetScale, 1.8, cruiseT);
    targetScale = THREE.MathUtils.lerp(targetScale, isMobile ? 2.45 : 3.35, finaleT);

    if (planetGroupRef.current) {
      planetGroupRef.current.position.x = THREE.MathUtils.lerp(planetGroupRef.current.position.x, targetX, 0.08);
      planetGroupRef.current.position.y = THREE.MathUtils.lerp(planetGroupRef.current.position.y, targetY, 0.08);
      const ns = THREE.MathUtils.lerp(planetGroupRef.current.scale.x, targetScale, 0.08);
      planetGroupRef.current.scale.setScalar(ns);
    }

    // Gentle living cosmic drift even when user is stationary
    const driftX = Math.sin(t * 0.18) * 0.08;
    const driftY = Math.cos(t * 0.14) * 0.05;
    const px = (reducedMotion ? 0 : pointerRef.current.x * 0.24) + driftX;
    const py = (reducedMotion ? 0 : pointerRef.current.y * 0.14) + driftY;

    let camZ = THREE.MathUtils.lerp(isMobile ? 6.7 : 5.7, isMobile ? 5.2 : 4.45, act2T);
    camZ = THREE.MathUtils.lerp(camZ, isMobile ? 4.4 : 3.7, act3T);
    camZ = THREE.MathUtils.lerp(camZ, 7.2, cruiseT);
    camZ = THREE.MathUtils.lerp(camZ, isMobile ? 5.6 : 4.85, finaleT);
    if (diving) {
      camZ = 2.6;
    }

    let camX = THREE.MathUtils.lerp(0, isMobile ? 0.0 : -0.14, act2T) + px;
    camX = THREE.MathUtils.lerp(camX, px * 0.8, finaleT);
    let camY = THREE.MathUtils.lerp(0, isMobile ? 0.55 : 0.94, act2T) + py;
    camY = THREE.MathUtils.lerp(camY, 0.42 + py * 0.5, finaleT);

    const lerpRate = diving ? 0.16 : 0.07;
    camera.position.x = THREE.MathUtils.lerp(camera.position.x, camX, lerpRate);
    camera.position.y = THREE.MathUtils.lerp(camera.position.y, camY, lerpRate);
    camera.position.z = THREE.MathUtils.lerp(camera.position.z, camZ, lerpRate);

    let lookX = THREE.MathUtils.lerp(isMobile ? 0 : 0.48, isMobile ? 0 : 0.14, act2T);
    lookX = THREE.MathUtils.lerp(lookX, 0.0, finaleT);
    let lookY = THREE.MathUtils.lerp(isMobile ? -0.58 : -0.05, isMobile ? 0.28 : 0.48, act2T);
    lookY = THREE.MathUtils.lerp(lookY, -0.35, finaleT);
    lookTargetRef.current.set(
      THREE.MathUtils.lerp(lookTargetRef.current.x, lookX, 0.07),
      THREE.MathUtils.lerp(lookTargetRef.current.y, lookY, 0.07),
      0
    );
    camera.lookAt(lookTargetRef.current);

    if (sunriseRef.current) {
      sunriseRef.current.lookAt(camera.position);
      const flareIntensity =
        (0.74 - act2T * 0.25 - cruiseT * 0.45 + finaleT * 0.55) *
        (isMobile ? 0.85 : 1.0);
      sunriseMaterial.uniforms.uIntensity.value = Math.max(0.15, flareIntensity);
    }
  });

  const segments = isMobile ? 36 : 56;

  return (
    <>
      <ambientLight intensity={0.44} color="#a8cee8" />
      <directionalLight position={[-7.5, 4.2, 6.2]} intensity={2.65} color="#fff9ee" />
      <directionalLight position={[4.5, 5.2, 5.5]} intensity={0.95} color="#8bd8f7" />
      <directionalLight position={[0.0, -5.0, 2.5]} intensity={0.78} color="#4ea8d8" />

      {/* Living Astronomical Milky Way & Dust Dome */}
      <LivingCosmosDome reducedMotion={reducedMotion} />

      {/* Twinkling Multi-Depth Blackbody Starfield */}
      <LivingStarfield reducedMotion={reducedMotion} />

      {/* Restrained Occasional Deep-Space Micro-Meteor */}
      <AmbientMeteor reducedMotion={reducedMotion} />

      {/* Subtle Distant Crescent Moon Silhouette for Celestial Depth */}
      <mesh position={[-11.5, 6.4, -22]}>
        <sphereGeometry args={[0.42, 24, 24]} />
        <meshStandardMaterial color="#8fa1b3" roughness={0.92} metalness={0.05} />
      </mesh>

      {/* Primary Planetary & Orbital Spacecraft Group */}
      <group
        ref={planetGroupRef}
        position={[isMobile ? 0 : 1.56, isMobile ? -1.62 : -0.18, 0]}
        scale={isMobile ? 1.62 : 2.44}
        rotation={[0.22, 0, -0.15]}
      >
        <mesh ref={sunriseRef} position={[-0.94, 0.56, -0.22]} material={sunriseMaterial}>
          <planeGeometry args={[1.7, 1.7]} />
        </mesh>

        <mesh ref={earthMeshRef} material={earthMaterial} rotation={[0, baseRotationY, 0]}>
          <sphereGeometry args={[1, segments, segments]} />
        </mesh>

        <mesh ref={cloudMeshRef} material={cloudMaterial} rotation={[0, baseRotationY + 0.3, 0]}>
          <sphereGeometry args={[1.013, segments, segments]} />
        </mesh>

        <mesh material={atmosphereMaterial}>
          <sphereGeometry args={[1.086, segments, segments]} />
        </mesh>

        <SignatureSatellite
          missionProgressRef={missionProgressRef}
          pageProgressRef={pageProgressRef}
          sensorMode={sensorMode}
          reducedMotion={reducedMotion}
        />
      </group>
    </>
  );
}

function detectWebGLSupport(): boolean {
  if (typeof window === "undefined") return true;
  try {
    const params = new URLSearchParams(window.location.search);
    if (params.get("webgl") === "off") return false;
    const canvas = document.createElement("canvas");
    const gl =
      canvas.getContext("webgl2", { failIfMajorPerformanceCaveat: false }) ||
      canvas.getContext("webgl", { failIfMajorPerformanceCaveat: false });
    return Boolean(gl);
  } catch {
    return false;
  }
}

export function LivingUniverseCanvas({
  missionProgress,
  pageProgress,
  sensorMode,
  divingToEarth,
}: LivingUniverseCanvasProps) {
  const pointerRef = useRef({ x: 0, y: 0 });
  const missionProgressRef = useRef(missionProgress);
  const pageProgressRef = useRef(pageProgress);
  const divingRef = useRef(divingToEarth);
  missionProgressRef.current = missionProgress;
  pageProgressRef.current = pageProgress;
  divingRef.current = divingToEarth;

  const [webglSupported, setWebglSupported] = useState(true);
  const [contextLost, setContextLost] = useState(false);
  const [tabVisible, setTabVisible] = useState(true);
  const [reducedMotion, setReducedMotion] = useState(false);
  const [isMobile, setIsMobile] = useState(false);
  const [texturesReady, setTexturesReady] = useState(false);

  useEffect(() => {
    setWebglSupported(detectWebGLSupport());

    const mqMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    const mqMobile = window.matchMedia("(max-width: 767px)");
    setReducedMotion(mqMotion.matches);
    setIsMobile(mqMobile.matches);

    const onMotionChange = (e: MediaQueryListEvent) => setReducedMotion(e.matches);
    const onMobileChange = (e: MediaQueryListEvent) => setIsMobile(e.matches);
    const onVisChange = () => setTabVisible(!document.hidden);
    const onPointerMove = (e: PointerEvent) => {
      pointerRef.current.x = (e.clientX / window.innerWidth) * 2 - 1;
      pointerRef.current.y = -((e.clientY / window.innerHeight) * 2 - 1);
    };

    mqMotion.addEventListener("change", onMotionChange);
    mqMobile.addEventListener("change", onMobileChange);
    document.addEventListener("visibilitychange", onVisChange);
    window.addEventListener("pointermove", onPointerMove, { passive: true });

    return () => {
      mqMotion.removeEventListener("change", onMotionChange);
      mqMobile.removeEventListener("change", onMobileChange);
      document.removeEventListener("visibilitychange", onVisChange);
      window.removeEventListener("pointermove", onPointerMove);
    };
  }, []);

  if (!webglSupported || contextLost) {
    return (
      <div className="fixed inset-0 z-0">
        <EarthStaticFallback reason="webgl-unavailable" />
      </div>
    );
  }

  return (
    <div
      className="fixed inset-0 z-0 pointer-events-none bg-[#04070D]"
      data-testid="earth-webgl-container"
      data-textures-ready={texturesReady ? "true" : "false"}
      data-reduced-motion={reducedMotion ? "true" : "false"}
    >
      <Canvas
        dpr={isMobile ? [1, 1.15] : [1, 1.5]}
        frameloop={!tabVisible ? "never" : reducedMotion ? "demand" : "always"}
        camera={{ fov: 38, near: 0.1, far: 160, position: [0, 0, 5.7] }}
        gl={{
          antialias: true,
          powerPreference: "high-performance",
          alpha: false,
          toneMapping: THREE.ACESFilmicToneMapping,
          toneMappingExposure: 1.15,
        }}
        onCreated={({ gl }) => {
          gl.setClearColor("#04070D", 1);
          gl.domElement.addEventListener(
            "webglcontextlost",
            (ev) => {
              ev.preventDefault();
              setContextLost(true);
            },
            false
          );
        }}
      >
        <UniverseScene
          missionProgressRef={missionProgressRef}
          pageProgressRef={pageProgressRef}
          divingRef={divingRef}
          pointerRef={pointerRef}
          sensorMode={sensorMode}
          reducedMotion={reducedMotion}
          isMobile={isMobile}
          onTexturesReady={() => setTexturesReady(true)}
        />
      </Canvas>
    </div>
  );
}
