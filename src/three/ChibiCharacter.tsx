import React from 'react';
import * as THREE from 'three';
import type { Appearance } from '../types';
import { clamp01, lerp, rand, shade } from '../theme';

export type ChibiProps = {
  appearance: Appearance;
  seed: number;
  emotion?: string;
  action?: string;
  actionProgress?: number;
  talking?: boolean;
  mouthOpen?: number;
  time: number;
  frame: number;
  position?: [number, number, number];
  rotationY?: number;
  reaction?: number;
  castShadow?: boolean;
};

type ArmPose = { rx: number; rz: number };

type EmotionSpec = {
  browY: number;
  browTilt: number;
  browAsym: number;
  eyeOpen: number;
  mouthW: number;
  mouthH: number;
  smile: number;
  tilt: number;
  blush: number;
};

const EMOTIONS: Record<string, EmotionSpec> = {
  neutral: { browY: 0, browTilt: 0.04, browAsym: 0, eyeOpen: 1.0, mouthW: 1.0, mouthH: 0.34, smile: 0.15, tilt: 0, blush: 0.2 },
  deadpan: { browY: -0.02, browTilt: 0.0, browAsym: 0, eyeOpen: 0.9, mouthW: 0.9, mouthH: 0.24, smile: 0.0, tilt: 0.03, blush: 0.12 },
  happy: { browY: 0.05, browTilt: -0.12, browAsym: 0, eyeOpen: 1.0, mouthW: 1.25, mouthH: 0.62, smile: 0.7, tilt: 0.06, blush: 0.6 },
  excited: { browY: 0.08, browTilt: -0.16, browAsym: 0, eyeOpen: 1.12, mouthW: 1.3, mouthH: 0.86, smile: 0.8, tilt: -0.04, blush: 0.5 },
  shocked: { browY: 0.12, browTilt: -0.2, browAsym: 0, eyeOpen: 1.22, mouthW: 0.82, mouthH: 1.05, smile: -0.1, tilt: -0.05, blush: 0.05 },
  angry: { browY: -0.04, browTilt: 0.42, browAsym: 0, eyeOpen: 0.9, mouthW: 1.15, mouthH: 0.42, smile: -0.45, tilt: 0.02, blush: 0.45 },
  scared: { browY: 0.09, browTilt: -0.3, browAsym: 0, eyeOpen: 1.16, mouthW: 0.95, mouthH: 0.8, smile: -0.35, tilt: -0.03, blush: 0.0 },
  sad: { browY: 0.04, browTilt: -0.36, browAsym: 0, eyeOpen: 0.95, mouthW: 0.9, mouthH: 0.34, smile: -0.5, tilt: 0.09, blush: 0.2 },
  smug: { browY: 0.01, browTilt: 0.16, browAsym: 0.04, eyeOpen: 0.8, mouthW: 1.18, mouthH: 0.44, smile: 0.55, tilt: -0.07, blush: 0.25 },
  confused: { browY: 0.02, browTilt: -0.1, browAsym: 0.07, eyeOpen: 1.05, mouthW: 0.8, mouthH: 0.5, smile: -0.15, tilt: 0.11, blush: 0.2 },
  disgusted: { browY: -0.03, browTilt: 0.3, browAsym: 0, eyeOpen: 0.72, mouthW: 1.0, mouthH: 0.36, smile: -0.6, tilt: 0.05, blush: 0.05 },
  crying: { browY: 0.04, browTilt: -0.4, browAsym: 0, eyeOpen: 0.85, mouthW: 1.05, mouthH: 0.7, smile: -0.6, tilt: 0.06, blush: 0.6 },
};

export function emotionSpec(name: string | undefined): EmotionSpec {
  return EMOTIONS[(name || 'neutral').toLowerCase()] ?? EMOTIONS.neutral;
}

function idleArm(t: number, seed: number, side: number, energy: number): ArmPose {
  return {
    rx: 0.06 + 0.05 * Math.sin(t * 1.7 + seed + side) - energy * 0.18,
    rz: 0.3 + 0.03 * Math.sin(t * 2.1 + seed * 2 + side) + energy * 0.08,
  };
}

function talkArm(t: number, seed: number, phase: number): ArmPose {
  return {
    rx: -0.5 - 0.42 * Math.pow(Math.abs(Math.sin(t * 2.9 + seed + phase)), 1.4),
    rz: 0.42 + 0.26 * Math.sin(t * 2.3 + seed * 1.3 + phase),
  };
}

/** Returns target arm poses for a story action verb, animated over time. */
export function armPoses(action: string, p: number, t: number, seed: number, talking: boolean): { R: ArmPose; L: ArmPose } {
  const R0 = idleArm(t, seed, 0, talking ? 0.7 : 0.15);
  const L0 = idleArm(t, seed, 1.7, talking ? 0.7 : 0.15);
  const talkR = talking ? talkArm(t, seed, 0.0) : R0;
  const talkL = talking ? talkArm(t, seed, 1.4) : L0;
  const a = (action || 'idle').toLowerCase();
  switch (a) {
    case 'wave':
      return { R: { rx: -0.15, rz: 2.28 + 0.3 * Math.sin(t * 9.5 + seed) }, L: talkL };
    case 'point':
      return { R: { rx: -1.48 - 0.07 * Math.sin(t * 9 + seed), rz: 0.1 + 0.05 * Math.sin(t * 6) }, L: L0 };
    case 'reach':
      return { R: { rx: -1.2 - 0.35 * Math.sin(clamp01(p) * Math.PI), rz: 0.22 }, L: L0 };
    case 'peer':
      return { R: { rx: -1.0, rz: -0.15 }, L: { rx: -1.0, rz: -0.15 } };
    case 'freeze':
      return { R: { rx: -0.18, rz: 0.62 }, L: { rx: -0.18, rz: 0.62 } };
    case 'creep':
    case 'tiptoe':
      return {
        R: { rx: -0.75 + 0.12 * Math.sin(t * 7 + seed), rz: 0.35 },
        L: { rx: -0.75 - 0.12 * Math.sin(t * 7 + seed), rz: 0.35 },
      };
    case 'stop':
      return { R: { rx: -1.56, rz: 0.12 }, L: L0 };
    case 'watch':
      return { R: { rx: -0.55, rz: 0.85 }, L: { rx: -0.55, rz: 0.85 } };
    case 'race':
      return {
        R: { rx: 0.75 * Math.sin(t * 11 + seed), rz: 0.34 },
        L: { rx: -0.75 * Math.sin(t * 11 + seed), rz: 0.34 },
      };
    case 'bang': {
      const k = clamp01(p / 0.45);
      const lift = Math.sin(k * Math.PI * 0.5);
      return { R: { rx: lerp(-0.7, -2.45, lift) + (p > 0.45 ? Math.sin(clamp01((p - 0.45) / 0.2) * Math.PI) * 1.2 : 0), rz: 0.2 }, L: L0 };
    }
    case 'shrug':
      return { R: { rx: -0.45, rz: 1.08 + 0.12 * Math.sin(t * 7) }, L: { rx: -0.45, rz: 1.08 + 0.12 * Math.sin(t * 7 + 0.6) } };
    case 'whisk':
      return { R: { rx: -1.05 + 0.2 * Math.sin(t * 14), rz: 0.32 + 0.28 * Math.cos(t * 14) }, L: L0 };
    case 'confess':
      return { R: { rx: -0.95, rz: -0.78 }, L: talkL };
    case 'dunk':
      return { R: { rx: -1.0 - 0.55 * Math.sin(t * 7 + seed), rz: -0.14 }, L: L0 };
    case 'open':
      return { R: { rx: -0.95 - 0.22 * Math.sin(p * Math.PI * 2), rz: 0.68 }, L: { rx: -0.95 + 0.22 * Math.sin(p * Math.PI * 2), rz: 0.68 } };
    case 'bite':
      return { R: { rx: -1.35 - 0.16 * Math.sin(t * 9), rz: -0.55 }, L: L0 };
    case 'think':
      return { R: { rx: -1.16, rz: -0.72 }, L: { rx: -0.32, rz: 0.45 } };
    case 'look_down':
      return { R: R0, L: L0 };
    case 'tap_watch':
      return { R: { rx: -1.02, rz: -1.05 + 0.16 * Math.sin(t * 12) }, L: L0 };
    case 'bless':
      return { R: { rx: -0.25, rz: 2.35 + 0.1 * Math.sin(t * 3) }, L: { rx: -0.25, rz: 2.35 + 0.1 * Math.sin(t * 3 + 0.5) } };
    case 'idle':
    default:
      return { R: talkR, L: talking ? talkArm(t, seed, 2.9) : talkL };
  }
}

function actionHeadPose(action: string, p: number, t: number, seed: number): { pitch: number; yaw: number } {
  switch ((action || 'idle').toLowerCase()) {
    case 'look_down':
      return { pitch: 0.42 * Math.sin(clamp01(p / 0.7) * Math.PI * 0.5) + 0.25 * clamp01((p - 0.7) / 0.3), yaw: 0 };
    case 'creep':
    case 'tiptoe':
      return { pitch: 0.1, yaw: 0.3 * Math.sin(t * 1.4 + seed) };
    case 'freeze':
      return { pitch: -0.03, yaw: 0 };
    case 'bite':
      return { pitch: 0.1 + 0.05 * Math.sin(t * 9), yaw: 0 };
    case 'peer':
      return { pitch: 0.22, yaw: 0 };
    case 'think':
      return { pitch: -0.05, yaw: 0.2 };
    case 'shrug':
      return { pitch: -0.06, yaw: 0.08 * Math.sin(t * 3) };
    case 'confess':
      return { pitch: 0.04, yaw: 0.1 };
    default:
      return { pitch: 0, yaw: 0 };
  }
}

// --------------------------------------------------------------------------- hair
const DREAD_ANGLES = [64, 94, 124, 152, 180, 208, 236, 266, 296];

function Dreads({ color, shadow }: { color: string; shadow: boolean }) {
  const beads: { x: number; y: number; z: number; s: number; key: string }[] = [];
  DREAD_ANGLES.forEach((deg, si) => {
    const phi = (deg * Math.PI) / 180;
    for (let k = 0; k < 5; k++) {
      const r = 0.55 + k * 0.035;
      const y = 0.42 - k * 0.2 - Math.sin(phi) * 0.02 * k;
      beads.push({
        x: Math.sin(phi) * r,
        y,
        z: Math.cos(phi) * r * 0.92 - 0.02,
        s: 1 - k * 0.04,
        key: `d${si}-${k}`,
      });
    }
  });
  // forehead row
  [-30, 0, 30].forEach((deg, si) => {
    const phi = (deg * Math.PI) / 180;
    beads.push({ x: Math.sin(phi) * 0.5, y: 0.46, z: Math.cos(phi) * 0.55, s: 0.86, key: `f${si}` });
  });
  return (
    <>
      {beads.map((b) => (
        <mesh key={b.key} position={[b.x, b.y, b.z]} scale={[b.s, b.s * 0.86, b.s]} castShadow={shadow} receiveShadow>
          <sphereGeometry args={[0.118, 12, 9]} />
          <meshStandardMaterial color={color} roughness={0.48} metalness={0.04} />
        </mesh>
      ))}
    </>
  );
}

function Hair({ style, color, shadow }: { style: string; color: string; shadow: boolean }) {
  const capGeo = <sphereGeometry args={[0.648, 24, 14, 0, Math.PI * 2, 0, Math.PI * 0.46]} />;
  const cap = (
    <mesh position={[0, 0.05, -0.045]} rotation={[-0.3, 0, 0]} castShadow={shadow} receiveShadow>
      {capGeo}
      <meshStandardMaterial color={color} roughness={0.46} metalness={0.05} />
    </mesh>
  );
  const mat = <meshStandardMaterial color={color} roughness={0.46} metalness={0.05} />;
  switch (style) {
    case 'dreads':
      return (
        <>
          {cap}
          <Dreads color={color} shadow={shadow} />
        </>
      );
    case 'bun':
      return (
        <>
          {cap}
          <mesh position={[0, 0.68, -0.14]} castShadow={shadow}>
            <sphereGeometry args={[0.27, 18, 14]} />
            {mat}
          </mesh>
          <mesh position={[0, 0.52, -0.1]} rotation={[0.35, 0, 0]}>
            <torusGeometry args={[0.2, 0.05, 8, 18]} />
            <meshStandardMaterial color={shade(color, -0.25)} roughness={0.5} />
          </mesh>
        </>
      );
    case 'bob':
      return (
        <>
          {cap}
          {[-1, 1].map((s) => (
            <mesh key={s} position={[s * 0.47, -0.14, -0.02]} scale={[0.62, 1.28, 0.95]} castShadow={shadow}>
              <sphereGeometry args={[0.3, 16, 12]} />
              {mat}
            </mesh>
          ))}
          <mesh position={[0, -0.24, -0.36]} scale={[1.5, 1.05, 0.7]} castShadow={shadow}>
            <sphereGeometry args={[0.31, 16, 12]} />
            {mat}
          </mesh>
          <mesh position={[0.18, 0.36, 0.5]} rotation={[0.5, 0.2, 0.5]} scale={[1.1, 0.55, 0.5]}>
            <sphereGeometry args={[0.24, 14, 10]} />
            {mat}
          </mesh>
        </>
      );
    case 'spiky':
      return (
        <>
          {cap}
          {[
            [0, 0.66, 0.05, 0, 0],
            [0.3, 0.58, 0.12, 0, -0.55],
            [-0.3, 0.58, 0.12, 0, 0.55],
            [0.22, 0.55, -0.3, -0.5, -0.35],
            [-0.22, 0.55, -0.3, -0.5, 0.35],
            [0, 0.6, 0.36, 0.55, 0],
            [0.46, 0.35, 0.05, 0, -1.0],
            [-0.46, 0.35, 0.05, 0, 1.0],
          ].map(([x, y, z, rx, rz], i) => (
            <mesh key={i} position={[x, y, z]} rotation={[rx, 0, rz]} castShadow={shadow}>
              <coneGeometry args={[0.14, 0.38, 8]} />
              {mat}
            </mesh>
          ))}
        </>
      );
    case 'quiff':
      return (
        <>
          {cap}
          <mesh position={[0.03, 0.56, 0.24]} scale={[1.12, 0.86, 1.05]} castShadow={shadow}>
            <sphereGeometry args={[0.36, 18, 12]} />
            {mat}
          </mesh>
          <mesh position={[0.24, 0.44, 0.36]} scale={[0.9, 0.8, 0.8]} castShadow={shadow}>
            <sphereGeometry args={[0.24, 16, 10]} />
            {mat}
          </mesh>
        </>
      );
    case 'braids':
      return (
        <>
          {cap}
          {[-1, 1].map((s) =>
            [0, 1, 2, 3, 4].map((k) => (
              <mesh key={`${s}-${k}`} position={[s * (0.5 + k * 0.025), 0.14 - k * 0.2, 0.08 - k * 0.03]} scale={[0.9 - k * 0.04, 0.95, 0.9]} castShadow={shadow}>
                <sphereGeometry args={[0.12, 12, 9]} />
                {mat}
              </mesh>
            ))
          )}
        </>
      );
    case 'bald':
      return (
        <>
          <mesh position={[0, -0.1, -0.06]} rotation={[0.35, 0, 0]}>
            <torusGeometry args={[0.55, 0.085, 8, 22, Math.PI * 1.25]} />
            {mat}
          </mesh>
          <mesh position={[0.16, 0.5, 0.36]} rotation={[0.5, 0, -0.4]} scale={[0.5, 0.16, 0.35]}>
            <sphereGeometry args={[0.24, 14, 10]} />
            <meshStandardMaterial color="#FFFFFF" roughness={0.2} transparent opacity={0.32} />
          </mesh>
        </>
      );
    case 'crop':
    default:
      return (
        <>
          {cap}
          <mesh position={[0, 0.34, 0.44]} rotation={[0.72, 0, 0]} scale={[1.35, 0.5, 0.52]} castShadow={shadow}>
            <sphereGeometry args={[0.3, 16, 10]} />
            {mat}
          </mesh>
        </>
      );
  }
}

// --------------------------------------------------------------------------- outfits
function Outfit({ a, shadow }: { a: Appearance; shadow: boolean }) {
  const shirt = a.shirt;
  const accent = a.accent;
  const dark = shade(shirt, -0.3);
  const outfit = (a.outfit || 'hoodie').toLowerCase();
  return (
    <>
      {/* torso */}
      <mesh position={[0, 0.9, 0]} scale={[1, 1.03, 0.84]} castShadow={shadow} receiveShadow>
        <sphereGeometry args={[0.37, 22, 16]} />
        <meshStandardMaterial color={shirt} roughness={0.62} metalness={0.02} />
      </mesh>
      {outfit === 'hoodie' && (
        <>
          <mesh position={[0, 1.17, -0.2]} scale={[1.05, 0.5, 0.62]}>
            <sphereGeometry args={[0.3, 16, 10]} />
            <meshStandardMaterial color={dark} roughness={0.7} />
          </mesh>
          {[-1, 1].map((s) => (
            <mesh key={s} position={[s * 0.085, 0.96, 0.305]} rotation={[0.12, 0, s * 0.08]}>
              <cylinderGeometry args={[0.02, 0.022, 0.24, 8]} />
              <meshStandardMaterial color={accent} roughness={0.6} />
            </mesh>
          ))}
          <mesh position={[0, 0.74, 0.305]} scale={[1, 0.52, 0.18]}>
            <sphereGeometry args={[0.2, 14, 8]} />
            <meshStandardMaterial color={dark} roughness={0.72} />
          </mesh>
        </>
      )}
      {outfit === 'suit' && (
        <>
          <mesh position={[0, 1.02, 0.275]} scale={[0.62, 1.0, 0.3]}>
            <sphereGeometry args={[0.17, 14, 10]} />
            <meshStandardMaterial color="#F8F6F0" roughness={0.6} />
          </mesh>
          <mesh position={[0, 1.02, 0.325]} scale={[0.32, 0.5, 0.3]}>
            <sphereGeometry args={[0.11, 12, 8]} />
            <meshStandardMaterial color={accent} roughness={0.5} />
          </mesh>
          <mesh position={[0, 0.85, 0.335]} scale={[0.44, 1.25, 0.24]}>
            <sphereGeometry args={[0.085, 12, 8]} />
            <meshStandardMaterial color={accent} roughness={0.5} />
          </mesh>
          {[-1, 1].map((s) => (
            <mesh key={s} position={[s * 0.13, 1.0, 0.285]} rotation={[0, 0, s * -0.3]} scale={[0.3, 1.1, 0.16]}>
              <sphereGeometry args={[0.12, 10, 8]} />
              <meshStandardMaterial color={shade(shirt, -0.18)} roughness={0.6} />
            </mesh>
          ))}
        </>
      )}
      {outfit === 'cassock' && (
        <>
          <mesh position={[0, 0.52, 0]} castShadow={shadow}>
            <cylinderGeometry args={[0.31, 0.5, 0.9, 20, 1, false]} />
            <meshStandardMaterial color={shirt} roughness={0.7} />
          </mesh>
          <mesh position={[0, 1.22, 0.1]} rotation={[0.3, 0, 0]}>
            <torusGeometry args={[0.19, 0.045, 8, 18]} />
            <meshStandardMaterial color="#F8F6F0" roughness={0.5} />
          </mesh>
          <mesh position={[0, 0.82, 0.325]} scale={[0.35, 2.1, 0.22]}>
            <sphereGeometry args={[0.075, 10, 8]} />
            <meshStandardMaterial color={accent} roughness={0.35} metalness={0.6} />
          </mesh>
          <mesh position={[0, 1.0, 0.35]}>
            <boxGeometry args={[0.035, 0.16, 0.03]} />
            <meshStandardMaterial color={accent} roughness={0.35} metalness={0.6} />
          </mesh>
          <mesh position={[0, 1.03, 0.35]}>
            <boxGeometry args={[0.11, 0.035, 0.03]} />
            <meshStandardMaterial color={accent} roughness={0.35} metalness={0.6} />
          </mesh>
        </>
      )}
      {outfit === 'labcoat' && (
        <>
          <mesh position={[0, 0.62, 0]} castShadow={shadow}>
            <cylinderGeometry args={[0.34, 0.47, 0.62, 20]} />
            <meshStandardMaterial color={shirt} roughness={0.66} />
          </mesh>
          <mesh position={[0, 0.95, 0.31]} scale={[0.42, 1.6, 0.2]}>
            <sphereGeometry args={[0.09, 10, 8]} />
            <meshStandardMaterial color={accent} roughness={0.5} />
          </mesh>
          {[-1, 1].map((s) => (
            <mesh key={s} position={[s * 0.2, 0.72, 0.28]} rotation={[0.1, s * 0.3, 0]}>
              <boxGeometry args={[0.15, 0.11, 0.04]} />
              <meshStandardMaterial color={shade(shirt, -0.12)} roughness={0.6} />
            </mesh>
          ))}
          <mesh position={[0, 1.22, 0.08]} rotation={[0.35, 0, 0]}>
            <torusGeometry args={[0.19, 0.04, 8, 18]} />
            <meshStandardMaterial color={accent} roughness={0.5} />
          </mesh>
        </>
      )}
      {outfit === 'apron' && (
        <>
          <mesh position={[0, 0.82, 0.3]} scale={[1.1, 1.45, 0.22]}>
            <sphereGeometry args={[0.2, 14, 10]} />
            <meshStandardMaterial color={accent} roughness={0.7} />
          </mesh>
          {[-1, 1].map((s) => (
            <mesh key={s} position={[s * 0.12, 1.14, 0.2]} rotation={[0.1, 0, s * 0.35]}>
              <cylinderGeometry args={[0.022, 0.022, 0.34, 8]} />
              <meshStandardMaterial color={accent} roughness={0.7} />
            </mesh>
          ))}
        </>
      )}
      {outfit === 'dress' && (
        <>
          <mesh position={[0, 0.58, 0]} castShadow={shadow}>
            <cylinderGeometry args={[0.3, 0.54, 0.56, 22]} />
            <meshStandardMaterial color={shirt} roughness={0.66} />
          </mesh>
          <mesh position={[0, 0.855, 0]} rotation={[Math.PI / 2, 0, 0]}>
            <torusGeometry args={[0.3, 0.04, 8, 22]} />
            <meshStandardMaterial color={accent} roughness={0.5} />
          </mesh>
          {[-1, 1].map((s) => (
            <mesh key={s} position={[s * 0.14, 1.18, 0.24]} rotation={[0.5, 0, s * 0.5]} scale={[1, 0.55, 0.4]}>
              <sphereGeometry args={[0.12, 12, 8]} />
              <meshStandardMaterial color={accent} roughness={0.55} />
            </mesh>
          ))}
        </>
      )}
      {outfit === 'jumper' && (
        <>
          <mesh position={[0, 0.98, 0.3]} scale={[1.2, 0.9, 0.2]}>
            <sphereGeometry args={[0.16, 12, 8]} />
            <meshStandardMaterial color={accent} roughness={0.7} />
          </mesh>
          <mesh position={[0, 0.78, 0.31]} rotation={[0.1, 0, 0]}>
            <torusGeometry args={[0.25, 0.028, 8, 24, Math.PI * 0.7]} />
            <meshStandardMaterial color={shade(shirt, 0.35)} roughness={0.7} />
          </mesh>
        </>
      )}
      {outfit === 'jacket' && (
        <>
          <mesh position={[0, 0.95, 0.31]} scale={[0.28, 1.9, 0.22]}>
            <sphereGeometry args={[0.085, 10, 8]} />
            <meshStandardMaterial color={accent} roughness={0.5} />
          </mesh>
          {[-1, 1].map((s) => (
            <mesh key={s} position={[s * 0.15, 1.16, 0.26]} rotation={[0.35, 0, s * 0.6]} scale={[1.1, 0.5, 0.4]}>
              <sphereGeometry args={[0.14, 12, 8]} />
              <meshStandardMaterial color={shade(shirt, -0.25)} roughness={0.6} />
            </mesh>
          ))}
        </>
      )}
      {outfit === 'uniform' && (
        <>
          <mesh position={[0, 1.22, 0.08]} rotation={[0.35, 0, 0]}>
            <torusGeometry args={[0.19, 0.042, 8, 18]} />
            <meshStandardMaterial color="#F8F6F0" roughness={0.5} />
          </mesh>
          {[0, 1, 2].map((k) => (
            <mesh key={k} position={[0, 1.04 - k * 0.12, 0.33 - k * 0.012]}>
              <sphereGeometry args={[0.032, 8, 6]} />
              <meshStandardMaterial color={accent} roughness={0.3} metalness={0.6} />
            </mesh>
          ))}
        </>
      )}
    </>
  );
}

// --------------------------------------------------------------------------- main component
export const ChibiCharacter: React.FC<ChibiProps> = ({
  appearance: a,
  seed,
  emotion = 'neutral',
  action = 'idle',
  actionProgress = 0,
  talking = false,
  mouthOpen = 0,
  time,
  frame,
  position = [0, 0, 0],
  rotationY = 0,
  reaction = 0,
  castShadow = true,
}) => {
  const spec = emotionSpec(emotion);
  const act = (action || 'idle').toLowerCase();
  const p = clamp01(actionProgress);
  const t = time;

  // ---- blink + saccades
  const blinkPeriod = 2.6 + rand(seed + 3) * 1.9;
  const phase = ((t + rand(seed + 1) * 3) % blinkPeriod) / blinkPeriod;
  const blink = phase > 0.94 ? Math.max(0.08, 1 - Math.abs((phase - 0.97) / 0.03) * 0.92) : 1;
  const saccX = 0.03 * Math.sin(t * 1.3 + seed * 3.1) + 0.025 * (rand(Math.floor(t * 1.2 + seed) + 7) - 0.5) * 2;
  const saccY = 0.02 * Math.sin(t * 0.9 + seed * 1.7) + 0.02 * (rand(Math.floor(t * 0.9 + seed) + 31) - 0.5) * 2;

  // ---- lipsync: the mouth opening comes from the real narrator audio envelope (mouthOpen),
  // with no synthetic jitter or width wobble, so lips visibly follow the voice.
  const open = talking ? clamp01(mouthOpen) : 0;
  const mouthY = talking ? 0.2 + (0.14 + open * 0.92) * (0.85 + 0.2 * spec.mouthH) : spec.mouthH * 0.5 + 0.14;
  const mouthW = spec.mouthW * (talking ? 0.98 + 0.08 * open : 1.0);

  // ---- pose
  const arms = armPoses(act, p, t, seed, talking);
  const headAct = actionHeadPose(act, p, t, seed);
  const speed = act === 'race' ? 13 : act === 'creep' || act === 'tiptoe' ? 8.5 : act === 'bang' ? 9 : 2.4;
  const bobAmp = talking ? 0.022 : 0.014;
  const bob = bobAmp * Math.abs(Math.sin(t * (talking ? 6.2 : speed) + seed)) + 0.008 * Math.sin(t * 1.5 + seed * 2);
  const bodyYaw = 0.05 * Math.sin(t * 0.8 + seed * 2.3) + (act === 'race' ? 0.06 * Math.sin(t * 11 + seed) : 0);
  const popScale = 1 + 0.055 * clamp01(reaction);
  const headTilt = spec.tilt + 0.035 * Math.sin(t * 0.9 + seed);
  const nod = talking ? 0.045 * Math.sin(t * 5.6 + seed) : 0.02 * Math.sin(t * 1.4 + seed);
  const breath = 1 + 0.012 * Math.sin(t * 1.8 + seed);

  const skin = a.skin;
  const skinDark = shade(skin, -0.14);
  const hairDark = '#2A1D35';
  const browColor = a.hair.toUpperCase() === '#F2F2F5' || a.hair.toUpperCase() === '#ECECF2' || a.hair.toUpperCase() === '#E8E8EE' ? hairDark : shade(a.hair, -0.25);
  const shoeColor = '#2B2030';
  const sleeve = a.shirt;
  const browY = spec.browY + (emotion === 'confused' ? 0 : 0);
  const eyeOpenY = Math.max(0.06, blink * spec.eyeOpen * lerp(1, 0.92, clamp01(open * 0.5)));
  const eyeX = spec.eyeOpen > 1.05 ? 1 + (spec.eyeOpen - 1) * 0.35 : 1.0;

  return (
    <group position={position} rotation={[0, rotationY, 0]} scale={[a.scale * popScale, a.scale * popScale, a.scale * popScale]}>
      {/* legs + shoes */}
      {[-1, 1].map((s) => (
        <group key={s}>
          <mesh position={[s * 0.16, 0.4, 0]}>
            <cylinderGeometry args={[0.125, 0.135, 0.42, 12]} />
            <meshStandardMaterial color={a.pants} roughness={0.68} />
          </mesh>
          <mesh position={[s * 0.17, 0.1, 0.07]} scale={[1, 0.62, 1.35]} castShadow={castShadow}>
            <sphereGeometry args={[0.155, 14, 10]} />
            <meshStandardMaterial color={shoeColor} roughness={0.45} />
          </mesh>
        </group>
      ))}

      {/* upper body (bobs + breathes) */}
      <group position={[0, bob, 0]} rotation={[0, bodyYaw, 0]} scale={[breath, 1, breath]}>
        <Outfit a={a} shadow={castShadow} />

        {/* arms */}
        <group position={[-0.4, 1.1, 0]} rotation={[arms.L.rx, 0, -arms.L.rz]}>
          <mesh position={[0, -0.22, 0]} castShadow={castShadow}>
            <capsuleGeometry args={[0.115, 0.3, 6, 12]} />
            <meshStandardMaterial color={sleeve} roughness={0.62} />
          </mesh>
          <mesh position={[0, -0.52, 0]} castShadow={castShadow}>
            <sphereGeometry args={[0.135, 14, 10]} />
            <meshStandardMaterial color={skin} roughness={0.55} />
          </mesh>
        </group>
        <group position={[0.4, 1.1, 0]} rotation={[arms.R.rx, 0, arms.R.rz]}>
          <mesh position={[0, -0.22, 0]} castShadow={castShadow}>
            <capsuleGeometry args={[0.115, 0.3, 6, 12]} />
            <meshStandardMaterial color={sleeve} roughness={0.62} />
          </mesh>
          <mesh position={[0, -0.52, 0]} castShadow={castShadow}>
            <sphereGeometry args={[0.135, 14, 10]} />
            <meshStandardMaterial color={skin} roughness={0.55} />
          </mesh>
        </group>

        {/* neck */}
        <mesh position={[0, 1.2, 0]}>
          <cylinderGeometry args={[0.16, 0.18, 0.18, 12]} />
          <meshStandardMaterial color={shade(skin, -0.1)} roughness={0.6} />
        </mesh>

        {/* head */}
        <group
          position={[0, 1.7, 0.02]}
          rotation={[headAct.pitch * 0.55 + nod + spec.tilt * 0.2, headAct.yaw + 0.04 * Math.sin(t * 0.7 + seed * 1.9), headTilt * 0.9]}
        >
          <mesh scale={[1, 0.95, 0.97]} castShadow={castShadow} receiveShadow>
            <sphereGeometry args={[0.62, 28, 20]} />
            <meshStandardMaterial color={skin} roughness={0.52} metalness={0.02} />
          </mesh>
          {/* ears */}
          {[-1, 1].map((s) => (
            <mesh key={s} position={[s * 0.6, -0.03, -0.02]} scale={[0.55, 0.9, 0.75]}>
              <sphereGeometry args={[0.13, 12, 8]} />
              <meshStandardMaterial color={skinDark} roughness={0.6} />
            </mesh>
          ))}

          {/* eyes */}
          {[-1, 1].map((s) => (
            <group key={s} position={[s * 0.25, 0.03, 0.5]}>
              {/* eyeshadow */}
              <mesh position={[s * 0.006, 0.108, 0.03]} scale={[1.06 * eyeX, 0.36, 0.32]} rotation={[0, 0, s * -0.12]}>
                <sphereGeometry args={[0.19, 14, 8]} />
                <meshStandardMaterial color={a.eyeShadow} roughness={0.6} transparent opacity={0.55} />
              </mesh>
              {/* white */}
              <mesh scale={[eyeX, eyeOpenY, 0.62]} castShadow={false}>
                <sphereGeometry args={[0.175, 18, 14]} />
                <meshStandardMaterial color="#FFFDF8" roughness={0.25} />
              </mesh>
              {/* iris + pupil + catchlights (shift for saccades, squashed on blink) */}
              <group position={[saccX, saccY * 0.8, 0]} scale={[1, Math.max(0.1, eyeOpenY), 1]}>
                <mesh position={[0, 0, 0.082]} scale={[1, 1, 0.34]}>
                  <sphereGeometry args={[0.108, 18, 12]} />
                  <meshStandardMaterial color="#3A1B5E" roughness={0.18} metalness={0.25} emissive="#22103A" emissiveIntensity={0.4} />
                </mesh>
                <mesh position={[0, 0, 0.108]} scale={[1, 1, 0.3]}>
                  <sphereGeometry args={[0.062, 14, 10]} />
                  <meshStandardMaterial color="#0B0614" roughness={0.15} />
                </mesh>
                <mesh position={[0.048, 0.055, 0.12]}>
                  <sphereGeometry args={[0.04, 10, 8]} />
                  <meshStandardMaterial color="#FFFFFF" emissive="#FFFFFF" emissiveIntensity={0.85} roughness={0.1} />
                </mesh>
                <mesh position={[-0.045, -0.045, 0.12]}>
                  <sphereGeometry args={[0.021, 8, 6]} />
                  <meshStandardMaterial color="#FFE3F2" emissive="#FFD1EA" emissiveIntensity={0.6} roughness={0.1} />
                </mesh>
                <mesh position={[0.01, -0.06, 0.112]} scale={[1, 0.7, 0.3]}>
                  <sphereGeometry args={[0.03, 8, 6]} />
                  <meshStandardMaterial color="#FF7FB4" emissive="#FF5AA3" emissiveIntensity={0.35} roughness={0.2} />
                </mesh>
              </group>
            </group>
          ))}

          {/* eyebrows */}
          <group position={[-0.255, 0.258 + browY + (emotion === 'confused' ? 0.05 : 0), 0.56]} rotation={[-0.14, 0.2, -(spec.browTilt + (emotion === 'confused' ? 0.24 : 0))]}>
            <mesh rotation={[0, 0, Math.PI / 2]} scale={[1, 1, 1.2]}>
              <capsuleGeometry args={[0.04, 0.14, 6, 10]} />
              <meshStandardMaterial color={browColor} roughness={0.55} />
            </mesh>
          </group>
          <group position={[0.255, 0.258 + browY - (emotion === 'confused' ? 0.025 : 0), 0.56]} rotation={[-0.14, -0.2, spec.browTilt + spec.browAsym]}>
            <mesh rotation={[0, 0, Math.PI / 2]} scale={[1, 1, 1.2]}>
              <capsuleGeometry args={[0.04, 0.14, 6, 10]} />
              <meshStandardMaterial color={browColor} roughness={0.55} />
            </mesh>
          </group>

          {/* nose */}
          <mesh position={[0, -0.095, 0.61]} scale={[1, 0.88, 0.8]}>
            <sphereGeometry args={[0.068, 12, 10]} />
            <meshStandardMaterial color={skinDark} roughness={0.5} />
          </mesh>

          {/* cheeks */}
          <mesh position={[-0.39, -0.13, 0.44]} scale={[0.7, 0.5, 0.25]} rotation={[0, -0.5, 0]}>
            <sphereGeometry args={[0.13, 12, 8]} />
            <meshStandardMaterial color="#FF7C9C" roughness={0.6} transparent opacity={0.1 + 0.45 * spec.blush} />
          </mesh>
          <mesh position={[0.39, -0.13, 0.44]} scale={[0.7, 0.5, 0.25]} rotation={[0, 0.5, 0]}>
            <sphereGeometry args={[0.13, 12, 8]} />
            <meshStandardMaterial color="#FF7C9C" roughness={0.6} transparent opacity={0.1 + 0.45 * spec.blush} />
          </mesh>

          {/* mouth */}
          <group position={[0, -0.235, 0.568]}>
            <group scale={[mouthW, mouthY, 0.44]}>
              <mesh>
                <sphereGeometry args={[0.115, 18, 12]} />
                <meshStandardMaterial color="#3B1228" roughness={0.45} />
              </mesh>
              <mesh position={[0, -0.06, 0.115]} scale={[0.85, 0.55, 0.45]}>
                <sphereGeometry args={[0.07, 12, 8]} />
                <meshStandardMaterial color="#F0709A" roughness={0.5} />
              </mesh>
            </group>
            {/* smile corners */}
            {[-1, 1].map((s) => (
              <mesh key={s} position={[s * (0.1 * mouthW), (0.015 + 0.075 * spec.smile) * Math.max(0.8, mouthY * 0.5), 0.005]} scale={[1, 0.62, 0.6]}>
                <sphereGeometry args={[0.042, 10, 8]} />
                <meshStandardMaterial color="#3B1228" roughness={0.45} />
              </mesh>
            ))}
            {/* teeth */}
            {(spec.smile > 0.35 || spec.mouthH > 0.7 || (talking && open > 0.25)) && (
              <mesh position={[0, 0.068, 0.1]} scale={[0.92 * mouthW, 1, 0.6]}>
                <boxGeometry args={[0.15, 0.042, 0.03]} />
                <meshStandardMaterial color="#FFFDF6" roughness={0.35} />
              </mesh>
            )}
          </group>

          {/* glasses */}
          {a.glasses && (
            <group>
              {[-1, 1].map((s) => (
                <mesh key={s} position={[s * 0.25, 0.03, 0.615]}>
                  <torusGeometry args={[0.188, 0.022, 8, 26]} />
                  <meshStandardMaterial color="#1E1726" roughness={0.3} metalness={0.35} />
                </mesh>
              ))}
              <mesh position={[0, 0.055, 0.62]} rotation={[0, 0, Math.PI / 2]}>
                <cylinderGeometry args={[0.02, 0.02, 0.13, 8]} />
                <meshStandardMaterial color="#1E1726" roughness={0.3} metalness={0.35} />
              </mesh>
              {[-1, 1].map((s) => (
                <mesh key={s} position={[s * 0.5, 0.045, 0.42]} rotation={[0, s * -1.15, 0]}>
                  <cylinderGeometry args={[0.018, 0.018, 0.38, 8]} />
                  <meshStandardMaterial color="#1E1726" roughness={0.3} metalness={0.35} />
                </mesh>
              ))}
            </group>
          )}

          <Hair style={a.hairStyle} color={a.hair} shadow={castShadow} />
        </group>
      </group>
    </group>
  );
};
