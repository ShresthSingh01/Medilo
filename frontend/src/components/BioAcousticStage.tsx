import { Component, type ReactNode, useMemo, useRef } from 'react';
import { Canvas, useFrame } from '@react-three/fiber';
import { Float } from '@react-three/drei';
import * as THREE from 'three';
import type { CoreMode } from '../types/medilo';

interface BioAcousticStageProps {
  mode: CoreMode;
  audioLevel?: number;
  pulseKey?: number;
  className?: string;
}

const MODE_PALETTE: Record<
  CoreMode,
  { primary: string; secondary: string; shaderA: string; shaderB: string }
> = {
  idle: {
    primary: '#2DD4BF',
    secondary: '#38BDF8',
    shaderA: '#083344',
    shaderB: '#042F2E',
  },
  analyzing: {
    primary: '#22D3EE',
    secondary: '#2DD4BF',
    shaderA: '#0E7490',
    shaderB: '#082F49',
  },
  speaking: {
    primary: '#5EEAD4',
    secondary: '#22D3EE',
    shaderA: '#0F766E',
    shaderB: '#0C4A6E',
  },
  alert: {
    primary: '#F59E0B',
    secondary: '#FB7185',
    shaderA: '#78350F',
    shaderB: '#4C0519',
  },
};

const CAUSTIC_VERTEX = /* glsl */ `
  varying vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

const CAUSTIC_FRAGMENT = /* glsl */ `
  uniform float uTime;
  uniform float uIntensity;
  uniform vec3 uColorA;
  uniform vec3 uColorB;
  varying vec2 vUv;

  void main() {
    vec2 p = vUv * 2.0 - 1.0;
    float r = length(p);

    float w1 = sin(p.x * 3.4 + uTime * 0.65) * cos(p.y * 2.9 - uTime * 0.5);
    float w2 = sin((p.x + p.y) * 4.5 - uTime * 0.85);
    float caustic = pow(abs(w1 + w2) * 0.5, 1.6);

    float vignette = smoothstep(1.35, 0.15, r);
    vec3 col = mix(uColorA, uColorB, 0.5 + 0.5 * sin(uTime * 0.3 + p.x));
    float alpha = caustic * vignette * uIntensity;

    gl_FragColor = vec4(col * (1.2 + caustic), alpha);
  }
`;

function CausticBackdrop({ mode, audioLevel }: { mode: CoreMode; audioLevel: number }) {
  const matRef = useRef<THREE.ShaderMaterial>(null);
  const palette = MODE_PALETTE[mode];

  const uniforms = useMemo(
    () => ({
      uTime: { value: 0 },
      uIntensity: { value: 0.35 },
      uColorA: { value: new THREE.Color(palette.shaderA) },
      uColorB: { value: new THREE.Color(palette.shaderB) },
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    []
  );

  useFrame((state) => {
    if (!matRef.current) return;
    matRef.current.uniforms.uTime.value =
      state.clock.elapsedTime * (mode === 'analyzing' ? 1.8 : 1.0);
    const targetIntensity =
      mode === 'speaking'
        ? 0.42 + audioLevel * 0.45
        : mode === 'analyzing'
          ? 0.55
          : 0.32;
    matRef.current.uniforms.uIntensity.value = THREE.MathUtils.lerp(
      matRef.current.uniforms.uIntensity.value,
      targetIntensity,
      0.08
    );
    matRef.current.uniforms.uColorA.value.lerp(new THREE.Color(palette.shaderA), 0.06);
    matRef.current.uniforms.uColorB.value.lerp(new THREE.Color(palette.shaderB), 0.06);
  });

  return (
    <mesh position={[0, 0, -3.5]}>
      <planeGeometry args={[18, 12]} />
      <shaderMaterial
        ref={matRef}
        vertexShader={CAUSTIC_VERTEX}
        fragmentShader={CAUSTIC_FRAGMENT}
        uniforms={uniforms}
        transparent
        depthWrite={false}
        blending={THREE.AdditiveBlending}
      />
    </mesh>
  );
}

function DnaHelix({
  mode,
  audioLevel,
  pulseKey,
}: {
  mode: CoreMode;
  audioLevel: number;
  pulseKey: number;
}) {
  const groupRef = useRef<THREE.Group>(null);
  const scanRingRef = useRef<THREE.Mesh>(null);
  const haloRef = useRef<THREE.Group>(null);
  const lastPulseRef = useRef(pulseKey);
  const shockRef = useRef(0);

  const palette = MODE_PALETTE[mode];

  const rungs = useMemo(() => {
    const count = 20;
    const items: Array<{
      y: number;
      angle: number;
      posA: [number, number, number];
      posB: [number, number, number];
    }> = [];
    const radius = 0.88;
    const height = 3.8;
    for (let i = 0; i < count; i++) {
      const t = i / (count - 1);
      const y = (t - 0.5) * height;
      const angle = t * Math.PI * 3.4;
      const x = Math.cos(angle) * radius;
      const z = Math.sin(angle) * radius;
      items.push({
        y,
        angle,
        posA: [x, y, z],
        posB: [-x, y, -z],
      });
    }
    return items;
  }, []);

  const particles = useMemo(() => {
    const count = 180;
    const arr = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      const phi = Math.acos(1 - (2 * (i + 0.5)) / count);
      const theta = Math.PI * (1 + Math.sqrt(5)) * i;
      const r = 2.0 + (i % 6) * 0.18;
      arr[i * 3] = r * Math.sin(phi) * Math.cos(theta);
      arr[i * 3 + 1] = r * Math.sin(phi) * Math.sin(theta);
      arr[i * 3 + 2] = r * Math.cos(phi);
    }
    return arr;
  }, []);

  const haloBars = useMemo(() => {
    const count = 48;
    return Array.from({ length: count }, (_, i) => {
      const angle = (i / count) * Math.PI * 2;
      return {
        angle,
        x: Math.cos(angle) * 1.65,
        z: Math.sin(angle) * 1.65,
      };
    });
  }, []);

  useFrame((state, delta) => {
    const t = state.clock.elapsedTime;

    if (lastPulseRef.current !== pulseKey) {
      lastPulseRef.current = pulseKey;
      shockRef.current = 1.0;
    }
    shockRef.current = THREE.MathUtils.lerp(shockRef.current, 0, 0.08);

    if (groupRef.current) {
      const rotSpeed = mode === 'analyzing' ? 1.15 : mode === 'speaking' ? 0.55 : 0.28;
      groupRef.current.rotation.y += delta * rotSpeed;
      groupRef.current.rotation.x = THREE.MathUtils.lerp(
        groupRef.current.rotation.x,
        state.pointer.y * 0.28,
        0.06
      );
      groupRef.current.rotation.z = THREE.MathUtils.lerp(
        groupRef.current.rotation.z,
        -state.pointer.x * 0.22 + 0.18,
        0.06
      );

      const targetScale =
        1.0 +
        shockRef.current * 0.22 +
        (mode === 'speaking' ? audioLevel * 0.14 : 0);
      const s = THREE.MathUtils.lerp(groupRef.current.scale.x, targetScale, 0.14);
      groupRef.current.scale.setScalar(s);
    }

    if (scanRingRef.current) {
      scanRingRef.current.position.y = Math.sin(t * 2.2) * 1.85;
      scanRingRef.current.rotation.z += delta * 1.8;
    }

    if (haloRef.current) {
      haloRef.current.rotation.y -= delta * 0.24;
      haloRef.current.children.forEach((child, idx) => {
        const wave =
          mode === 'speaking'
            ? 0.35 + audioLevel * 1.9 * (0.5 + 0.5 * Math.sin(t * 10 + idx * 0.5))
            : mode === 'analyzing'
              ? 0.25 + 0.35 * Math.abs(Math.sin(t * 4 + idx * 0.3))
              : 0.16 + 0.08 * Math.sin(t * 2 + idx * 0.4);
        child.scale.y = THREE.MathUtils.lerp(child.scale.y, wave, 0.22);
      });
    }
  });

  return (
    <>
      <ambientLight intensity={0.45} />
      <directionalLight position={[4, 5, 5]} intensity={1.4} color="#F8FAFC" />
      <pointLight position={[-3, 1, 3]} intensity={2.4} color={palette.primary} />
      <pointLight position={[3, -2, 2]} intensity={1.6} color={palette.secondary} />

      <Float speed={1.4} rotationIntensity={0.18} floatIntensity={0.35}>
        <group ref={groupRef}>
          {/* DNA Base Pairs */}
          {rungs.map((rung, idx) => (
            <group key={idx}>
              <mesh position={rung.posA}>
                <sphereGeometry args={[0.085, 16, 16]} />
                <meshStandardMaterial
                  color={palette.primary}
                  emissive={palette.primary}
                  emissiveIntensity={mode === 'speaking' ? 0.9 + audioLevel : 0.65}
                  roughness={0.2}
                />
              </mesh>
              <mesh position={rung.posB}>
                <sphereGeometry args={[0.085, 16, 16]} />
                <meshStandardMaterial
                  color={palette.secondary}
                  emissive={palette.secondary}
                  emissiveIntensity={mode === 'speaking' ? 0.8 + audioLevel : 0.55}
                  roughness={0.2}
                />
              </mesh>
              <mesh
                position={[0, rung.y, 0]}
                rotation={[0, -rung.angle, Math.PI / 2]}
              >
                <cylinderGeometry args={[0.016, 0.016, 1.72, 8]} />
                <meshStandardMaterial
                  color="#94A3B8"
                  emissive={palette.primary}
                  emissiveIntensity={0.25}
                  transparent
                  opacity={0.55}
                />
              </mesh>
            </group>
          ))}

          {/* Volumetric MRI Scan Ring (visible during Analyzing) */}
          {mode === 'analyzing' && (
            <mesh ref={scanRingRef} rotation={[Math.PI / 2, 0, 0]}>
              <torusGeometry args={[1.38, 0.025, 16, 96]} />
              <meshStandardMaterial
                color="#22D3EE"
                emissive="#22D3EE"
                emissiveIntensity={1.6}
                transparent
                opacity={0.88}
              />
            </mesh>
          )}

          {/* 3D Acoustic Spectrum Halo */}
          <group ref={haloRef} position={[0, -0.1, 0]}>
            {haloBars.map((bar, i) => (
              <mesh
                key={i}
                position={[bar.x, 0, bar.z]}
                rotation={[0, -bar.angle, 0]}
              >
                <boxGeometry args={[0.032, 0.55, 0.032]} />
                <meshStandardMaterial
                  color={i % 2 === 0 ? palette.primary : palette.secondary}
                  emissive={i % 2 === 0 ? palette.primary : palette.secondary}
                  emissiveIntensity={mode === 'speaking' ? 1.15 : 0.45}
                  transparent
                  opacity={mode === 'speaking' ? 0.88 : 0.35}
                />
              </mesh>
            ))}
          </group>

          {/* Bioluminescent Particle Cloud */}
          <points>
            <bufferGeometry>
              <bufferAttribute attach="attributes-position" args={[particles, 3]} />
            </bufferGeometry>
            <pointsMaterial
              size={0.04}
              color={palette.primary}
              transparent
              opacity={0.72}
              sizeAttenuation
              blending={THREE.AdditiveBlending}
            />
          </points>
        </group>
      </Float>
    </>
  );
}

class WebGLErrorBoundary extends Component<
  { children: ReactNode; mode: CoreMode },
  { hasError: boolean }
> {
  state = { hasError: false };

  static getDerivedStateFromError() {
    return { hasError: true };
  }

  render() {
    if (this.state.hasError) {
      const color = MODE_PALETTE[this.props.mode].primary;
      return (
        <div className="flex h-full w-full items-center justify-center">
          <div
            className="h-52 w-52 rounded-full blur-[2px] animate-pulse"
            style={{
              background: `radial-gradient(circle at 35% 35%, ${color}, rgba(5,8,15,0.9))`,
              boxShadow: `0 0 80px ${color}44`,
            }}
          />
        </div>
      );
    }
    return this.props.children;
  }
}

export function BioAcousticStage({
  mode,
  audioLevel = 0,
  pulseKey = 0,
  className = '',
}: BioAcousticStageProps) {
  return (
    <div className={`relative h-full w-full select-none ${className}`} aria-hidden="true">
      <WebGLErrorBoundary mode={mode}>
        <Canvas
          dpr={[1, 2]}
          camera={{ position: [0, 0, 5.8], fov: 42 }}
          gl={{ antialias: true, alpha: true, powerPreference: 'high-performance' }}
        >
          <CausticBackdrop mode={mode} audioLevel={audioLevel} />
          <DnaHelix mode={mode} audioLevel={audioLevel} pulseKey={pulseKey} />
        </Canvas>
      </WebGLErrorBoundary>
    </div>
  );
}
