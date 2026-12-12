"use client";

import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { EarthStaticFallback } from "./EarthStaticFallback";

export type SensorSwathMode = "optical" | "sar";

interface OrbitalMissionStageProps {
  /** Normalized 0..1 progress across the 3-act orbital scroll sequence */
  missionProgress: number;
  sensorMode: SensorSwathMode;
}

/* ============================================================================
   PROCEDURAL AEROSPACE MATERIAL TEXTURES (SOLAR CELLS, GOLD KAPTON MLI, SAR)
   Generated deterministically on offscreen canvases and disposed on unmount.
   ============================================================================ */

function createSolarPanelTexture(): THREE.CanvasTexture {
  const canvas = document.createElement("canvas");
  canvas.width = 512;
  canvas.height = 512;
  const ctx = canvas.getContext("2d")!;

  // Deep monocrystalline silicon photovoltaic substrate
  const grad = ctx.createLinearGradient(0, 0, 512, 512);
  grad.addColorStop(0, "#0b223d");
  grad.addColorStop(0.5, "#153d6b");
  grad.addColorStop(1, "#0d2a4a");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 512, 512);

  // Fine photovoltaic cell grid + silver collector busbars
  const cols = 8;
  const rows = 16;
  const cw = 512 / cols;
  const ch = 512 / rows;

  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      ctx.fillStyle = (r + c) % 2 === 0 ? "rgba(38,104,168,0.18)" : "rgba(12,35,62,0.18)";
      ctx.fillRect(c * cw + 2, r * ch + 2, cw - 4, ch - 4);
      // Hairline horizontal silver fingers
      ctx.strokeStyle = "rgba(170, 212, 240, 0.22)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(c * cw + 3, r * ch + ch * 0.5);
      ctx.lineTo((c + 1) * cw - 3, r * ch + ch * 0.5);
      ctx.stroke();
    }
  }

  // Inter-cell silver buslines
  ctx.strokeStyle = "rgba(210, 232, 248, 0.58)";
  ctx.lineWidth = 2;
  for (let c = 0; c <= cols; c++) {
    ctx.beginPath();
    ctx.moveTo(c * cw, 0);
    ctx.lineTo(c * cw, 512);
    ctx.stroke();
  }
  ctx.strokeStyle = "rgba(190, 220, 240, 0.36)";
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

  // Deterministic faceted Kapton MLI thermal blanket creases
  let seed = 7731;
  const rand = () => {
    seed = (seed * 1664525 + 1013904223) >>> 0;
    return seed / 4294967296;
  };

  for (let i = 0; i < 240; i++) {
    const x = rand() * 256;
    const y = rand() * 256;
    const s = 10 + rand() * 28;
    const bright = rand();
    ctx.fillStyle =
      bright > 0.55
        ? `rgba(255, 224, 138, ${0.14 + rand() * 0.22})`
        : `rgba(110, 72, 16, ${0.14 + rand() * 0.24})`;
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(x + (rand() - 0.5) * s, y + (rand() - 0.5) * s);
    ctx.lineTo(x + (rand() - 0.5) * s, y + (rand() - 0.5) * s);
    ctx.closePath();
    ctx.fill();
  }

  // Subtle quilted thermal stitching lines
  ctx.strokeStyle = "rgba(80, 52, 12, 0.35)";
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

  // Tiled C-band slotted waveguide phased-array tiles
  for (let i = 0; i < 16; i++) {
    const x = i * 32;
    ctx.fillStyle = i % 2 === 0 ? "#203242" : "#1a2936";
    ctx.fillRect(x + 2, 6, 28, 116);
    ctx.strokeStyle = "rgba(56, 184, 154, 0.35)";
    ctx.lineWidth = 1;
    ctx.strokeRect(x + 2, 6, 28, 116);
    // Horizontal radiator slots
    ctx.fillStyle = "rgba(180, 214, 224, 0.25)";
    for (let y = 16; y < 114; y += 12) {
      ctx.fillRect(x + 6, y, 20, 2);
    }
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

/* ============================================================================
   CUSTOM GLSL EARTH, CLOUDS, ATMOSPHERE & ORBITAL SUNRISE SHADERS
   ============================================================================ */

const EARTH_VERTEX_SHADER = /* glsl */ `
  varying vec2 vUv;
  varying vec3 vNormalWorld;
  varying vec3 vPositionWorld;
  varying vec3 vViewDir;

  void main() {
    vUv = uv;
    vec4 worldPos = modelMatrix * vec4(position, 1.0);
    vPositionWorld = worldPos.xyz;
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
  varying vec3 vPositionWorld;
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

    // Projected cloud shadows on continents and oceans for volumetric altitude feel
    vec2 cloudShadowUv = vec2(fract(vUv.x + uCloudOffset + 0.0026), clamp(vUv.y - 0.0018, 0.001, 0.999));
    float cloudShadow = texture2D(uCloudMap, cloudShadowUv).a * 0.26 * smoothstep(0.0, 0.35, ndotlRaw);

    dayColor = pow(dayColor, vec3(1.01)) * 1.2;

    float diffuse = max(ndotl, 0.0);
    vec3 litDay = dayColor * (0.045 + 1.14 * pow(diffuse, 0.84)) * (1.0 - cloudShadow);

    // Refined ocean specular glint
    vec3 H = normalize(L + V);
    float spec = pow(max(dot(bumpedN, H), 0.0), 82.0) * specMask * smoothstep(0.05, 0.45, ndotlRaw);
    litDay += vec3(0.8, 0.93, 1.0) * spec * 0.34;

    // Atmospheric Rayleigh twilight glow across the terminator
    vec3 twilightTint = vec3(0.9, 0.46, 0.2) * twilight * 0.23;

    // Sharp golden Black Marble city lights on dark hemisphere
    float nightMask = 1.0 - smoothstep(-0.16, 0.08, ndotlRaw);
    vec3 cityLights = pow(nightColor, vec3(1.04)) * vec3(1.58, 1.16, 0.72) * nightMask * 2.4;
    vec3 ambientNight = dayColor * vec3(0.022, 0.038, 0.068) * (1.0 - dayMix);

    vec3 surface = mix(ambientNight + cityLights, litDay, dayMix) + twilightTint;

    // Crisp Rayleigh cyan-blue limb scattering
    float fresnel = pow(1.0 - max(dot(N, V), 0.0), 2.9);
    float sunRimWeight = smoothstep(-0.32, 0.54, ndotlRaw);
    vec3 rimColor = mix(vec3(0.16, 0.44, 0.8), vec3(0.5, 0.85, 0.95), sunRimWeight);
    surface += rimColor * fresnel * (0.18 + 0.78 * sunRimWeight);

    gl_FragColor = vec4(surface, 1.0);
  }
`;

const CLOUDS_VERTEX_SHADER = /* glsl */ `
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

const CLOUDS_FRAGMENT_SHADER = /* glsl */ `
  uniform sampler2D uCloudMap;
  uniform vec3 uSunDir;

  varying vec2 vUv;
  varying vec3 vNormalWorld;
  varying vec3 vViewDir;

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
    cloudColor += vec3(0.74, 0.44, 0.24) * twilight * 0.24;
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
    float halo = pow(clamp(0.74 - viewDot, 0.0, 1.0), 3.5);
    float sunFactor = smoothstep(-0.34, 0.68, dot(N, L));

    float sunrisePeak = pow(max(dot(N, L), 0.0), 5.0) * halo;
    vec3 scatterColor = mix(vec3(0.14, 0.42, 0.78), vec3(0.49, 0.83, 0.92), sunFactor);
    scatterColor += vec3(0.98, 0.9, 0.78) * sunrisePeak * 0.62;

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
    float halo = exp(-d * 2.3) * 0.42;
    float streak = exp(-abs(p.y) * 14.0) * exp(-abs(p.x) * 2.0) * 0.34;
    float total = (core + halo + streak) * uIntensity;
    if (total < 0.004) discard;

    vec3 col = mix(vec3(0.475, 0.812, 0.898), vec3(1.0, 0.96, 0.86), clamp(core * 1.45, 0.0, 1.0));
    gl_FragColor = vec4(col, clamp(total, 0.0, 1.0));
  }
`;

function MultiLayerStarfield() {
  const { farGeo, farMat, nearGeo, nearMat } = useMemo(() => {
    let seed = 42193;
    const nextRand = () => {
      seed = (seed * 1664525 + 1013904223) >>> 0;
      return seed / 4294967296;
    };

    const buildLayer = (count: number, minR: number, maxR: number, size: number, opacity: number) => {
      const positions = new Float32Array(count * 3);
      const colors = new Float32Array(count * 3);
      for (let i = 0; i < count; i++) {
        const u = nextRand();
        const v = nextRand();
        const theta = 2 * Math.PI * u;
        const phi = Math.acos(2 * v - 1);
        const r = minR + nextRand() * (maxR - minR);
        positions[i * 3] = r * Math.sin(phi) * Math.cos(theta);
        positions[i * 3 + 1] = r * Math.sin(phi) * Math.sin(theta);
        positions[i * 3 + 2] = r * Math.cos(phi);

        const temp = nextRand();
        const brightness = 0.38 + nextRand() * 0.62;
        if (temp < 0.25) {
          colors[i * 3] = 0.72 * brightness;
          colors[i * 3 + 1] = 0.88 * brightness;
          colors[i * 3 + 2] = 1.0 * brightness;
        } else if (temp < 0.86) {
          colors[i * 3] = 0.92 * brightness;
          colors[i * 3 + 1] = 0.95 * brightness;
          colors[i * 3 + 2] = 1.0 * brightness;
        } else {
          colors[i * 3] = 1.0 * brightness;
          colors[i * 3 + 1] = 0.92 * brightness;
          colors[i * 3 + 2] = 0.8 * brightness;
        }
      }
      const geo = new THREE.BufferGeometry();
      geo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
      geo.setAttribute("color", new THREE.BufferAttribute(colors, 3));
      const mat = new THREE.PointsMaterial({
        size,
        vertexColors: true,
        transparent: true,
        opacity,
        depthWrite: false,
        sizeAttenuation: true,
      });
      return { geo, mat };
    };

    const far = buildLayer(1400, 44, 78, 0.075, 0.68);
    const near = buildLayer(380, 22, 40, 0.115, 0.9);
    return { farGeo: far.geo, farMat: far.mat, nearGeo: near.geo, nearMat: near.mat };
  }, []);

  useEffect(() => {
    return () => {
      farGeo.dispose();
      farMat.dispose();
      nearGeo.dispose();
      nearMat.dispose();
    };
  }, [farGeo, farMat, nearGeo, nearMat]);

  return (
    <group>
      <points geometry={farGeo} material={farMat} />
      <points geometry={nearGeo} material={nearMat} />
    </group>
  );
}

/**
 * Museum-grade procedural Earth Observation Satellite (Sentinel-class optical + SAR).
 * Features custom procedural photovoltaic solar cell grid textures, crinkled gold
 * Kapton MLI foil, metallic radiator louvers, optical telescope aperture hood,
 * waveguide C-band SAR planar array, high-gain parabolic dish, star trackers,
 * and an illustrative nadir swath frustum with ground-track footprint frame.
 */
function SignatureSatellite({
  missionProgressRef,
  sensorMode,
  reducedMotion,
}: {
  missionProgressRef: React.MutableRefObject<number>;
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

    // Crisp ground-track footprint square at bottom of swath frustum
    const fpHalf = 0.325;
    const fpPts = [
      new THREE.Vector3(-fpHalf, -1.03, -fpHalf),
      new THREE.Vector3(fpHalf, -1.03, -fpHalf),
      new THREE.Vector3(fpHalf, -1.03, fpHalf),
      new THREE.Vector3(-fpHalf, -1.03, fpHalf),
    ];
    const fpGeo = new THREE.BufferGeometry().setFromPoints(fpPts);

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
      color: "#79CFE5",
      transparent: true,
      opacity: 0.34,
      depthWrite: false,
    });
    const oLine = new THREE.Line(oGeo, oMat);

    return {
      solarTex: sTex,
      goldTex: gTex,
      sarTex: rTex,
      swathConeGeo: cone,
      swathEdgesGeo: edges,
      footprintGeo: fpGeo,
      orbitLineObj: oLine,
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

  const swathColor = sensorMode === "optical" ? "#79CFE5" : "#38B89A";

  useFrame((state) => {
    const p = missionProgressRef.current;
    const act2Focus =
      THREE.MathUtils.smoothstep(p, 0.2, 0.42) *
      (1.0 - THREE.MathUtils.smoothstep(p, 0.72, 0.9));

    if (groupRef.current) {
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
      // Slight aerospace attitude banking so solar wings, gold MLI, dish & SAR wing catch sun + Earthshine
      groupRef.current.rotateY(0.64);
      groupRef.current.rotateZ(-0.1);
      const s = 0.18 + act2Focus * 0.18;
      groupRef.current.scale.setScalar(s);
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
        {/* Primary Hexagonal Aerospace Bus (Brushed Titanium + Structural Frame) */}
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

        {/* Gold Kapton MLI Crinkled Thermal Foil Blankets (Fore, Aft, Side) */}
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

        {/* Silver Radiator Louver Panel (Port Side) */}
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

        {/* Carbon-Composite Nadir Optical Telescope Module */}
        <mesh position={[0, -0.165, 0.07]}>
          <boxGeometry args={[0.26, 0.085, 0.28]} />
          <meshStandardMaterial color="#182534" metalness={0.55} roughness={0.42} />
        </mesh>
        {/* Optical Multispectral Aperture Baffle + Titanium Rim + Coated Lens */}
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
          <meshBasicMaterial color="#79CFE5" transparent opacity={0.92} />
        </mesh>

        {/* Deployable C-Band SAR Planar Phased-Array Radar Wing (Waveguide Textured) */}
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

        {/* Zenith High-Gain X-Band Parabolic Telemetry Dish + Feed Horn */}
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

        {/* Dual Star-Tracker Optical Baffles */}
        <mesh position={[-0.12, 0.175, 0.12]} rotation={[-0.42, 0, 0.34]}>
          <cylinderGeometry args={[0.024, 0.014, 0.08, 12]} />
          <meshStandardMaterial color="#304154" metalness={0.78} roughness={0.3} />
        </mesh>
        <mesh position={[-0.04, 0.17, 0.15]} rotation={[-0.3, 0, -0.26]}>
          <cylinderGeometry args={[0.02, 0.012, 0.065, 12]} />
          <meshStandardMaterial color="#304154" metalness={0.78} roughness={0.3} />
        </mesh>

        {/* Metallic Solar Wing Deployment Trusses */}
        <mesh position={[0.28, 0, 0]}>
          <boxGeometry args={[0.22, 0.024, 0.036]} />
          <meshStandardMaterial color="#b4c8dc" metalness={0.9} roughness={0.2} />
        </mesh>
        <mesh position={[-0.28, 0, 0]}>
          <boxGeometry args={[0.22, 0.024, 0.036]} />
          <meshStandardMaterial color="#b4c8dc" metalness={0.9} roughness={0.2} />
        </mesh>

        {/* Port Articulated Photovoltaic Solar Wing (3 textured segments) */}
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

        {/* Starboard Articulated Photovoltaic Solar Wing (3 textured segments) */}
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

        {/* Illustrative Nadir Observation Swath Frustum + Ground Footprint */}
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

interface MissionSceneProps {
  missionProgressRef: React.MutableRefObject<number>;
  pointerRef: React.MutableRefObject<{ x: number; y: number }>;
  sensorMode: SensorSwathMode;
  reducedMotion: boolean;
  isMobile: boolean;
  onTexturesReady: () => void;
}

function MissionScene({
  missionProgressRef,
  pointerRef,
  sensorMode,
  reducedMotion,
  isMobile,
  onTexturesReady,
}: MissionSceneProps) {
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
        uniforms: {
          uSunDir: { value: sunDirection },
        },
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
        uniforms: {
          uIntensity: { value: 0.74 },
        },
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

  useFrame((_, delta) => {
    const dt = Math.min(delta, 0.05);
    const p = missionProgressRef.current;

    if (earthMeshRef.current && !reducedMotion) {
      earthMeshRef.current.rotation.y += dt * 0.022;
    }
    if (cloudMeshRef.current && !reducedMotion) {
      cloudMeshRef.current.rotation.y += dt * 0.03;
      earthMaterial.uniforms.uCloudOffset.value =
        (cloudMeshRef.current.rotation.y - (earthMeshRef.current?.rotation.y ?? 0)) /
        (Math.PI * 2);
    }

    const act2T = THREE.MathUtils.smoothstep(p, 0.22, 0.54);
    const act3T = THREE.MathUtils.smoothstep(p, 0.68, 0.96);

    const heroPosX = isMobile ? 0.0 : 1.56;
    const heroPosY = isMobile ? -1.62 : -0.18;
    const heroScale = isMobile ? 1.62 : 2.44;

    const satPosX = isMobile ? 0.14 : -0.32;
    const satPosY = isMobile ? -2.05 : -2.38;
    const satScale = isMobile ? 1.85 : 2.58;

    const descPosX = 0.0;
    const descPosY = -2.32;
    const descScale = isMobile ? 2.15 : 3.08;

    let targetX = THREE.MathUtils.lerp(heroPosX, satPosX, act2T);
    targetX = THREE.MathUtils.lerp(targetX, descPosX, act3T);

    let targetY = THREE.MathUtils.lerp(heroPosY, satPosY, act2T);
    targetY = THREE.MathUtils.lerp(targetY, descPosY, act3T);

    let targetScale = THREE.MathUtils.lerp(heroScale, satScale, act2T);
    targetScale = THREE.MathUtils.lerp(targetScale, descScale, act3T);

    if (planetGroupRef.current) {
      planetGroupRef.current.position.x = THREE.MathUtils.lerp(
        planetGroupRef.current.position.x,
        targetX,
        0.075
      );
      planetGroupRef.current.position.y = THREE.MathUtils.lerp(
        planetGroupRef.current.position.y,
        targetY,
        0.075
      );
      const nextScale = THREE.MathUtils.lerp(
        planetGroupRef.current.scale.x,
        targetScale,
        0.075
      );
      planetGroupRef.current.scale.setScalar(nextScale);
    }

    const px = reducedMotion ? 0 : pointerRef.current.x * 0.24;
    const py = reducedMotion ? 0 : pointerRef.current.y * 0.14;

    const camZHero = isMobile ? 6.7 : 5.7;
    const camZSat = isMobile ? 5.2 : 4.45;
    const camZDesc = isMobile ? 4.4 : 3.7;

    let camZ = THREE.MathUtils.lerp(camZHero, camZSat, act2T);
    camZ = THREE.MathUtils.lerp(camZ, camZDesc, act3T);

    const camX = THREE.MathUtils.lerp(0, isMobile ? 0.0 : -0.14, act2T) + px;
    const camY = THREE.MathUtils.lerp(0, isMobile ? 0.55 : 0.94, act2T) + py;

    camera.position.x = THREE.MathUtils.lerp(camera.position.x, camX, 0.07);
    camera.position.y = THREE.MathUtils.lerp(camera.position.y, camY, 0.07);
    camera.position.z = THREE.MathUtils.lerp(camera.position.z, camZ, 0.07);

    const lookX = THREE.MathUtils.lerp(isMobile ? 0 : 0.48, isMobile ? 0 : 0.14, act2T);
    const lookY = THREE.MathUtils.lerp(isMobile ? -0.58 : -0.05, isMobile ? 0.28 : 0.48, act2T);
    lookTargetRef.current.set(
      THREE.MathUtils.lerp(lookTargetRef.current.x, lookX, 0.07),
      THREE.MathUtils.lerp(lookTargetRef.current.y, lookY, 0.07),
      0
    );
    camera.lookAt(lookTargetRef.current);

    if (sunriseRef.current) {
      sunriseRef.current.lookAt(camera.position);
      sunriseMaterial.uniforms.uIntensity.value =
        (0.72 - act2T * 0.24 + act3T * 0.12) * (isMobile ? 0.85 : 1.0);
    }
  });

  const segments = isMobile ? 40 : 60;

  return (
    <>
      {/* Balanced aerospace 3-point lighting: Sun key + Blue Earthshine bounce + Rim fill */}
      <ambientLight intensity={0.44} color="#a8cee8" />
      <directionalLight position={[-7.5, 4.2, 6.2]} intensity={2.65} color="#fff9ee" />
      <directionalLight position={[4.5, 5.2, 5.5]} intensity={0.95} color="#82d4ec" />
      <directionalLight position={[0.0, -5.0, 2.5]} intensity={0.78} color="#4ea8d8" />

      <MultiLayerStarfield />

      <group
        ref={planetGroupRef}
        position={[isMobile ? 0 : 1.56, isMobile ? -1.62 : -0.18, 0]}
        scale={isMobile ? 1.62 : 2.44}
        rotation={[0.22, 0, -0.15]}
      >
        {/* Subtle Orbital Sunrise Corona behind sunlit limb */}
        <mesh
          ref={sunriseRef}
          position={[-0.94, 0.56, -0.22]}
          material={sunriseMaterial}
        >
          <planeGeometry args={[1.7, 1.7]} />
        </mesh>

        {/* Earth Surface */}
        <mesh
          ref={earthMeshRef}
          material={earthMaterial}
          rotation={[0, baseRotationY, 0]}
        >
          <sphereGeometry args={[1, segments, segments]} />
        </mesh>

        {/* Silky 256-Level NASA Cloud Sphere */}
        <mesh
          ref={cloudMeshRef}
          material={cloudMaterial}
          rotation={[0, baseRotationY + 0.3, 0]}
        >
          <sphereGeometry args={[1.013, segments, segments]} />
        </mesh>

        {/* Atmospheric Rayleigh Rim Halo */}
        <mesh material={atmosphereMaterial}>
          <sphereGeometry args={[1.085, segments, segments]} />
        </mesh>

        {/* Hero-Grade Procedural Earth Observation Satellite + Swath */}
        <SignatureSatellite
          missionProgressRef={missionProgressRef}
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

export function OrbitalMissionStage({
  missionProgress,
  sensorMode,
}: OrbitalMissionStageProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const pointerRef = useRef({ x: 0, y: 0 });
  const missionProgressRef = useRef(missionProgress);
  missionProgressRef.current = missionProgress;

  const [webglSupported, setWebglSupported] = useState(true);
  const [contextLost, setContextLost] = useState(false);
  const [inView, setInView] = useState(true);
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
    mqMotion.addEventListener("change", onMotionChange);
    mqMobile.addEventListener("change", onMobileChange);

    const onPointerMove = (e: PointerEvent) => {
      pointerRef.current.x = (e.clientX / window.innerWidth) * 2 - 1;
      pointerRef.current.y = -((e.clientY / window.innerHeight) * 2 - 1);
    };
    window.addEventListener("pointermove", onPointerMove, { passive: true });

    return () => {
      mqMotion.removeEventListener("change", onMotionChange);
      mqMobile.removeEventListener("change", onMobileChange);
      window.removeEventListener("pointermove", onPointerMove);
    };
  }, []);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || typeof IntersectionObserver === "undefined") return;
    const obs = new IntersectionObserver(
      ([entry]) => setInView(entry.isIntersecting),
      { threshold: 0.01 }
    );
    obs.observe(el);
    return () => obs.disconnect();
  }, []);

  if (!webglSupported || contextLost) {
    return <EarthStaticFallback reason="webgl-unavailable" />;
  }

  return (
    <div
      ref={containerRef}
      className="relative w-full h-full bg-[#030609]"
      data-testid="earth-webgl-container"
      data-textures-ready={texturesReady ? "true" : "false"}
      data-reduced-motion={reducedMotion ? "true" : "false"}
    >
      <Canvas
        dpr={isMobile ? [1, 1.2] : [1, 1.5]}
        frameloop={!inView ? "never" : reducedMotion ? "demand" : "always"}
        camera={{ fov: 38, near: 0.1, far: 140, position: [0, 0, 5.7] }}
        gl={{
          antialias: true,
          powerPreference: "high-performance",
          alpha: false,
          toneMapping: THREE.ACESFilmicToneMapping,
          toneMappingExposure: 1.15,
        }}
        onCreated={({ gl }) => {
          gl.setClearColor("#030609", 1);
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
        <MissionScene
          missionProgressRef={missionProgressRef}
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
