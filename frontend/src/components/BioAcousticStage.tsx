import { Component, type ReactNode, useMemo, useRef } from 'react';
import { Canvas, useFrame } from '@react-three/fiber';
import { ContactShadows, Float, OrbitControls, RoundedBox } from '@react-three/drei';
import * as THREE from 'three';
import type { CoreMode } from '../types/medilo';

interface BioAcousticStageProps {
  mode: CoreMode;
  audioLevel?: number;
  pulseKey?: number;
  interactive?: boolean;
  className?: string;
}

const MODE_PALETTE: Record<
  CoreMode,
  { primary: string; secondary: string; trim: string; visorGlow: string }
> = {
  idle: {
    primary: '#1F2DE6',
    secondary: '#4F6BFF',
    trim: '#1F2DE6',
    visorGlow: '#5B76FF',
  },
  analyzing: {
    primary: '#0284C7',
    secondary: '#38BDF8',
    trim: '#1F2DE6',
    visorGlow: '#38BDF8',
  },
  speaking: {
    primary: '#059669',
    secondary: '#1F2DE6',
    trim: '#059669',
    visorGlow: '#34D399',
  },
  alert: {
    primary: '#D97706',
    secondary: '#DC2626',
    trim: '#D97706',
    visorGlow: '#FBBF24',
  },
};

function PorcelainCompanionAvatar({
  mode,
  audioLevel,
  pulseKey,
}: {
  mode: CoreMode;
  audioLevel: number;
  pulseKey: number;
}) {
  const rootRef = useRef<THREE.Group>(null);
  const headRef = useRef<THREE.Group>(null);
  const leftEyeRef = useRef<THREE.Mesh>(null);
  const rightEyeRef = useRef<THREE.Mesh>(null);
  const mouthBarRef = useRef<THREE.Mesh>(null);
  const voiceCoreRef = useRef<THREE.Mesh>(null);
  const scanRingRef = useRef<THREE.Mesh>(null);
  const orbitRingARef = useRef<THREE.Mesh>(null);
  const orbitRingBRef = useRef<THREE.Mesh>(null);
  const haloRef = useRef<THREE.Group>(null);

  const lastPulseRef = useRef(pulseKey);
  const shockRef = useRef(0);
  const palette = MODE_PALETTE[mode];

  const haloBars = useMemo(() => {
    const count = 36;
    return Array.from({ length: count }, (_, i) => {
      const angle = (i / count) * Math.PI * 2;
      return {
        angle,
        x: Math.cos(angle) * 1.46,
        z: Math.sin(angle) * 1.46,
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

    if (rootRef.current) {
      rootRef.current.position.y = Math.sin(t * 1.55) * 0.06;
      const targetScale = 1.0 + shockRef.current * 0.07;
      const s = THREE.MathUtils.lerp(rootRef.current.scale.x, targetScale, 0.14);
      rootRef.current.scale.setScalar(s);
    }

    if (headRef.current) {
      const targetRotY =
        mode === 'analyzing' ? Math.sin(t * 1.9) * 0.25 : state.pointer.x * 0.32;
      const targetRotX =
        mode === 'analyzing' ? -0.05 + Math.cos(t * 1.4) * 0.05 : -state.pointer.y * 0.2;
      headRef.current.rotation.y = THREE.MathUtils.lerp(headRef.current.rotation.y, targetRotY, 0.09);
      headRef.current.rotation.x = THREE.MathUtils.lerp(headRef.current.rotation.x, targetRotX, 0.09);
    }

    // Natural eye blinking
    const blinkCycle = t % 4.1;
    const isBlinking = blinkCycle > 3.95;
    const eyeScaleY = isBlinking
      ? 0.12
      : mode === 'analyzing'
        ? 0.74
        : 1.0 + shockRef.current * 0.22;

    if (leftEyeRef.current && rightEyeRef.current) {
      leftEyeRef.current.scale.y = THREE.MathUtils.lerp(leftEyeRef.current.scale.y, eyeScaleY, 0.35);
      rightEyeRef.current.scale.y = THREE.MathUtils.lerp(rightEyeRef.current.scale.y, eyeScaleY, 0.35);
    }

    // Voice aperture animation
    if (mouthBarRef.current) {
      const mouthScale =
        mode === 'speaking'
          ? 0.65 + audioLevel * 1.9 + Math.abs(Math.sin(t * 14)) * 0.45
          : mode === 'analyzing'
            ? 0.45 + Math.abs(Math.sin(t * 5)) * 0.22
            : 0.24;
      mouthBarRef.current.scale.y = THREE.MathUtils.lerp(mouthBarRef.current.scale.y, mouthScale, 0.28);
    }

    // Chest acoustic resonator pulse
    if (voiceCoreRef.current) {
      const coreScale =
        1.0 +
        shockRef.current * 0.3 +
        (mode === 'speaking' ? audioLevel * 0.4 : 0.05 * Math.sin(t * 2.5));
      voiceCoreRef.current.scale.setScalar(
        THREE.MathUtils.lerp(voiceCoreRef.current.scale.x, coreScale, 0.18)
      );
      voiceCoreRef.current.rotation.y += delta * (mode === 'speaking' ? 1.8 : 0.45);
    }

    if (scanRingRef.current) {
      scanRingRef.current.position.y = 0.22 + Math.sin(t * 2.4) * 1.18;
      scanRingRef.current.rotation.z += delta * 2.1;
    }

    if (orbitRingARef.current) {
      orbitRingARef.current.rotation.z += delta * (mode === 'analyzing' ? 0.7 : 0.2);
      orbitRingARef.current.rotation.x = 1.08 + Math.sin(t * 0.6) * 0.05;
    }

    if (orbitRingBRef.current) {
      orbitRingBRef.current.rotation.z -= delta * 0.16;
      orbitRingBRef.current.rotation.y = -0.35 + Math.cos(t * 0.5) * 0.05;
    }

    if (haloRef.current) {
      haloRef.current.rotation.y -= delta * 0.24;
      haloRef.current.children.forEach((child, idx) => {
        const wave =
          mode === 'speaking'
            ? 0.35 + audioLevel * 1.65 * (0.5 + 0.5 * Math.sin(t * 11 + idx * 0.5))
            : mode === 'analyzing'
              ? 0.28 + 0.34 * Math.abs(Math.sin(t * 4.5 + idx * 0.35))
              : 0.16 + 0.05 * Math.sin(t * 2 + idx * 0.4);
        child.scale.y = THREE.MathUtils.lerp(child.scale.y, wave, 0.22);
      });
    }
  });

  return (
    <>
      {/* Crisp Precision Studio Lighting */}
      <ambientLight intensity={0.95} color="#FFFFFF" />
      <directionalLight position={[4.5, 6.5, 5.5]} intensity={1.7} color="#FFFFFF" />
      <directionalLight position={[-4.5, 2.5, -2.5]} intensity={0.65} color="#DBEAFE" />
      <pointLight position={[0, 1.2, 3.2]} intensity={1.3} color={palette.primary} />

      <Float speed={1.25} rotationIntensity={0.07} floatIntensity={0.18}>
        <group ref={rootRef} position={[0, -0.05, 0]}>
          {/* Head & Carbon Visor */}
          <group ref={headRef} position={[0, 0.68, 0]}>
            {/* Ceramic White Head Shell */}
            <RoundedBox args={[1.38, 1.12, 1.12]} radius={0.4} smoothness={6}>
              <meshStandardMaterial color="#FFFFFF" roughness={0.16} metalness={0.08} />
            </RoundedBox>

            {/* Deep Carbon Glass Visor */}
            <RoundedBox
              args={[1.14, 0.72, 0.16]}
              radius={0.24}
              smoothness={5}
              position={[0, 0.02, 0.51]}
            >
              <meshStandardMaterial color="#0B0C0E" roughness={0.08} metalness={0.72} />
            </RoundedBox>

            {/* Expressive Glowing Eyes */}
            <mesh ref={leftEyeRef} position={[-0.26, 0.08, 0.6]}>
              <capsuleGeometry args={[0.075, 0.11, 8, 16]} />
              <meshStandardMaterial
                color={palette.visorGlow}
                emissive={palette.visorGlow}
                emissiveIntensity={1.5}
                roughness={0.15}
              />
            </mesh>
            <mesh ref={rightEyeRef} position={[0.26, 0.08, 0.6]}>
              <capsuleGeometry args={[0.075, 0.11, 8, 16]} />
              <meshStandardMaterial
                color={palette.visorGlow}
                emissive={palette.visorGlow}
                emissiveIntensity={1.5}
                roughness={0.15}
              />
            </mesh>

            {/* Voice Aperture Bar */}
            <mesh ref={mouthBarRef} position={[0, -0.17, 0.6]}>
              <boxGeometry args={[0.32, 0.06, 0.03]} />
              <meshStandardMaterial
                color={palette.secondary}
                emissive={palette.secondary}
                emissiveIntensity={mode === 'speaking' ? 1.6 : 0.75}
              />
            </mesh>

            {/* Anodized Cobalt Ear Receivers */}
            <mesh position={[-0.73, 0.02, 0]} rotation={[0, 0, Math.PI / 2]}>
              <cylinderGeometry args={[0.17, 0.17, 0.12, 24]} />
              <meshStandardMaterial color={palette.trim} roughness={0.22} metalness={0.65} />
            </mesh>
            <mesh position={[0.73, 0.02, 0]} rotation={[0, 0, Math.PI / 2]}>
              <cylinderGeometry args={[0.17, 0.17, 0.12, 24]} />
              <meshStandardMaterial color={palette.trim} roughness={0.22} metalness={0.65} />
            </mesh>

            {/* Cobalt Top Clinical Crest Ring */}
            <mesh position={[0, 0.61, 0]} rotation={[Math.PI / 2, 0, 0]}>
              <torusGeometry args={[0.25, 0.024, 14, 48]} />
              <meshStandardMaterial color={palette.trim} roughness={0.22} metalness={0.68} />
            </mesh>
          </group>

          {/* Brushed Graphite Neck Gimbal */}
          <mesh position={[0, 0.02, 0]}>
            <cylinderGeometry args={[0.21, 0.27, 0.26, 24]} />
            <meshStandardMaterial color="#272A30" roughness={0.28} metalness={0.72} />
          </mesh>

          {/* Ceramic Torso */}
          <group position={[0, -0.56, 0]}>
            <RoundedBox args={[1.56, 0.94, 0.9]} radius={0.36} smoothness={6}>
              <meshStandardMaterial color="#F4F6F9" roughness={0.18} metalness={0.06} />
            </RoundedBox>

            {/* Cobalt Stethoscope Collar Accent */}
            <mesh position={[0, 0.43, 0.04]} rotation={[Math.PI / 2 + 0.18, 0, 0]}>
              <torusGeometry args={[0.42, 0.028, 16, 64]} />
              <meshStandardMaterial color={palette.trim} roughness={0.24} metalness={0.68} />
            </mesh>

            {/* Glowing Emerald/Amber Chest Acoustic Core */}
            <mesh ref={voiceCoreRef} position={[0, 0.04, 0.47]}>
              <icosahedronGeometry args={[0.21, 1]} />
              <meshStandardMaterial
                color={palette.primary}
                emissive={palette.primary}
                emissiveIntensity={mode === 'speaking' ? 1.45 + audioLevel : 0.75}
                roughness={0.18}
                metalness={0.15}
              />
            </mesh>
          </group>

          {/* Active MRI Scan Ring */}
          {mode === 'analyzing' && (
            <mesh ref={scanRingRef} rotation={[Math.PI / 2, 0, 0]}>
              <torusGeometry args={[1.38, 0.025, 16, 96]} />
              <meshStandardMaterial
                color="#0284C7"
                emissive="#0284C7"
                emissiveIntensity={1.2}
                transparent
                opacity={0.85}
              />
            </mesh>
          )}

          {/* Dual Cobalt & Precision Orbit Rings */}
          <mesh ref={orbitRingARef} position={[0, 0.15, 0]} rotation={[1.08, 0.25, 0]}>
            <torusGeometry args={[1.8, 0.015, 16, 120]} />
            <meshStandardMaterial
              color={palette.trim}
              roughness={0.24}
              metalness={0.68}
              transparent
              opacity={0.72}
            />
          </mesh>
          <mesh ref={orbitRingBRef} position={[0, 0.15, 0]} rotation={[-0.85, -0.35, 0]}>
            <torusGeometry args={[2.02, 0.012, 16, 120]} />
            <meshStandardMaterial
              color={palette.secondary}
              emissive={palette.secondary}
              emissiveIntensity={0.45}
              transparent
              opacity={0.45}
            />
          </mesh>

          {/* 3D Acoustic Spectrum Halo */}
          <group ref={haloRef} position={[0, -0.5, 0]}>
            {haloBars.map((bar, i) => (
              <mesh key={i} position={[bar.x, 0, bar.z]} rotation={[0, -bar.angle, 0]}>
                <boxGeometry args={[0.032, 0.48, 0.032]} />
                <meshStandardMaterial
                  color={i % 2 === 0 ? palette.primary : palette.trim}
                  emissive={i % 2 === 0 ? palette.primary : palette.trim}
                  emissiveIntensity={mode === 'speaking' ? 0.95 : 0.28}
                  transparent
                  opacity={mode === 'speaking' ? 0.92 : 0.45}
                />
              </mesh>
            ))}
          </group>
        </group>
      </Float>

      <ContactShadows
        position={[0, -1.65, 0]}
        opacity={0.24}
        scale={6}
        blur={2.2}
        far={3.5}
        color="#0B0C0E"
      />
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
            className="h-52 w-52 rounded-full border-2 border-[#DFD9CE] bg-white shadow-xl"
            style={{
              background: `radial-gradient(circle at 35% 35%, #FFFFFF, ${color}25)`,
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
  interactive = false,
  className = '',
}: BioAcousticStageProps) {
  return (
    <div
      className={`relative h-full w-full select-none ${interactive ? 'cursor-grab active:cursor-grabbing' : ''} ${className}`}
      aria-hidden="true"
    >
      <WebGLErrorBoundary mode={mode}>
        <Canvas
          dpr={[1, 1.75]}
          camera={{ position: [0, 0.2, 5.2], fov: 42 }}
          gl={{ antialias: true, alpha: true, powerPreference: 'high-performance' }}
        >
          <PorcelainCompanionAvatar mode={mode} audioLevel={audioLevel} pulseKey={pulseKey} />
          {interactive && (
            <OrbitControls
              enableZoom={false}
              enablePan={false}
              enableDamping
              dampingFactor={0.06}
              rotateSpeed={0.65}
            />
          )}
        </Canvas>
      </WebGLErrorBoundary>
    </div>
  );
}
