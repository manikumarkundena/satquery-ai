"use client";

import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { EarthStaticFallback } from "./EarthStaticFallback";

interface EarthHeroCanvasProps {
  scrollProgress: number;
}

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
  uniform vec3 uSunDir;

  varying vec2 vUv;
  varying vec3 vNormalWorld;
  varying vec3 vPositionWorld;
  varying vec3 vViewDir;

  void main() {
    vec3 N = normalize(vNormalWorld);
    vec3 V = normalize(vViewDir);
    vec3 L = normalize(uSunDir);

    // Subtle elevation bump perturbation from normal map
    vec3 mapN = texture2D(uNormalMap, vUv).xyz * 2.0 - 1.0;
    vec3 bumpedN = normalize(N + vec3(mapN.x, mapN.y, 0.0) * 0.065);

    float ndotlRaw = dot(N, L);
    float ndotl = dot(bumpedN, L);

    // Smooth twilight transition across the day-night terminator
    float dayMix = smoothstep(-0.14, 0.24, ndotlRaw);
    float twilight = exp(-pow((ndotlRaw + 0.02) * 7.5, 2.0));

    vec3 dayColor = texture2D(uDayMap, vUv).rgb;
    vec3 nightColor = texture2D(uNightMap, vUv).rgb;
    float specMask = texture2D(uSpecularMap, vUv).r;

    // Slightly enrich natural satellite color balance
    dayColor = pow(dayColor, vec3(1.04)) * 1.12;

    // Diffuse sunlit surface
    float diffuse = max(ndotl, 0.0);
    vec3 litDay = dayColor * (0.045 + 1.08 * pow(diffuse, 0.88));

    // Ocean sun specular glint
    vec3 H = normalize(L + V);
    float spec = pow(max(dot(bumpedN, H), 0.0), 42.0) * specMask * smoothstep(0.0, 0.35, ndotlRaw);
    litDay += vec3(0.68, 0.86, 1.0) * spec * 0.42;

    // Warm atmospheric scattering along the terminator band
    vec3 twilightTint = vec3(0.75, 0.38, 0.18) * twilight * 0.14;

    // Crisp city lights exclusively on the dark hemisphere
    float nightMask = 1.0 - smoothstep(-0.18, 0.08, ndotlRaw);
    vec3 cityLights = pow(nightColor, vec3(1.1)) * vec3(1.42, 1.08, 0.72) * nightMask * 1.85;
    vec3 ambientNight = dayColor * vec3(0.018, 0.032, 0.058) * (1.0 - dayMix);

    vec3 surface = mix(ambientNight + cityLights, litDay, dayMix) + twilightTint;

    // Atmospheric Rayleigh limb scatter on sunlit horizon
    float fresnel = pow(1.0 - max(dot(N, V), 0.0), 3.1);
    float sunRimWeight = smoothstep(-0.28, 0.55, ndotlRaw);
    vec3 rimColor = mix(vec3(0.18, 0.44, 0.78), vec3(0.475, 0.812, 0.898), sunRimWeight);
    surface += rimColor * fresnel * (0.16 + 0.68 * sunRimWeight);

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
    // earth_clouds_1024.png stores smooth 256-level cloud opacity in the alpha channel
    float alpha = smoothstep(0.03, 0.96, cloudTex.a) * 0.58;
    if (alpha < 0.008) discard;

    vec3 N = normalize(vNormalWorld);
    vec3 L = normalize(uSunDir);
    float ndotl = dot(N, L);
    float dayShade = smoothstep(-0.16, 0.36, ndotl);

    vec3 cloudColor = mix(vec3(0.04, 0.08, 0.14), vec3(0.95, 0.98, 1.0), dayShade);
    gl_FragColor = vec4(cloudColor, alpha * (0.2 + 0.8 * dayShade));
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

    // Soft outer atmospheric scattering halo (BackSide mesh)
    float viewDot = dot(-N, V);
    float intensity = pow(clamp(0.71 - viewDot, 0.0, 1.0), 3.9);
    float sunFactor = smoothstep(-0.35, 0.65, dot(N, L));

    vec3 color = mix(vec3(0.16, 0.42, 0.74), vec3(0.475, 0.812, 0.898), sunFactor);
    float alpha = intensity * (0.18 + 0.85 * sunFactor);
    gl_FragColor = vec4(color, alpha);
  }
`;

function ProceduralStarfield() {
  const { geometry, material } = useMemo(() => {
    const count = 1400;
    const positions = new Float32Array(count * 3);
    const colors = new Float32Array(count * 3);

    // Deterministic LCG PRNG so stars never jitter across renders
    let seed = 42193;
    const nextRand = () => {
      seed = (seed * 1664525 + 1013904223) >>> 0;
      return seed / 4294967296;
    };

    for (let i = 0; i < count; i++) {
      const u = nextRand();
      const v = nextRand();
      const theta = 2 * Math.PI * u;
      const phi = Math.acos(2 * v - 1);
      const r = 34 + nextRand() * 34;

      positions[i * 3] = r * Math.sin(phi) * Math.cos(theta);
      positions[i * 3 + 1] = r * Math.sin(phi) * Math.sin(theta);
      positions[i * 3 + 2] = r * Math.cos(phi);

      const temp = nextRand();
      const brightness = 0.35 + nextRand() * 0.65;
      if (temp < 0.25) {
        colors[i * 3] = 0.74 * brightness;
        colors[i * 3 + 1] = 0.88 * brightness;
        colors[i * 3 + 2] = 1.0 * brightness;
      } else if (temp < 0.85) {
        colors[i * 3] = 0.92 * brightness;
        colors[i * 3 + 1] = 0.95 * brightness;
        colors[i * 3 + 2] = 0.99 * brightness;
      } else {
        colors[i * 3] = 1.0 * brightness;
        colors[i * 3 + 1] = 0.93 * brightness;
        colors[i * 3 + 2] = 0.82 * brightness;
      }
    }

    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    geo.setAttribute("color", new THREE.BufferAttribute(colors, 3));

    const mat = new THREE.PointsMaterial({
      size: 0.085,
      vertexColors: true,
      transparent: true,
      opacity: 0.78,
      depthWrite: false,
      sizeAttenuation: true,
    });

    return { geometry: geo, material: mat };
  }, []);

  useEffect(() => {
    return () => {
      geometry.dispose();
      material.dispose();
    };
  }, [geometry, material]);

  return <points geometry={geometry} material={material} />;
}

interface OrbitingSatelliteProps {
  radius: number;
  tiltX: number;
  tiltZ: number;
  speed: number;
  initialAngle: number;
  color: string;
  reducedMotion: boolean;
}

function OrbitingSatellite({
  radius,
  tiltX,
  tiltZ,
  speed,
  initialAngle,
  color,
  reducedMotion,
}: OrbitingSatelliteProps) {
  const satRef = useRef<THREE.Group>(null);
  const angleRef = useRef(initialAngle);

  const { ringObject, ringGeometry, ringMaterial } = useMemo(() => {
    const pts: THREE.Vector3[] = [];
    const segments = 160;
    for (let i = 0; i <= segments; i++) {
      const a = (i / segments) * Math.PI * 2;
      pts.push(new THREE.Vector3(Math.cos(a) * radius, 0, Math.sin(a) * radius));
    }
    const geo = new THREE.BufferGeometry().setFromPoints(pts);
    const mat = new THREE.LineBasicMaterial({
      color,
      transparent: true,
      opacity: 0.34,
      depthWrite: false,
    });
    const obj = new THREE.Line(geo, mat);
    return { ringObject: obj, ringGeometry: geo, ringMaterial: mat };
  }, [radius, color]);

  useEffect(() => {
    return () => {
      ringGeometry.dispose();
      ringMaterial.dispose();
    };
  }, [ringGeometry, ringMaterial]);

  useFrame((_, delta) => {
    if (!satRef.current) return;
    if (!reducedMotion) {
      angleRef.current += Math.min(delta, 0.05) * speed;
    }
    const a = angleRef.current;
    satRef.current.position.set(
      Math.cos(a) * radius,
      0,
      Math.sin(a) * radius
    );
    satRef.current.lookAt(0, 0, 0);
  });

  return (
    <group rotation={[tiltX, 0, tiltZ]}>
      <primitive object={ringObject} />
      <group
        ref={satRef}
        position={[
          Math.cos(initialAngle) * radius,
          0,
          Math.sin(initialAngle) * radius,
        ]}
      >
        {/* Spacecraft bus */}
        <mesh>
          <boxGeometry args={[0.048, 0.036, 0.062]} />
          <meshStandardMaterial
            color="#d8e4f0"
            metalness={0.78}
            roughness={0.28}
          />
        </mesh>
        {/* Photovoltaic solar array wings */}
        <mesh position={[0.095, 0, 0]}>
          <boxGeometry args={[0.125, 0.004, 0.044]} />
          <meshStandardMaterial
            color="#1c476e"
            emissive="#1a4e73"
            emissiveIntensity={0.35}
            metalness={0.6}
            roughness={0.22}
          />
        </mesh>
        <mesh position={[-0.095, 0, 0]}>
          <boxGeometry args={[0.125, 0.004, 0.044]} />
          <meshStandardMaterial
            color="#1c476e"
            emissive="#1a4e73"
            emissiveIntensity={0.35}
            metalness={0.6}
            roughness={0.22}
          />
        </mesh>
        {/* Optical/SAR payload nadir emitter point */}
        <mesh position={[0, 0, 0.036]}>
          <sphereGeometry args={[0.013, 12, 12]} />
          <meshBasicMaterial color={color} />
        </mesh>
      </group>
    </group>
  );
}

interface EarthSceneProps {
  scrollProgress: number;
  pointerRef: React.MutableRefObject<{ x: number; y: number }>;
  reducedMotion: boolean;
  isMobile: boolean;
  onTexturesReady: () => void;
}

function EarthScene({
  scrollProgress,
  pointerRef,
  reducedMotion,
  isMobile,
  onTexturesReady,
}: EarthSceneProps) {
  const planetGroupRef = useRef<THREE.Group>(null);
  const earthMeshRef = useRef<THREE.Mesh>(null);
  const cloudMeshRef = useRef<THREE.Mesh>(null);
  const { camera, gl } = useThree();

  const sunDirection = useMemo(
    () => new THREE.Vector3(-0.68, 0.28, 0.68).normalize(),
    []
  );

  // Load NASA public-domain textures cleanly with disposal on unmount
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
          uSunDir: { value: sunDirection },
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
    };
  }, [textures, earthMaterial, cloudMaterial, atmosphereMaterial]);

  // Initial rotation framing sunlit Europe/Africa + twilight terminator city lights
  const baseRotationY = -1.62;
  const scrollRef = useRef(scrollProgress);
  scrollRef.current = scrollProgress;

  useFrame((_, delta) => {
    const dt = Math.min(delta, 0.05);
    const s = scrollRef.current;

    if (earthMeshRef.current && !reducedMotion) {
      earthMeshRef.current.rotation.y += dt * 0.028;
    }
    if (cloudMeshRef.current && !reducedMotion) {
      cloudMeshRef.current.rotation.y += dt * 0.036;
    }

    // Subtle pointer parallax + scroll-linked planetary framing
    const targetX = (isMobile ? 0.0 : 1.38) - s * (isMobile ? 0.0 : 0.42);
    const targetY = (isMobile ? -1.48 : -0.18) + s * 0.25;
    const targetScale = isMobile ? 1.55 : 2.18 + s * 0.14;

    if (planetGroupRef.current) {
      planetGroupRef.current.position.x = THREE.MathUtils.lerp(
        planetGroupRef.current.position.x,
        targetX,
        0.06
      );
      planetGroupRef.current.position.y = THREE.MathUtils.lerp(
        planetGroupRef.current.position.y,
        targetY,
        0.06
      );
      const nextScale = THREE.MathUtils.lerp(
        planetGroupRef.current.scale.x,
        targetScale,
        0.06
      );
      planetGroupRef.current.scale.setScalar(nextScale);
    }

    const px = reducedMotion ? 0 : pointerRef.current.x * 0.28;
    const py = reducedMotion ? 0 : pointerRef.current.y * 0.16;
    camera.position.x = THREE.MathUtils.lerp(camera.position.x, px, 0.05);
    camera.position.y = THREE.MathUtils.lerp(camera.position.y, py, 0.05);
    camera.position.z = THREE.MathUtils.lerp(
      camera.position.z,
      (isMobile ? 6.6 : 5.75) - s * 0.55,
      0.05
    );
    camera.lookAt(isMobile ? 0 : 0.42, isMobile ? -0.55 : -0.04, 0);
  });

  const segments = isMobile ? 48 : 72;

  return (
    <>
      <ambientLight intensity={0.22} color="#8ab8d8" />
      <directionalLight
        position={[-7.8, 3.4, 5.2]}
        intensity={2.1}
        color="#f6fbff"
      />

      <ProceduralStarfield />

      <group
        ref={planetGroupRef}
        position={[isMobile ? 0 : 1.38, isMobile ? -1.48 : -0.18, 0]}
        scale={isMobile ? 1.55 : 2.18}
        rotation={[0.24, 0, -0.18]}
      >
        {/* Earth surface */}
        <mesh
          ref={earthMeshRef}
          material={earthMaterial}
          rotation={[0, baseRotationY, 0]}
        >
          <sphereGeometry args={[1, segments, segments]} />
        </mesh>

        {/* Cloud layer */}
        <mesh
          ref={cloudMeshRef}
          material={cloudMaterial}
          rotation={[0, baseRotationY + 0.35, 0]}
        >
          <sphereGeometry args={[1.012, segments, segments]} />
        </mesh>

        {/* Atmospheric Rayleigh rim glow */}
        <mesh material={atmosphereMaterial}>
          <sphereGeometry args={[1.078, segments, segments]} />
        </mesh>

        {/* Illustrative Sun-Synchronous Sentinel-2 Optical Orbit */}
        <OrbitingSatellite
          radius={1.23}
          tiltX={1.28}
          tiltZ={0.34}
          speed={0.14}
          initialAngle={0.95}
          color="#79CFE5"
          reducedMotion={reducedMotion}
        />

        {/* Illustrative Sentinel-1 SAR Orbit */}
        <OrbitingSatellite
          radius={1.31}
          tiltX={1.12}
          tiltZ={-0.68}
          speed={0.105}
          initialAngle={3.45}
          color="#38B89A"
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

export function EarthHeroCanvas({ scrollProgress }: EarthHeroCanvasProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const pointerRef = useRef({ x: 0, y: 0 });
  const [webglSupported, setWebglSupported] = useState<boolean>(true);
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

  // Pause WebGL render loop automatically when hero scrolls offscreen
  useEffect(() => {
    const el = containerRef.current;
    if (!el || typeof IntersectionObserver === "undefined") return;
    const obs = new IntersectionObserver(
      ([entry]) => setInView(entry.isIntersecting),
      { threshold: 0.02 }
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
        dpr={isMobile ? [1, 1.25] : [1, 1.75]}
        frameloop={!inView ? "never" : reducedMotion ? "demand" : "always"}
        camera={{ fov: 40, near: 0.1, far: 120, position: [0, 0, 5.75] }}
        gl={{
          antialias: true,
          powerPreference: "high-performance",
          alpha: false,
          toneMapping: THREE.ACESFilmicToneMapping,
          toneMappingExposure: 1.08,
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
        <EarthScene
          scrollProgress={scrollProgress}
          pointerRef={pointerRef}
          reducedMotion={reducedMotion}
          isMobile={isMobile}
          onTexturesReady={() => setTexturesReady(true)}
        />
      </Canvas>
    </div>
  );
}
