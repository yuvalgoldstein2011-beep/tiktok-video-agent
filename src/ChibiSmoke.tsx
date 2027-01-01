import React from 'react';
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from 'remotion';
import { ThreeCanvas } from '@remotion/three';
import { useFrame, useThree } from '@react-three/fiber';
import * as THREE from 'three';
import { ENVIRONMENTS } from './three/environments';
import { ChibiCharacter } from './three/ChibiCharacter';
import type { Appearance } from './types';

const HERO: Appearance = {
  skin: '#8D5524',
  shirt: '#FF6B1A',
  pants: '#3B4A6B',
  hair: '#231A2B',
  accent: '#FFFFFF',
  eyeShadow: '#6B4F6B',
  outfit: 'hoodie',
  hairStyle: 'dreads',
  glasses: false,
  gender: 'male',
  scale: 1,
};

const SmileOrbit: React.FC<{ t: number }> = ({ t }) => {
  const camera = useThree((s) => s.camera) as THREE.PerspectiveCamera;
  useFrame(() => {
    const a = Math.sin(t * 0.5) * 0.75;
    camera.position.set(Math.sin(a) * 6.2, 1.7, Math.cos(a) * 6.2);
    camera.lookAt(0, 1.35, 0);
    if (camera.isPerspectiveCamera) {
      camera.fov = 34;
      camera.updateProjectionMatrix();
    }
  });
  return null;
};

/** Tiny 3D smoke-test film used by CI to prove that WebGL + chibi rig + environment render. */
export const ChibiSmoke: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const t = frame / fps;
  const Office = ENVIRONMENTS.office;
  const waveT = Math.floor((t * 1000) / 1300) % 2;
  return (
    <AbsoluteFill style={{ backgroundColor: '#0B0A14' }}>
      <ThreeCanvas
        width={width}
        height={height}
        shadows
        dpr={1}
        gl={{ antialias: true, powerPreference: 'high-performance' }}
        camera={{ fov: 34, near: 0.1, far: 90, position: [0, 1.7, 6.2] }}
        style={{ position: 'absolute', top: 0, left: 0 }}
      >
        <Office t={t} />
        <SmileOrbit t={t} />
        <pointLight position={[0.6, 2.9, 2.2]} intensity={9} distance={6} decay={2} color="#FFF0D2" />
        <ChibiCharacter
          appearance={HERO}
          seed={3.3}
          emotion={waveT ? 'excited' : 'happy'}
          action={waveT ? 'wave' : 'point'}
          actionProgress={waveT}
          talking
          mouthOpen={Math.abs(Math.sin(t * 6.2))}
          time={t}
          frame={frame}
          position={[0, 0, 0.25]}
          rotationY={0.1}
          reaction={0.5}
          castShadow
        />
      </ThreeCanvas>
      <div
        style={{
          position: 'absolute',
          bottom: 150,
          left: 0,
          right: 0,
          textAlign: 'center',
          fontFamily: 'Montserrat, sans-serif',
          fontWeight: 900,
          fontSize: 84,
          color: '#FFE14D',
          WebkitTextStroke: '10px #170A24',
          paintOrder: 'stroke fill',
        }}
      >
        CHIBI SMOKE TEST
      </div>
    </AbsoluteFill>
  );
};
