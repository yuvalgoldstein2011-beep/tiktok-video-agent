import React from 'react';
import * as THREE from 'three';
import { PALETTE, rand } from '../theme';
import { B, Co, Cy, Glow, KeyLight, Mat, Plane, RimLight, Sp, To, type Vec3 } from './kit';

export type Slot = { x: number; z: number; rotY: number };

const SLOTS: Slot[] = [
  { x: 0, z: 0.25, rotY: 0 },
  { x: -1.08, z: -0.35, rotY: 0.28 },
  { x: 1.08, z: -0.35, rotY: -0.28 },
  { x: 0, z: -1.45, rotY: 0 },
];

export type EnvSpec = { slots: Slot[]; bg: string; fog: [string, number, number]; accent: string };

export const ENV_SPECS: Record<string, EnvSpec> = {
  office: { slots: SLOTS, bg: '#BFE4F4', fog: ['#CDE9F6', 10, 30], accent: '#3D6B8C' },
  church: { slots: SLOTS, bg: '#2C1C42', fog: ['#32204C', 9, 26], accent: '#FFC83D' },
  cafe: { slots: SLOTS, bg: '#FFE0BE', fog: ['#FFD5AE', 10, 28], accent: '#FF6B1A' },
  laboratory: { slots: SLOTS, bg: '#0F1E38', fog: ['#12233F', 9, 26], accent: '#3CF0B0' },
  supermarket: { slots: SLOTS, bg: '#EAF6FF', fog: ['#EAF6FF', 11, 32], accent: '#FF5C7A' },
  gym: { slots: SLOTS, bg: '#FFE6C4', fog: ['#FFE6C4', 11, 32], accent: '#2B6FD6' },
  street: { slots: SLOTS, bg: '#7CC8FF', fog: ['#93D6FF', 13, 36], accent: '#FF5C7A' },
  harbour: { slots: SLOTS, bg: '#5FC5FF', fog: ['#84D3FF', 13, 38], accent: '#1E88E5' },
  kitchen: { slots: SLOTS, bg: '#FFEBCF', fog: ['#FFE4C2', 10, 28], accent: '#C96B4B' },
  theatre: { slots: SLOTS, bg: '#1B0E33', fog: ['#241243', 10, 30], accent: '#FFC83D' },
};

export function envSpec(name: string): EnvSpec {
  return ENV_SPECS[name] ?? ENV_SPECS.office;
}

function Screen({ p, w, h, c = '#7FD6FF', k = 1, rot }: { p: Vec3; w: number; h: number; c?: string; k?: number; rot?: Vec3 }) {
  return (
    <group position={p} rotation={rot ?? [0, 0, 0]}>
      <B p={[0, 0, 0]} s={[w + 0.12, h + 0.12, 0.08]} c="#1D2233" r={0.35} />
      <B p={[0, 0, 0.045]} s={[w, h, 0.02]} c={c} r={0.3} e={c} ei={k} />
    </group>
  );
}

function Cloud({ p, s = 1 }: { p: Vec3; s?: number }) {
  return (
    <group position={p} scale={[s, s, s]}>
      <Sp p={[-0.55, 0, 0]} rad={0.42} c="#FFFFFF" s={[1.5, 0.8, 0.7]} r={0.9} seg={14} />
      <Sp p={[0, 0.12, 0]} rad={0.5} c="#FFFFFF" s={[1.35, 0.9, 0.75]} r={0.9} seg={14} />
      <Sp p={[0.6, 0, 0]} rad={0.4} c="#FFFFFF" s={[1.4, 0.76, 0.68]} r={0.9} seg={14} />
    </group>
  );
}

function Bunting({ x0, x1, y, z, t, n = 9 }: { x0: number; x1: number; y: number; z: number; t: number; n?: number }) {
  const cols = ['#FF5C7A', '#FFD23F', '#3CE0A0', '#54B8FF', '#FF8FCB', '#FF6B1A'];
  return (
    <group>
      {Array.from({ length: n }).map((_, i) => {
        const u = (i + 0.5) / n;
        const x = x0 + (x1 - x0) * u;
        const sag = 0.28 * Math.sin(u * Math.PI);
        const yy = y - sag;
        return (
          <mesh key={i} position={[x, yy - 0.16, z]} rotation={[0.1 * Math.sin(t * 2.2 + i), 0, 0.16 * Math.sin(t * 1.8 + i * 1.3)]}>
            <coneGeometry args={[0.13, 0.3, 4]} />
            <Mat c={cols[i % cols.length]} rough={0.6} side={THREE.DoubleSide} />
          </mesh>
        );
      })}
      <Cy p={[(x0 + x1) / 2, y - 0.08, z]} rt={0.015} rb={0.015} h={x1 - x0} c="#F4EAD2" rot={[0, 0, Math.PI / 2]} />
    </group>
  );
}

// ============================================================================ OFFICE
function Office({ t }: { t: number }) {
  const walls = '#F3E5CE';
  return (
    <>
      <color attach="background" args={['#BFE4F4']} />
      <fog attach="fog" args={['#CDE9F6', 11, 30]} />
      <hemisphereLight args={['#FFF6E6', '#5C6A8A', 0.95]} />
      <KeyLight pos={[3.2, 6.6, 5.6]} intensity={2.4} />
      <RimLight color="#8FC2FF" intensity={1.3} pos={[-4.5, 3.2, 1.5]} />
      <ambientLight intensity={0.18} />

      <Plane p={[0, 0, 2]} w={26} d={24} c="#C69C72" r={0.72} />
      <Plane p={[0, 0.012, 0.1]} w={3.5} d={3.2} c="#3D6B8C" r={0.85} />
      <Plane p={[0, 0.02, 0.1]} w={2.9} d={2.6} c="#4C82A8" r={0.85} />
      {/* back wall */}
      <B p={[0, 2.8, -3.4]} s={[16, 5.6, 0.3]} c={walls} />
      <B p={[0, 0.62, -3.2]} s={[16, 1.24, 0.12]} c="#3D6B8C" />
      <B p={[0, 1.3, -3.2]} s={[16, 0.09, 0.14]} c="#F2C14E" />
      {/* windows */}
      {[-3.5, 0, 3.5].map((x, i) => (
        <group key={i} position={[x, 2.75, -3.22]}>
          <B p={[0, 0, 0]} s={[2.05, 2.75, 0.1]} c="#FFFFFF" r={0.4} />
          <B p={[0, 0, 0.06]} s={[1.75, 2.45, 0.03]} c="#84D2FF" e="#6FC8FF" ei={0.85} r={0.2} />
          <B p={[0, 0, 0.09]} s={[0.08, 2.45, 0.03]} c="#FFFFFF" />
          <B p={[0, 0.25, 0.09]} s={[1.75, 0.08, 0.03]} c="#FFFFFF" />
          <Cloud p={[-0.35 + 0.25 * Math.sin(t * 0.25 + i), 0.55, 0.12]} s={0.34} />
        </group>
      ))}
      {/* wall clock with fast-spinning hands */}
      <group position={[2.75, 3.55, -3.2]}>
        <Cy p={[0, 0, 0]} rt={0.42} rb={0.42} h={0.08} c="#23304D" rot={[Math.PI / 2, 0, 0]} />
        <Cy p={[0, 0, 0.03]} rt={0.36} rb={0.36} h={0.06} c="#FFF8E8" rot={[Math.PI / 2, 0, 0]} />
        {Array.from({ length: 12 }).map((_, i) => {
          const a = (i / 12) * Math.PI * 2;
          return <B key={i} p={[Math.sin(a) * 0.29, Math.cos(a) * 0.29, 0.07]} s={[0.035, 0.075, 0.02]} c="#23304D" rot={[0, 0, -a]} />;
        })}
        <group position={[0, 0, 0.08]} rotation={[0, 0, -t * 1.1]}>
          <B p={[0, 0.13, 0]} s={[0.045, 0.28, 0.025]} c="#D7263D" />
        </group>
        <group position={[0, 0, 0.095]} rotation={[0, 0, -t * 0.22 + 1.2]}>
          <B p={[0, 0.09, 0]} s={[0.06, 0.2, 0.025]} c="#23304D" />
        </group>
        <Sp p={[0, 0, 0.11]} rad={0.04} c="#F2C14E" />
      </group>
      {/* sticky notes */}
      {Array.from({ length: 7 }).map((_, i) => (
        <B key={i} p={[-1.75 + (i % 4) * 0.24, 2.1 + Math.floor(i / 4) * 0.24, -3.2]} s={[0.2, 0.2, 0.02]} c={['#FFE066', '#FF8FCB', '#7CF2D4', '#FFB37A'][i % 4]} rot={[0, 0, (rand(i) - 0.5) * 0.2]} />
      ))}
      {/* pendant lamps */}
      {[-2.2, 0.2, 2.6].map((x, i) => (
        <group key={i} position={[x, 0, -0.9]}>
          <Cy p={[0, 4.35, 0]} rt={0.015} rb={0.015} h={1.3} c="#30364A" />
          <Co p={[0, 3.6, 0]} rad={0.34} h={0.34} c={['#FF8A5B', '#5BC0EB', '#FFD166'][i]} open />
          <Sp p={[0, 3.52, 0]} rad={0.13} c="#FFE9A8" e="#FFD97A" ei={1.1} r={0.3} />
        </group>
      ))}
      {/* desks */}
      {[
        { x: -2.9, z: -1.7, rot: 0.18 },
        { x: 2.9, z: -1.75, rot: -0.2 },
      ].map((d, i) => (
        <group key={i} position={[d.x, 0, d.z]} rotation={[0, d.rot, 0]}>
          <B p={[0, 0.92, 0]} s={[1.9, 0.1, 0.95]} c="#C98B4F" r={0.55} cast recv />
          <B p={[0, 0.86, 0.02]} s={[1.8, 0.06, 0.86]} c="#A96F38" />
          {[
            [-0.82, -0.36],
            [0.82, -0.36],
            [-0.82, 0.36],
            [0.82, 0.36],
          ].map(([lx, lz], k) => (
            <B key={k} p={[lx, 0.44, lz]} s={[0.1, 0.88, 0.1]} c="#6E4A2A" />
          ))}
          {/* monitor */}
          <group position={[i === 0 ? 0.28 : -0.25, 0, -0.18]} rotation={[0, i === 0 ? -0.25 : 0.25, 0]}>
            <B p={[0, 1.0, 0]} s={[0.34, 0.05, 0.24]} c="#30364A" />
            <Cy p={[0, 1.15, 0]} rt={0.04} rb={0.05} h={0.28} c="#30364A" />
            <Screen p={[0, 1.52, 0.02]} w={0.98} h={0.6} c={i === 0 ? '#7FD6FF' : '#9CF0D8'} k={0.9} />
          </group>
          {/* keyboard + mug */}
          <B p={[0.1, 0.985, 0.24]} s={[0.5, 0.035, 0.18]} c="#F4F1EA" />
          <Cy p={[-0.55, 1.05, 0.12]} rt={0.075} rb={0.065} h={0.16} c={i === 0 ? '#FF5C7A' : '#FFD23F'} />
          {i === 1 && (
            <group position={[0.52, 0.97, 0.05]}>
              <Cy p={[0, 0.2, 0]} rt={0.24} rb={0.24} h={0.42} c="#D7263D" r={0.35} m={0.3} cast />
              <Cy p={[0, 0.44, 0]} rt={0.26} rb={0.26} h={0.08} c="#F4C542" r={0.3} m={0.45} />
            </group>
          )}
        </group>
      ))}
      {/* office chair */}
      <group position={[-1.55, 0, -0.35]} rotation={[0, 0.7, 0]}>
        <Cy p={[0, 0.48, 0]} rt={0.42} rb={0.4} h={0.12} c="#2B3A67" r={0.8} />
        <B p={[0, 0.92, -0.4]} s={[0.72, 0.8, 0.12]} c="#2B3A67" r={0.8} rot={[-0.12, 0, 0]} />
        <Cy p={[0, 0.25, 0]} rt={0.05} rb={0.05} h={0.46} c="#20263A" />
        {[0, 1, 2, 3, 4].map((k) => (
          <B key={k} p={[Math.cos(k * 1.257) * 0.3, 0.06, Math.sin(k * 1.257) * 0.3]} s={[0.34, 0.05, 0.07]} c="#20263A" rot={[0, -k * 1.257, 0]} />
        ))}
      </group>
      {/* plants */}
      {[
        [-4.2, -2.1, 1],
        [4.25, -2.2, 0.9],
      ].map(([x, z, s], i) => (
        <group key={i} position={[x, 0, z]} scale={[s, s, s]}>
          <Cy p={[0, 0.35, 0]} rt={0.36} rb={0.28} h={0.7} c="#E9D8C0" />
          <Cy p={[0, 0.72, 0]} rt={0.4} rb={0.4} h={0.08} c="#D4BE9F" />
          <Cy p={[0, 1.2, 0]} rt={0.045} rb={0.06} h={0.95} c="#4A7A3A" />
          {[0, 1, 2, 3, 4, 5].map((k) => {
            const a = k * 1.05 + i;
            return <Sp key={k} p={[Math.cos(a) * 0.36, 1.25 + (k % 3) * 0.24, Math.sin(a) * 0.36]} rad={0.3} c={k % 2 ? '#3FA65B' : '#56C271'} s={[1, 0.38, 0.62]} rot={[0, -a, 0.5]} seg={12} />;
          })}
        </group>
      ))}
      {/* filing cabinet */}
      <B p={[4.3, 0.85, -2.6]} s={[1.0, 1.7, 0.7]} c="#7C8FA8" cast />
      {[0.45, 0.85, 1.25].map((y, i) => (
        <B key={i} p={[4.3, y, -2.24]} s={[0.82, 0.3, 0.04]} c="#9FB2C9" />
      ))}
      <Cy p={[4.2, 2.0, -2.8]} rt={0.18} rb={0.18} h={0.5} c="#2BA5A5" />
    </>
  );
}

// ============================================================================ CHURCH
function Church({ t }: { t: number }) {
  const glassCols = ['#2B47D6', '#FF5C7A', '#FFC83D', '#12B5A5', '#7A4DFF', '#FF8A3D'];
  return (
    <>
      <color attach="background" args={['#2C1C42']} />
      <fog attach="fog" args={['#32204C', 10, 28]} />
      <hemisphereLight args={['#FFD9A8', '#2A1A3E', 0.7]} />
      <KeyLight pos={[2.8, 6.5, 5.2]} intensity={2.1} color="#FFE6C2" />
      <RimLight color="#FF9C5A" intensity={1.4} pos={[-3.5, 4.0, -2.0]} />
      <pointLight position={[0, 3.2, -1.8]} intensity={10} distance={9} color="#FFB86B" />

      <Plane p={[0, 0, 2]} w={26} d={24} c="#8A6A52" r={0.68} />
      {/* tile strips */}
      {Array.from({ length: 6 }).map((_, i) => (
        <B key={i} p={[0, 0.012, -2.2 + i * 0.9]} s={[6.5, 0.012, 0.04]} c="#6E5442" />
      ))}
      <Plane p={[0, 0.02, -0.2]} w={2.3} d={7.5} c="#B0122F" r={0.85} />
      <Plane p={[0, 0.03, -0.2]} w={0.16} d={7.5} c="#FFC83D" r={0.6} />

      {/* back wall */}
      <B p={[0, 3.4, -3.5]} s={[16, 6.8, 0.4]} c="#5B4678" />
      <B p={[0, 0.5, -3.28]} s={[16, 1.0, 0.1]} c="#463461" />
      <B p={[0, 5.4, -3.28]} s={[16, 0.22, 0.12]} c="#FFC83D" r={0.35} m={0.5} />

      {/* stained glass windows */}
      {[
        { x: -3.25, cols: [0, 2, 1, 4] },
        { x: 0, cols: [2, 1, 0, 3] },
        { x: 3.25, cols: [1, 4, 2, 0] },
      ].map((w, wi) => (
        <group key={wi} position={[w.x, 3.05, -3.26]}>
          <B p={[0, 0, 0]} s={[1.75, 3.6, 0.12]} c="#3A2A55" r={0.5} />
          <Cy p={[0, 1.8, 0]} rt={0.875} rb={0.875} h={0.12} c="#3A2A55" rot={[Math.PI / 2, 0, 0]} seg={22} />
          {Array.from({ length: 15 }).map((_, k) => {
            const row = Math.floor(k / 3);
            const col = k % 3;
            const c = glassCols[(w.cols[(row + col) % 4] + row + col) % glassCols.length];
            return <B key={k} p={[(col - 1) * 0.5, -1.25 + row * 0.52, 0.07]} s={[0.42, 0.44, 0.04]} c={c} r={0.2} e={c} ei={0.95} />;
          })}
          {/* gold circle + cross */}
          <To p={[0, 0.45, 0.11]} R={0.38} T={0.055} c="#FFD24A" r={0.25} m={0.55} e="#FFB020" ei={0.55} />
          <B p={[0, 0.45, 0.12]} s={[0.08, 0.5, 0.04]} c="#FFE07A" r={0.25} m={0.5} e="#FFB020" ei={0.7} />
          <B p={[0, 0.52, 0.12]} s={[0.3, 0.08, 0.04]} c="#FFE07A" r={0.25} m={0.5} e="#FFB020" ei={0.7} />
          {/* arch panes */}
          {[-0.42, 0, 0.42].map((dx, k) => (
            <B key={k} p={[dx, 1.55 + (k === 1 ? 0.14 : 0), 0.08]} s={[0.36, k === 1 ? 0.6 : 0.4, 0.04]} c={glassCols[(wi + k + 2) % glassCols.length]} r={0.2} e={glassCols[(wi + k + 2) % glassCols.length]} ei={0.95} />
          ))}
          <pointLight position={[0, 0.2, 1.0]} intensity={9} distance={6.5} color={['#FFB86B', '#FF8FCB', '#8FB8FF'][wi]} />
        </group>
      ))}

      {/* pillars */}
      {[-2.35, 2.35].map((x, i) => (
        <group key={i} position={[x, 0, -2.72]}>
          <Cy p={[0, 2.5, 0]} rt={0.3} rb={0.34} h={5.0} c="#7E6A9C" seg={14} />
          <B p={[0, 5.05, 0]} s={[0.86, 0.22, 0.86]} c="#9A86B8" />
          <B p={[0, 0.16, 0]} s={[0.9, 0.32, 0.9]} c="#6A5788" />
        </group>
      ))}

      {/* pews left & right */}
      {[-1.75, -0.55, 0.65].map((z, r) =>
        [-3.25, 3.25].map((x, si) => (
          <group key={`${r}-${si}`} position={[x, 0, z]}>
            <B p={[0, 0.52, 0]} s={[2.4, 0.12, 0.55]} c="#7A4423" r={0.55} cast recv />
            <B p={[0, 0.92, -0.24]} s={[2.4, 0.68, 0.1]} c="#8C522C" r={0.55} />
            <B p={[0, 1.28, -0.24]} s={[2.46, 0.1, 0.16]} c="#A2653A" r={0.5} />
            {[-1.1, 1.1].map((ex, k) => (
              <B key={k} p={[ex, 0.27, -0.02]} s={[0.1, 0.54, 0.52]} c="#5E3218" />
            ))}
          </group>
        ))
      )}

      {/* candles on stands */}
      {[-1.5, -0.75, 0.75, 1.5].map((x, i) => {
        const fl = 1 + 0.22 * Math.sin(t * 9 + i * 1.7);
        return (
          <group key={i} position={[x, 0, -2.45 + (i % 2) * 0.25]}>
            <Cy p={[0, 0.5, 0]} rt={0.03} rb={0.14} h={1.0} c="#C9A24A" r={0.35} m={0.65} />
            <Cy p={[0, 1.05, 0]} rt={0.2} rb={0.15} h={0.06} c="#C9A24A" r={0.35} m={0.65} />
            <Cy p={[0, 1.25, 0]} rt={0.055} rb={0.06} h={0.34} c="#FFF4DC" r={0.5} />
            <Sp p={[0, 1.48, 0]} rad={0.06} c="#FFD24A" s={[1, 1.5 * fl, 1]} e="#FFB020" ei={1.6} seg={8} />
          </group>
        );
      })}

      {/* pulpit */}
      <group position={[0, 0, -2.5]}>
        <Cy p={[0, 0.55, 0]} rt={0.5} rb={0.56} h={1.1} c="#5E3218" cast />
        <Cy p={[0, 1.12, 0]} rt={0.58} rb={0.58} h={0.08} c="#FFC83D" r={0.35} m={0.5} />
        <B p={[0, 1.32, 0.25]} s={[0.86, 0.08, 0.42]} c="#7A4423" rot={[-0.55, 0, 0]} />
        <B p={[0, 0.62, 0.52]} s={[0.5, 0.5, 0.05]} c="#FFC83D" r={0.35} m={0.45} />
        <B p={[0, 0.72, 0.56]} s={[0.06, 0.32, 0.03]} c="#7A1230" />
        <B p={[0, 0.76, 0.56]} s={[0.18, 0.06, 0.03]} c="#7A1230" />
      </group>
      {/* hanging chandelier */}
      <group position={[0, 4.55, 0.9]}>
        <Cy p={[0, 0.8, 0]} rt={0.02} rb={0.02} h={1.6} c="#3A2A55" />
        <To p={[0, 0, 0]} R={0.62} T={0.06} c="#FFC83D" r={0.3} m={0.65} e="#FFB020" ei={0.3} rot={[Math.PI / 2, 0, 0]} />
        {Array.from({ length: 8 }).map((_, i) => {
          const a = (i / 8) * Math.PI * 2;
          return <Sp key={i} p={[Math.cos(a) * 0.62, 0.1, Math.sin(a) * 0.62]} rad={0.07} c="#FFE9A8" e="#FFC83D" ei={1.4} seg={8} />;
        })}
      </group>
      <pointLight position={[0, 4.5, 0.9]} intensity={14} distance={9} color="#FFD9A0" />
    </>
  );
}

// ============================================================================ CAFE
function Cafe({ t }: { t: number }) {
  return (
    <>
      <color attach="background" args={['#FFE0BE']} />
      <fog attach="fog" args={['#FFD5AE', 10, 28]} />
      <hemisphereLight args={['#FFF2DC', '#8A5A4A', 0.95]} />
      <KeyLight pos={[3.0, 6.2, 5.6]} intensity={2.3} color="#FFE8C8" />
      <RimLight color="#FFB27A" intensity={1.3} pos={[-4.4, 3.2, 1.2]} />
      <ambientLight intensity={0.16} />

      <Plane p={[0, 0, 2]} w={26} d={24} c="#B5652A" r={0.6} />
      {Array.from({ length: 8 }).map((_, i) => (
        <B key={i} p={[-4.2 + i * 1.2, 0.012, 1.0]} s={[0.04, 0.012, 9]} c="#9C521E" />
      ))}
      <Plane p={[0, 0.02, 0.15]} w={3.4} d={3.0} c="#7A3B2A" r={0.9} />
      <Plane p={[0, 0.03, 0.15]} w={2.9} d={2.5} c="#A6512F" r={0.9} />

      {/* back wall */}
      <B p={[0, 2.8, -3.4]} s={[16, 5.6, 0.3]} c="#F6C99B" />
      <B p={[0, 0.55, -3.2]} s={[16, 1.1, 0.1]} c="#8C4A2F" />
      <B p={[0, 1.14, -3.2]} s={[16, 0.08, 0.14]} c="#FFE3B8" />

      {/* window left back */}
      <group position={[-3.3, 2.75, -3.22]}>
        <B p={[0, 0, 0]} s={[2.5, 2.5, 0.1]} c="#FFF6E8" r={0.45} />
        <B p={[0, 0, 0.06]} s={[2.2, 2.2, 0.03]} c="#8FD3FF" e="#6FC4FF" ei={0.8} r={0.2} />
        <B p={[0, 0, 0.09]} s={[0.08, 2.2, 0.03]} c="#FFF6E8" />
        <B p={[0, 0.1, 0.09]} s={[2.2, 0.08, 0.03]} c="#FFF6E8" />
        <B p={[-1.38, 0.1, 0.1]} s={[0.32, 2.4, 0.08]} c="#FF5C7A" />
        <B p={[1.38, 0.1, 0.1]} s={[0.32, 2.4, 0.08]} c="#FF5C7A" />
        <Cloud p={[0.2 + 0.2 * Math.sin(t * 0.3), 0.4, 0.13]} s={0.36} />
      </group>

      {/* counter with espresso machine */}
      <group position={[1.9, 0, -2.3]}>
        <B p={[0, 0.55, 0]} s={[4.4, 1.1, 1.0]} c="#7A4423" cast recv />
        <B p={[0, 1.13, 0.02]} s={[4.55, 0.1, 1.12]} c="#F5E6CC" r={0.5} />
        {/* counter front panels */}
        {[-1.5, -0.5, 0.5, 1.5].map((x, i) => (
          <B key={i} p={[x, 0.55, 0.51]} s={[0.86, 0.84, 0.04]} c="#96552C" />
        ))}
        {/* espresso machine */}
        <group position={[-0.95, 1.18, 0.05]}>
          <B p={[0, 0.36, 0]} s={[1.0, 0.72, 0.62]} c="#C9D2E3" r={0.28} m={0.7} cast />
          <B p={[0, 0.52, 0.32]} s={[0.86, 0.2, 0.04]} c="#E64A4A" r={0.3} e="#E64A4A" ei={0.25} />
          <Cy p={[-0.25, 0.2, 0.34]} rt={0.11} rb={0.09} h={0.14} c="#3A3F4E" rot={[Math.PI / 2, 0, 0]} />
          <Cy p={[0.25, 0.2, 0.34]} rt={0.11} rb={0.09} h={0.14} c="#3A3F4E" rot={[Math.PI / 2, 0, 0]} />
          <To p={[0, 0.52, 0.35]} R={0.1} T={0.025} c="#FFF4DC" r={0.3} />
          <Cy p={[0.56, 0.3, 0.1]} rt={0.025} rb={0.025} h={0.5} c="#C9D2E3" rot={[0, 0, -0.5]} />
          {[0, 1].map((i) => {
            const p = (t * 0.5 + i * 0.5) % 1;
            return <Sp key={i} p={[-0.25 + i * 0.5, 0.26 + p * 0.3, 0.42 - p * 0.1]} rad={0.05 + p * 0.07} c="#FFFFFF" opacity={0.5 * (1 - p)} r={0.9} seg={8} />;
          })}
        </group>
        {/* pastry dome */}
        <group position={[0.25, 1.18, 0.05]}>
          <Cy p={[0, 0.02, 0]} rt={0.42} rb={0.38} h={0.05} c="#FFF8EC" />
          <Sp p={[0, 0.04, 0]} rad={0.36} c="#DDF4FF" s={[1, 0.72, 1]} opacity={0.35} r={0.08} seg={18} />
          {[0, 1, 2, 3].map((i) => {
            const a = i * 1.57 + 0.4;
            return <Sp key={i} p={[Math.cos(a) * 0.18, 0.14, Math.sin(a) * 0.18]} rad={0.11} c="#E8A552" s={[1.3, 0.6, 0.8]} rot={[0, -a, 0]} r={0.7} seg={10} />;
          })}
          <Sp p={[0, 0.36, 0]} rad={0.055} c="#FFD24A" />
        </group>
        {/* till */}
        <group position={[1.65, 1.18, 0.05]}>
          <B p={[0, 0.18, 0]} s={[0.5, 0.32, 0.42]} c="#3B4A6B" r={0.4} />
          <B p={[0, 0.4, 0.05]} s={[0.42, 0.16, 0.3]} c="#54B8FF" e="#54B8FF" ei={0.8} r={0.2} rot={[-0.4, 0, 0]} />
        </group>
        <Cy p={[-1.85, 1.36, 0.1]} rt={0.16} rb={0.13} h={0.34} c="#FF8FCB" r={0.4} />
        <Cy p={[0.95, 1.3, 0.2]} rt={0.1} rb={0.085} h={0.22} c="#FFF8EC" />
      </group>

      {/* chalkboard */}
      <group position={[-0.4, 2.95, -3.2]}>
        <B p={[0, 0, 0]} s={[2.6, 1.5, 0.08]} c="#8C4A2F" r={0.5} />
        <B p={[0, 0, 0.05]} s={[2.38, 1.28, 0.03]} c="#22313A" r={0.85} />
        <B p={[-0.45, 0.42, 0.075]} s={[1.2, 0.09, 0.02]} c="#FFF4DC" r={0.7} />
        <B p={[-0.65, 0.2, 0.075]} s={[0.8, 0.06, 0.02]} c="#FFD23F" r={0.7} />
        <B p={[-0.55, -0.02, 0.075]} s={[1.0, 0.06, 0.02]} c="#FF9CC8" r={0.7} />
        <B p={[-0.7, -0.24, 0.075]} s={[0.7, 0.06, 0.02]} c="#9CF0D8" r={0.7} />
        <B p={[-0.4, -0.44, 0.075]} s={[1.3, 0.04, 0.02]} c="#FFF4DC" r={0.7} />
        {/* cup doodle */}
        <Cy p={[0.78, 0.3, 0.075]} rt={0.2} rb={0.15} h={0.34} c="#FFF4DC" rot={[Math.PI / 2, 0, 0]} r={0.8} />
        <To p={[1.04, 0.3, 0.075]} R={0.12} T={0.03} c="#FFF4DC" r={0.8} />
        {[0, 1, 2].map((i) => (
          <Sp key={i} p={[0.7 + i * 0.08, 0.58 + 0.05 * Math.sin(t * 3 + i), 0.075]} rad={0.045} c="#FFD23F" r={0.8} seg={6} />
        ))}
      </group>

      {/* pendant lamps */}
      {[-1.7, 0.1, 1.9].map((x, i) => (
        <group key={i} position={[x, 0, -1.1]}>
          <Cy p={[0, 4.4, 0]} rt={0.015} rb={0.015} h={1.2} c="#3B2A22" />
          <Co p={[0, 3.68, 0]} rad={0.36} h={0.36} c={['#FF5C7A', '#12B5A5', '#FFC93C'][i]} open />
          <Sp p={[0, 3.6, 0]} rad={0.14} c="#FFE9A8" e="#FFD97A" ei={1.15} r={0.3} />
        </group>
      ))}
      <pointLight position={[0.1, 3.4, -1.1]} intensity={12} distance={8} color="#FFD9A0" />

      {/* round tables */}
      {[
        [-3.0, 0.35, 0.9],
        [3.1, 0.1, 0.85],
      ].map(([x, z, s], i) => (
        <group key={i} position={[x, 0, z]} scale={[s, s, s]}>
          <Cy p={[0, 0.78, 0]} rt={0.62} rb={0.62} h={0.07} c="#F5E6CC" r={0.45} cast />
          <Cy p={[0, 0.38, 0]} rt={0.05} rb={0.07} h={0.78} c="#3B2A22" />
          <Cy p={[0, 0.03, 0]} rt={0.3} rb={0.34} h={0.06} c="#3B2A22" />
          <Cy p={[0.2, 0.88, 0.12]} rt={0.095} rb={0.075} h={0.14} c={i === 0 ? '#FF5C7A' : '#12B5A5'} />
          <Cy p={[0.2, 0.825, 0.12]} rt={0.16} rb={0.16} h={0.02} c="#FFF8EC" />
          <Cy p={[-0.22, 0.85, -0.05]} rt={0.2} rb={0.17} h={0.035} c="#FFF8EC" />
          <Sp p={[-0.22, 0.89, -0.05]} rad={0.11} c="#E8A552" s={[1.25, 0.62, 0.85]} r={0.7} />
        </group>
      ))}

      {/* plant + lamp */}
      <group position={[4.35, 0, -2.1]}>
        <Cy p={[0, 0.3, 0]} rt={0.32} rb={0.25} h={0.6} c="#E9D8C0" />
        {[0, 1, 2, 3, 4, 5].map((k) => {
          const a = k * 1.05;
          return <Sp key={k} p={[Math.cos(a) * 0.32, 1.0 + (k % 3) * 0.22, Math.sin(a) * 0.32]} rad={0.3} c={k % 2 ? '#3FA65B' : '#56C271'} s={[1, 0.36, 0.6]} rot={[0, -a, 0.5]} seg={12} />;
        })}
      </group>
      <B p={[-1.25, 0.045, 1.35]} s={[0.72, 0.05, 0.5]} c="#FF5C7A" r={0.4} rot={[0, 0.3, 0]} cast />
      <B p={[-1.2, 0.11, 1.35]} s={[0.66, 0.05, 0.46]} c="#FFD23F" r={0.4} rot={[0, 0.5, 0]} />
    </>
  );
}

// ============================================================================ LABORATORY
function Laboratory({ t }: { t: number }) {
  const pulse = 0.7 + 0.35 * Math.sin(t * 2.4);
  return (
    <>
      <color attach="background" args={['#0F1E38']} />
      <fog attach="fog" args={['#12233F', 10, 28]} />
      <hemisphereLight args={['#7FD8FF', '#1A1030', 0.65]} />
      <KeyLight pos={[2.6, 6.2, 5.4]} intensity={2.0} color="#DFF3FF" />
      <RimLight color="#3CF0B0" intensity={1.8} pos={[-4.2, 3.4, 1.5]} />
      <pointLight position={[2.6, 2.0, -1.6]} intensity={10 * pulse} distance={8} color="#FF4FD8" />

      <Plane p={[0, 0, 2]} w={26} d={24} c="#1D2B4A" r={0.42} m={0.25} />
      {Array.from({ length: 6 }).map((_, i) => (
        <B key={i} p={[-3.6 + i * 1.44, 0.012, 2.1]} s={[0.72, 0.014, 0.34]} c={i % 2 ? '#FFC93C' : '#1B1B24'} rot={[0, 0.5, 0]} />
      ))}
      <Plane p={[0, 0.02, 0.15]} w={3.5} d={3.2} c="#263A63" r={0.5} m={0.3} />
      <To p={[0, 0.03, 0.15]} R={1.55} T={0.035} c="#3CF0B0" r={0.4} rot={[Math.PI / 2, 0, 0]} e="#3CF0B0" ei={0.35} />

      {/* back wall + panels */}
      <B p={[0, 3.0, -3.5]} s={[16, 6.4, 0.4]} c="#182B4E" />
      {[
        [-3.0, '#3CF0B0', 0.9],
        [0.2, '#54B8FF', 0.8],
        [3.3, '#FF5CD6', 0.75],
      ].map(([x, c, k], i) => (
        <group key={i} position={[x as number, 3.25, -3.26]}>
          <B p={[0, 0, 0]} s={[2.1, 1.35, 0.1]} c="#0E1A30" r={0.4} />
          <B p={[0, 0, 0.06]} s={[1.9, 1.15, 0.03]} c={c as string} e={c as string} ei={(k as number) * (0.55 * pulse)} r={0.3} />
          {[0, 1, 2, 3, 4].map((j) => (
            <B key={j} p={[-0.65 + 0.2 * j, -0.42 + 0.16 * j * (i % 2 ? 1 : 0.6) + 0.2 * Math.sin(t * 2 + j + i), 0.085]} s={[0.14, 0.4, 0.02]} c="#0E1A30" r={0.5} />
          ))}
        </group>
      ))}
      {/* hazard stripe band */}
      <group position={[0, 1.1, -3.27]}>
        {Array.from({ length: 13 }).map((_, i) => (
          <B key={i} p={[-4.8 + i * 0.8, 0, 0]} s={[0.42, 0.26, 0.05]} c={i % 2 ? '#FFC93C' : '#1B1B24'} rot={[0, 0, 0.5]} />
        ))}
      </group>

      {/* vault door */}
      <group position={[-3.0, 1.55, -3.05]}>
        <To p={[0, 0, 0]} R={0.9} T={0.13} c="#9AA8C7" r={0.3} m={0.7} />
        <To p={[0, 0, 0.05]} R={0.72} T={0.05} c="#3CF0B0" r={0.3} m={0.3} e="#3CF0B0" ei={0.6 * pulse} />
        <Cy p={[0, 0, 0.02]} rt={0.7} rb={0.7} h={0.16} c="#586A8C" r={0.35} m={0.6} rot={[Math.PI / 2, 0, 0]} />
        <group rotation={[0, 0, t * 0.25]}>
          {[0, 1, 2].map((k) => (
            <B key={k} p={[0, 0, 0.14]} s={[1.1, 0.08, 0.06]} c="#C6D2EA" r={0.3} m={0.7} rot={[0, 0, k * 1.047]} />
          ))}
          <Sp p={[0, 0, 0.2]} rad={0.17} c="#FFC93C" r={0.25} m={0.7} />
        </group>
        {Array.from({ length: 8 }).map((_, k) => {
          const a = (k / 8) * Math.PI * 2;
          return <Sp key={k} p={[Math.cos(a) * 0.9, Math.sin(a) * 0.9, 0.06]} rad={0.07} c="#C6D2EA" r={0.3} m={0.7} seg={8} />;
        })}
      </group>

      {/* lab bench with flasks */}
      <group position={[3.05, 0, -2.45]}>
        <B p={[0, 0.5, 0]} s={[2.6, 1.0, 0.9]} c="#34456B" r={0.5} cast recv />
        <B p={[0, 1.03, 0.02]} s={[2.72, 0.08, 1.0]} c="#C6D2EA" r={0.3} m={0.5} />
        {[-0.75, 0.0, 0.7].map((x, i) => {
          const c = ['#3CF0B0', '#FF5CD6', '#54B8FF'][i];
          return (
            <group key={i} position={[x, 1.07, 0.05]}>
              <Cy p={[0, 0.24, 0]} rt={0.06} rb={0.24} h={0.44} c={c} r={0.18} m={0.1} e={c} ei={0.75} opacity={0.82} />
              <Cy p={[0, 0.5, 0]} rt={0.065} rb={0.065} h={0.14} c="#DFF3FF" r={0.15} opacity={0.5} />
              {[0, 1].map((k) => {
                const p = (t * 0.7 + k * 0.5 + i * 0.3) % 1;
                return <Sp key={k} p={[0.04 * Math.sin(p * 9 + i), 0.1 + p * 0.34, 0.04]} rad={0.035} c="#FFFFFF" opacity={0.8} seg={6} />;
              })}
            </group>
          );
        })}
        {/* monitor */}
        <group position={[1.15, 1.07, -0.1]} rotation={[0, -0.35, 0]}>
          <Screen p={[0, 0.42, 0]} w={0.66} h={0.46} c="#3CF0B0" k={0.8 * pulse} />
        </group>
        {/* tubes */}
        <mesh position={[0.4, 0.05, 0]} rotation={[0, 0, 0]}>
          <torusGeometry args={[0.3, 0.035, 8, 20, Math.PI]} />
          <Mat c="#9AA8C7" rough={0.3} metal={0.6} />
        </mesh>
      </group>

      {/* laser scanner rig */}
      <group position={[2.9, 0, -0.9]}>
        <Cy p={[0, 0.45, 0]} rt={0.13} rb={0.22} h={0.9} c="#34456B" cast />
        <Cy p={[0, 0.98, 0]} rt={0.2} rb={0.14} h={0.18} c="#586A8C" r={0.3} m={0.6} />
        <Sp p={[0, 1.08, 0]} rad={0.11} c="#FF4D5E" e="#FF4D5E" ei={1.4 + 0.6 * Math.sin(t * 10)} />
        <Co p={[0, 1.45, 0]} rad={0.16} h={0.5} c="#9AA8C7" open rot={[0, 0, Math.PI]} />
      </group>

      {/* shelf with canisters */}
      <group position={[-4.15, 0, -2.0]}>
        <B p={[0, 1.3, 0]} s={[0.5, 2.6, 1.7]} c="#2A3B60" />
        {[0.7, 1.35, 2.0].map((y, r) =>
          [-0.5, 0, 0.5].map((z, k) => (
            <Cy key={`${r}-${k}`} p={[0.32, y, z]} rt={0.15} rb={0.15} h={0.34} c={['#FFC93C', '#FF5CD6', '#3CF0B0', '#54B8FF'][(r + k) % 4]} r={0.4} e={['#FFC93C', '#FF5CD6', '#3CF0B0', '#54B8FF'][(r + k) % 4]} ei={0.18} />
          ))
        )}
      </group>

      {/* ceiling pipes + steam */}
      {[
        [-1.4, '#3E5580'],
        [-0.9, '#9AA8C7'],
      ].map(([z, c], i) => (
        <Cy key={i} p={[0, 4.5, z as number]} rt={0.11} rb={0.11} h={13} c={c as string} r={0.35} m={0.5} rot={[0, 0, Math.PI / 2]} />
      ))}
      {[0, 1, 2, 3].map((i) => {
        const p = (t * 0.35 + i * 0.25) % 1;
        return <Sp key={i} p={[-1.6 + i * 0.5 + 0.1 * Math.sin(t + i), 1.0 + p * 1.4, -2.2]} rad={0.14 + p * 0.2} c="#BFEFFF" opacity={0.32 * (1 - p)} r={0.9} seg={10} />;
      })}
    </>
  );
}

// ============================================================================ SUPERMARKET
function Supermarket({ t }: { t: number }) {
  const productCols = ['#FF5C7A', '#FFD23F', '#3CE0A0', '#54B8FF', '#FF8FCB', '#FF8A3D', '#7A4DFF', '#42C66B'];
  return (
    <>
      <color attach="background" args={['#EAF6FF']} />
      <fog attach="fog" args={['#EAF6FF', 12, 34]} />
      <hemisphereLight args={['#FFFFFF', '#9AA6BE', 1.05]} />
      <KeyLight pos={[2.6, 6.6, 5.6]} intensity={2.2} color="#FFF6E8" />
      <RimLight color="#BFE4FF" intensity={1.1} pos={[-4.2, 3.4, 1.5]} />

      <Plane p={[0, 0, 2]} w={26} d={24} c="#EAE4D8" r={0.35} />
      {Array.from({ length: 5 }).map((_, i) => (
        <B key={i} p={[0, 0.012, -2.6 + i * 1.25]} s={[12, 0.012, 0.035]} c="#C9C2B4" />
      ))}
      {[-2.5, 0, 2.5].map((x, i) => (
        <B key={i} p={[x, 0.012, 2]} s={[0.035, 0.012, 10]} c="#C9C2B4" />
      ))}

      {/* back wall */}
      <B p={[0, 3.0, -3.6]} s={[16, 6.2, 0.4]} c="#F6EFE2" />
      <B p={[0, 4.6, -3.35]} s={[16, 0.9, 0.12]} c="#FF5C7A" />
      <B p={[0, 4.6, -3.28]} s={[16, 0.14, 0.05]} c="#FFD23F" />
      <B p={[0, 0.45, -3.35]} s={[16, 0.9, 0.1]} c="#F2D7B6" />
      {/* signage boards */}
      {[
        [-3.3, '#54B8FF'],
        [0, '#FFC93C'],
        [3.3, '#3CE0A0'],
      ].map(([x, c], i) => (
        <B key={i} p={[x as number, 3.7, -3.3]} s={[2.4, 0.6, 0.1]} c="#FFF8EC" r={0.5} e={c as string} ei={0.25} />
      ))}

      {/* gondola shelves */}
      {[
        { x: -3.1, rot: 0.0 },
        { x: 3.1, rot: 0.0 },
      ].map((sh, si) => (
        <group key={si} position={[sh.x, 0, -1.15]} rotation={[0, sh.rot, 0]}>
          <B p={[0, 1.45, 0]} s={[0.72, 2.9, 3.9]} c="#F2D7B6" r={0.6} recv />
          <B p={[si === 0 ? 0.38 : -0.38, 2.95, 0]} s={[0.2, 0.14, 3.96]} c="#FF5C7A" />
          {[0.3, 0.86, 1.42, 1.98, 2.54].map((y, r) => (
            <group key={r}>
              <B p={[si === 0 ? 0.42 : -0.42, y, 0]} s={[0.12, 0.06, 3.8]} c="#FFFFFF" r={0.4} />
              {Array.from({ length: 11 }).map((_, k) => {
                const z = -1.65 + k * 0.33;
                const c = productCols[(k * 3 + r * 5 + si * 2) % productCols.length];
                const tall = 0.2 + rand(k + r * 11 + si * 31) * 0.2;
                const wide = 0.2 + rand(k * 3 + r * 7) * 0.08;
                const shape = (k + r + si) % 3;
                const px = si === 0 ? 0.46 : -0.46;
                if (shape === 0) return <B key={k} p={[px + (si === 0 ? 0.02 : -0.02), y + 0.03 + tall / 2, z]} s={[0.2, tall, wide]} c={c} r={0.45} />;
                if (shape === 1) return <Cy key={k} p={[px + (si === 0 ? 0.02 : -0.02), y + 0.03 + tall / 2, z]} rt={wide * 0.42} rb={wide * 0.42} h={tall} c={c} r={0.3} />;
                return <B key={k} p={[px + (si === 0 ? 0.02 : -0.02), y + 0.03 + tall / 2, z]} s={[0.16, tall, wide]} c={c} r={0.35} rot={[0, 0, (rand(k + r) - 0.5) * 0.16]} />;
              })}
            </group>
          ))}
        </group>
      ))}

      {/* spotlight pedestal */}
      <group position={[0, 0, -2.0]}>
        <Cy p={[0, 0.12, 0]} rt={0.62} rb={0.7} h={0.24} c="#FFF8EC" r={0.45} cast recv />
        <Cy p={[0, 0.27, 0]} rt={0.6} rb={0.6} h={0.07} c="#FF5C7A" r={0.4} />
        <Cy p={[0, 5.0, 0.6]} rt={0.08} rb={0.08} h={1.0} c="#3B3F4E" />
        <Co p={[0, 4.4, 0.35]} rad={0.24} h={0.44} c="#2B2F3C" open rot={[-0.5, 0, 0]} />
        <Sp p={[0, 4.3, 0.3]} rad={0.13} c="#FFE9A8" e="#FFD97A" ei={1.3} />
        <Co p={[0, 2.4, 0.15]} rad={1.15} h={4.3} c="#FFE38A" opacity={0.1} open rot={[Math.PI, 0, 0]} />
        <pointLight position={[0, 2.6, 0.3]} intensity={14} distance={7} color="#FFE0A0" />
      </group>

      {/* checkout */}
      <group position={[3.3, 0, 2.2]} rotation={[0, -0.5, 0]}>
        <B p={[0, 0.5, 0]} s={[1.7, 1.0, 0.8]} c="#B8C4D8" r={0.5} />
        <B p={[0, 1.02, 0]} s={[1.76, 0.08, 0.86]} c="#3B4A6B" />
        <B p={[-0.1, 1.08, 0]} s={[0.9, 0.06, 0.5]} c="#2B2F3C" /* belt */ />
        <group position={[0.55, 1.06, 0]}>
          <Cy p={[0, 0.15, 0]} rt={0.05} rb={0.06} h={0.3} c="#3B4A6B" />
          <B p={[0, 0.42, 0]} s={[0.42, 0.3, 0.2]} c="#3B4A6B" rot={[-0.3, 0, 0]} />
          <B p={[0, 0.44, 0.11]} s={[0.32, 0.2, 0.02]} c="#5CF2FF" e="#5CF2FF" ei={0.8} rot={[-0.3, 0, 0]} />
        </group>
      </group>

      {/* ceiling lights */}
      {[-1.8, 0, 1.8].map((z, i) => (
        <B key={i} p={[0, 5.2, z]} s={[7.5, 0.1, 0.5]} c="#FFFFFF" e="#FFFFFF" ei={1.0} r={0.2} />
      ))}
      {/* balloons bunch near entrance */}
      {[0, 1, 2].map((i) => (
        <Sp key={i} p={[-2.3 + i * 0.22 + 0.03 * Math.sin(t * 1.6 + i), 2.6 + 0.2 * Math.cos(i) + 0.03 * Math.sin(t * 2 + i), -2.4]} rad={0.22} c={['#FF5C7A', '#FFD23F', '#54B8FF'][i]} s={[1, 1.2, 1]} r={0.2} />
      ))}
    </>
  );
}

// ============================================================================ GYM
function Gym({ t }: { t: number }) {
  const bounce = Math.abs(Math.sin(t * 3.1));
  const bcols = ['#FF5C7A', '#FFD23F', '#3CE0A0', '#54B8FF', '#FF8FCB', '#FF8A3D'];
  return (
    <>
      <color attach="background" args={['#FFE6C4']} />
      <fog attach="fog" args={['#FFE6C4', 12, 34]} />
      <hemisphereLight args={['#FFF8EC', '#8A6E5A', 1.0]} />
      <KeyLight pos={[3.0, 6.6, 5.6]} intensity={2.35} color="#FFF3E0" />
      <RimLight color="#BFE0FF" intensity={1.2} pos={[-4.4, 3.4, 1.5]} />

      <Plane p={[0, 0, 2]} w={26} d={24} c="#D9A05B" r={0.42} />
      {/* court lines */}
      <B p={[0, 0.012, 1.2]} s={[7.6, 0.012, 0.07]} c="#FFF8EC" />
      <B p={[0, 0.012, -1.9]} s={[7.6, 0.012, 0.07]} c="#FFF8EC" />
      <B p={[-3.8, 0.012, -0.35]} s={[0.07, 0.012, 3.2]} c="#FFF8EC" />
      <B p={[3.8, 0.012, -0.35]} s={[0.07, 0.012, 3.2]} c="#FFF8EC" />
      <To p={[0, 0.014, 0.1]} R={1.2} T={0.035} c="#FFF8EC" rot={[Math.PI / 2, 0, 0]} r={0.5} />
      <To p={[0, 0.014, 0.1]} R={0.62} T={0.035} c="#FFF8EC" rot={[Math.PI / 2, 0, 0]} r={0.5} />

      {/* walls */}
      <B p={[0, 2.9, -3.6]} s={[16, 6.0, 0.4]} c="#F2D6AE" />
      <B p={[0, 0.85, -3.36]} s={[16, 1.7, 0.12]} c="#2B6FD6" />
      <B p={[0, 1.74, -3.36]} s={[16, 0.1, 0.16]} c="#FFD23F" />
      {/* high windows */}
      {[-3.0, 0, 3.0].map((x, i) => (
        <group key={i} position={[x, 4.1, -3.38]}>
          <B p={[0, 0, 0]} s={[2.2, 1.3, 0.1]} c="#FFF8EC" />
          <B p={[0, 0, 0.06]} s={[1.95, 1.05, 0.03]} c="#8FD3FF" e="#7AC8FF" ei={0.85} r={0.2} />
          <B p={[0, 0, 0.09]} s={[0.08, 1.05, 0.03]} c="#FFF8EC" />
        </group>
      ))}

      {/* wall bars */}
      <group position={[-3.6, 0, -3.15]}>
        {[-0.55, 0.55].map((x, i) => (
          <Cy key={i} p={[x, 1.6, 0]} rt={0.07} rb={0.07} h={3.2} c="#C98B4F" />
        ))}
        {Array.from({ length: 9 }).map((_, k) => (
          <Cy key={k} p={[0, 0.35 + k * 0.32, 0]} rt={0.04} rb={0.04} h={1.1} c="#E0AE6E" rot={[0, 0, Math.PI / 2]} />
        ))}
      </group>

      {/* basketball hoop */}
      <group position={[2.7, 0, -2.9]}>
        <Cy p={[0, 1.5, 0]} rt={0.09} rb={0.11} h={3.0} c="#3B4A6B" r={0.4} m={0.3} />
        <B p={[-0.25, 3.15, 0.12]} s={[0.1, 0.1, 0.5]} c="#3B4A6B" />
        <B p={[-0.35, 3.15, 0.42]} s={[1.5, 1.0, 0.07]} c="#FFF8EC" r={0.4} />
        <B p={[-0.35, 3.15, 0.47]} s={[0.66, 0.5, 0.02]} c="#FF5C7A" r={0.5} />
        <To p={[-0.35, 2.9, 0.82]} R={0.26} T={0.035} c="#FF6B1A" r={0.4} rot={[Math.PI / 2, 0, 0]} />
        {Array.from({ length: 8 }).map((_, k) => {
          const a = (k / 8) * Math.PI * 2;
          return <Cy key={k} p={[-0.35 + Math.cos(a) * 0.2, 2.74, 0.82 + Math.sin(a) * 0.2]} rt={0.015} rb={0.015} h={0.3} c="#FFFFFF" rot={[0.25 * Math.sin(a), 0, 0.25 * Math.cos(a)]} />;
        })}
      </group>

      {/* treadmills */}
      {[
        [-2.9, 0.85],
        [2.95, 0.85],
      ].map(([x, s], i) => (
        <group key={i} position={[x, 0, 0.35]} scale={[s, s, s]} rotation={[0, i === 0 ? 0.3 : -0.3, 0]}>
          <B p={[0, 0.14, 0]} s={[1.0, 0.2, 1.9]} c="#2B2F3C" r={0.5} cast recv />
          <B p={[0, 0.25, 0.05]} s={[0.78, 0.03, 1.55]} c="#4A5064" r={0.7} />
          {[-0.42, 0.42].map((dx, k) => (
            <Cy key={k} p={[dx, 0.85, -0.82]} rt={0.045} rb={0.05} h={1.2} c="#9AA8C7" r={0.3} m={0.6} />
          ))}
          <B p={[0, 1.42, -0.78]} s={[1.05, 0.36, 0.16]} c="#3B4A6B" r={0.4} cast />
          <B p={[0, 1.44, -0.69]} s={[0.6, 0.22, 0.02]} c="#5CF2FF" e="#5CF2FF" ei={0.8} />
        </group>
      ))}

      {/* mats */}
      {[
        ['#FF5C7A', 0.06],
        ['#54B8FF', 0.16],
        ['#FFD23F', 0.26],
      ].map(([c, y], i) => (
        <B key={i} p={[-3.2, y as number, 2.4]} s={[1.5, 0.1, 1.0]} c={c as string} r={0.75} rot={[0, 0.25 + i * 0.06, 0]} cast recv />
      ))}
      {/* bunting */}
      <Bunting x0={-3.9} x1={3.9} y={4.5} z={-2.6} t={t} n={11} />

      {/* bouncing basketball */}
      <group position={[0.95, 0.16 + bounce * 1.05, -1.75]}>
        <Sp p={[0, 0, 0]} rad={0.24} c="#FF7A1A" r={0.65} seg={18} />
        <To p={[0, 0, 0]} R={0.24} T={0.018} c="#2B1B12" rot={[t * 2.2, 0.4, 0]} r={0.6} />
        <To p={[0, 0, 0]} R={0.24} T={0.018} c="#2B1B12" rot={[t * 2.2 + Math.PI / 2, 0.4, 0]} r={0.6} />
      </group>
      <Sp p={[0.95, 0.03, -1.75]} rad={0.3} c="#7A5430" s={[1.2, 0.04, 1.2]} opacity={0.35} r={0.9} />
      {/* bench */}
      <B p={[3.2, 0.42, -1.4]} s={[1.6, 0.1, 0.45]} c="#C98B4F" r={0.55} cast />
      {[-0.65, 0.65].map((dx, k) => (
        <B key={k} p={[3.2 + dx, 0.2, -1.4]} s={[0.1, 0.4, 0.42]} c="#3B4A6B" />
      ))}
    </>
  );
}

// ============================================================================ STREET
function Street({ t }: { t: number }) {
  const houses = [
    { x: -4.4, w: 2.0, h: 4.4, c: '#FF8A7A', roof: '#3B3F6E' },
    { x: -2.2, w: 2.0, h: 5.2, c: '#FFD23F', roof: '#7A1230' },
    { x: 0.0, w: 2.0, h: 4.0, c: '#7CD9D0', roof: '#2B3A67' },
    { x: 2.2, w: 2.0, h: 5.0, c: '#C9A2F5', roof: '#5A2D82' },
    { x: 4.4, w: 2.0, h: 4.5, c: '#FFB27A', roof: '#3B3F6E' },
  ];
  return (
    <>
      <color attach="background" args={['#7CC8FF']} />
      <fog attach="fog" args={['#93D6FF', 14, 38]} />
      <hemisphereLight args={['#DFF2FF', '#8A7A6A', 1.05]} />
      <KeyLight pos={[4.0, 7.5, 6.0]} intensity={2.5} color="#FFF2D8" />
      <RimLight color="#BFE4FF" intensity={1.2} pos={[-4.5, 4.0, 2.5]} />

      {/* sun */}
      <Sp p={[5.5, 6.8, -12]} rad={0.9} c="#FFE680" e="#FFD23F" ei={1.3} r={0.3} seg={20} />
      {/* clouds */}
      <Cloud p={[-3.6 + 0.5 * Math.sin(t * 0.22), 6.4, -8]} s={1.3} />
      <Cloud p={[1.2 + 0.6 * Math.sin(t * 0.18 + 1), 7.0, -9.5]} s={1.0} />
      <Cloud p={[4.2 + 0.45 * Math.sin(t * 0.2 + 2), 5.9, -8.5]} s={1.15} />

      {/* ground: pavement + kerb + road */}
      <Plane p={[0, 0, 2.6]} w={30} d={26} c="#CFC9BE" r={0.85} />
      {Array.from({ length: 8 }).map((_, i) => (
        <B key={i} p={[-5.6 + i * 1.6, 0.012, 0.6]} s={[1.5, 0.012, 2.4]} c={i % 2 ? '#C6C0B4' : '#D6D0C5'} />
      ))}
      <B p={[0, 0.07, 1.85]} s={[30, 0.16, 0.22]} c="#AFA89C" r={0.8} />
      <B p={[0, 0.012, 5.4]} s={[30, 0.02, 6.8]} c="#3E4352" r={0.85} />
      {Array.from({ length: 7 }).map((_, i) => (
        <B key={i} p={[-3.6 + i * 1.2, 0.03, 3.6 + (i % 2) * 0.0]} s={[1.4, 0.02, 0.5]} c="#FFE9A8" opacity={0.9} r={0.7} />
      ))}
      {/* zebra crossing */}
      {Array.from({ length: 6 }).map((_, i) => (
        <B key={i} p={[-1.9 + i * 0.76, 0.03, 2.6 + i * 0.55]} s={[0.42, 0.02, 2.0]} c="#FFF8EC" r={0.7} rot={[0, 0.55, 0]} />
      ))}

      {/* houses */}
      {houses.map((h, i) => (
        <group key={i} position={[h.x, 0, -3.4]}>
          <B p={[0, h.h / 2, 0]} s={[h.w, h.h, 2.0]} c={h.c} r={0.75} recv />
          <Co p={[0, h.h + 0.85, 0]} rad={1.55} h={1.7} c={h.roof} seg={4} rot={[0, Math.PI / 4, 0]} r={0.7} />
          <B p={[0.55, h.h + 1.15, -0.35]} s={[0.32, 0.9, 0.32]} c="#B5652A" />
          {/* door */}
          <B p={[0, 0.85, 1.02]} s={[0.62, 1.7, 0.08]} c={['#7A1230', '#2B47D6', '#1F8A8A', '#7A4423', '#5A2D82'][i]} r={0.5} />
          <Sp p={[0.2, 0.85, 1.08]} rad={0.05} c="#FFD24A" r={0.3} m={0.6} />
          {/* windows */}
          {[1.75, 3.0].map((wy, r) =>
            [-0.52, 0.52].map((wx, k) => (
              <group key={`${r}-${k}`} position={[wx, wy + (i % 2) * 0.35, 1.02]}>
                <B p={[0, 0, 0]} s={[0.56, 0.74, 0.07]} c="#FFF8EC" r={0.5} />
                <B p={[0, 0, 0.04]} s={[0.42, 0.6, 0.03]} c={r === 0 && i % 2 === 0 ? '#FFE08A' : '#9AD8FF'} e={r === 0 && i % 2 === 0 ? '#FFD24A' : '#7CC8FF'} ei={0.55} r={0.25} />
                <B p={[0, 0, 0.06]} s={[0.04, 0.6, 0.02]} c="#FFF8EC" />
                <B p={[0, 0, 0.06]} s={[0.42, 0.04, 0.02]} c="#FFF8EC" />
              </group>
            ))
          )}
          {/* awning on two shops */}
          {i % 2 === 1 && (
            <group position={[0, 1.85, 1.25]} rotation={[0.42, 0, 0]}>
              {[0, 1, 2, 3, 4].map((k) => (
                <B key={k} p={[-0.8 + k * 0.4, 0, 0]} s={[0.4, 0.06, 0.9]} c={k % 2 ? '#FFF8EC' : '#FF5C7A'} r={0.6} />
              ))}
            </group>
          )}
        </group>
      ))}

      {/* lamp posts */}
      {[
        [-2.45, -0.55],
        [2.5, -0.7],
        [-3.2, 1.0],
      ].map(([x, z], i) => (
        <group key={i} position={[x, 0, z]}>
          <Cy p={[0, 1.7, 0]} rt={0.055} rb={0.09} h={3.4} c="#22453F" r={0.5} m={0.2} cast />
          <Cy p={[0, 0.12, 0]} rt={0.16} rb={0.2} h={0.24} c="#1B3632" />
          <Sp p={[0, 3.55, 0]} rad={0.23} c="#FFE9A8" e="#FFD97A" ei={1.15} r={0.3} />
          <Co p={[0, 3.82, 0]} rad={0.28} h={0.24} c="#22453F" />
        </group>
      ))}

      {/* cone trees */}
      {[
        [-4.3, -1.1, 1.15],
        [4.3, -1.2, 1.05],
        [-3.0, -2.2, 0.8],
      ].map(([x, z, s], i) => (
        <group key={i} position={[x, 0, z]} scale={[s, s, s]}>
          <Cy p={[0, 0.4, 0]} rt={0.14} rb={0.2} h={0.8} c="#7A4423" />
          <Co p={[0, 1.25, 0]} rad={0.72} h={1.2} c="#2F9E5B" seg={14} />
          <Co p={[0, 2.0, 0]} rad={0.58} h={1.05} c="#37B268" seg={14} />
          <Co p={[0, 2.7, 0]} rad={0.42} h={0.9} c="#45C777" seg={14} />
        </group>
      ))}

      <Bunting x0={-3.5} x1={3.5} y={3.9} z={-0.8} t={t} n={11} />
    </>
  );
}

// ============================================================================ HARBOUR
function Harbour({ t }: { t: number }) {
  const bobA = 0.06 * Math.sin(t * 1.8);
  return (
    <>
      <color attach="background" args={['#5FC5FF']} />
      <fog attach="fog" args={['#84D3FF', 15, 42]} />
      <hemisphereLight args={['#E6F6FF', '#3A6A8A', 1.05]} />
      <KeyLight pos={[4.2, 7.8, 6.2]} intensity={2.6} color="#FFF3D6" />
      <RimLight color="#BFE8FF" intensity={1.25} pos={[-4.5, 4.2, 2.0]} />

      <Sp p={[4.6, 6.9, -13]} rad={1.05} c="#FFE680" e="#FFD23F" ei={1.4} r={0.3} seg={20} />
      <Cloud p={[-4.0 + 0.6 * Math.sin(t * 0.2), 6.2, -9]} s={1.35} />
      <Cloud p={[0.8 + 0.5 * Math.sin(t * 0.17 + 1), 6.9, -11]} s={1.05} />
      <Cloud p={[5.5 + 0.4 * Math.sin(t * 0.22 + 2), 6.0, -10]} s={1.1} />

      {/* sea */}
      <mesh position={[0, -0.42, 4]} rotation={[-Math.PI / 2, 0, 0]}>
        <planeGeometry args={[70, 70]} />
        <meshStandardMaterial color="#1E88E5" roughness={0.25} metalness={0.25} />
      </mesh>
      {[0, 1, 2, 3, 4].map((i) => (
        <Sp key={i} p={[-6 + i * 3 + 0.6 * Math.sin(t * 0.8 + i), -0.34 + 0.06 * Math.sin(t * 1.5 + i * 1.3), 3.6 + (i % 3) * 1.2]} rad={0.5} c="#7FD0FF" s={[2.6, 0.1, 0.9]} r={0.3} opacity={0.85} seg={12} />
      ))}
      {[0, 1, 2].map((i) => (
        <Sp key={`f${i}`} p={[-3 + i * 3.2 + 0.5 * Math.sin(t * 0.9 + i * 2), -0.3, 2.6 + (i % 2) * 1.1]} rad={0.3} c="#FFFFFF" s={[2.2, 0.12, 0.6]} r={0.4} opacity={0.7} seg={12} />
      ))}

      {/* distant quay with houses */}
      <B p={[0, 0.1, -5.6]} s={[30, 1.0, 3.2]} c="#D9C2A0" r={0.8} />
      {[
        [-5.2, '#FF8A7A', 2.2],
        [-3.2, '#FFD23F', 1.8],
        [-1.4, '#7CD9D0', 2.5],
        [0.6, '#C9A2F5', 2.0],
        [2.3, '#FFB27A', 2.4],
      ].map(([x, c, h], i) => (
        <group key={i} position={[x as number, 0.6, -6.6]}>
          <B p={[0, (h as number) / 2, 0]} s={[1.5, h as number, 1.6]} c={c as string} r={0.75} />
          <Co p={[0, (h as number) + 0.5, 0]} rad={1.15} h={1.0} c="#7A1230" seg={4} rot={[0, Math.PI / 4, 0]} />
          <B p={[0, (h as number) * 0.55, 0.82]} s={[0.36, 0.5, 0.05]} c="#FFF8EC" e="#FFE08A" ei={0.4} />
        </group>
      ))}

      {/* lighthouse */}
      <group position={[5.4, 0, -6.4]}>
        <Cy p={[0, 0.6, 0]} rt={0.62} rb={0.75} h={1.2} c="#FFF8EC" />
        <Cy p={[0, 1.7, 0]} rt={0.52} rb={0.62} h={1.0} c="#E63946" />
        <Cy p={[0, 2.7, 0]} rt={0.42} rb={0.52} h={1.0} c="#FFF8EC" />
        <Cy p={[0, 3.55, 0]} rt={0.5} rb={0.46} h={0.16} c="#3B4A6B" />
        <Cy p={[0, 3.95, 0]} rt={0.3} rb={0.3} h={0.62} c="#FFE9A8" e="#FFD97A" ei={1.4 + 0.5 * Math.sin(t * 2.5)} opacity={0.95} />
        <Co p={[0, 4.55, 0]} rad={0.42} h={0.66} c="#E63946" />
        <group rotation={[0, t * 0.9, 0]}>
          <Co p={[1.9, 3.95, 0]} rad={0.55} h={3.8} c="#FFE9A0" opacity={0.14} rot={[0, 0, -Math.PI / 2]} open />
        </group>
      </group>

      {/* pier planks */}
      {Array.from({ length: 11 }).map((_, i) => (
        <B key={i} p={[0, 0.0, -2.4 + i * 0.44]} s={[3.5, 0.14, 0.38]} c={i % 2 ? '#B5763A' : '#A5682F'} r={0.7} recv cast />
      ))}
      {[-1.55, 1.55].map((x, i) =>
        [-2.2, -0.8, 0.6, 1.9].map((z, k) => (
          <Cy key={`${i}-${k}`} p={[x, -0.25, z]} rt={0.11} rb={0.12} h={1.1} c="#7A4A22" r={0.75} />
        ))
      )}
      {/* bunting posts */}
      {[-1.7, 1.7].map((x, i) => (
        <Cy key={i} p={[x, 1.55, -1.9]} rt={0.05} rb={0.06} h={3.1} c="#7A4A22" r={0.7} />
      ))}
      <Bunting x0={-1.7} x1={1.7} y={3.0} z={-1.9} t={t} n={9} />

      {/* pedal boat (right, behind) */}
      <group position={[1.85, -0.3 + bobA, -1.25]} rotation={[0.04 * Math.sin(t * 1.3), -0.5, 0.04 * Math.sin(t * 1.6)]}>
        <B p={[0, 0.22, 0]} s={[0.9, 0.3, 1.9]} c="#FF5C7A" r={0.45} />
        <Sp p={[0, 0.24, 0.92]} rad={0.4} c="#FF5C7A" s={[1.05, 0.5, 1.1]} />
        <Sp p={[0, 0.26, -0.92]} rad={0.38} c="#FF5C7A" s={[1.05, 0.5, 0.8]} />
        <B p={[0, 0.39, 0.1]} s={[0.72, 0.08, 0.62]} c="#FFF8EC" r={0.5} />
        <B p={[0, 0.62, -0.32]} s={[0.66, 0.42, 0.12]} c="#FFF8EC" r={0.5} rot={[-0.2, 0, 0]} />
        <group position={[0, 0.24, -0.62]} rotation={[0, 0, t * 3.2]}>
          <Cy p={[0, 0, 0]} rt={0.32} rb={0.32} h={0.1} c="#FFD23F" r={0.4} m={0.3} rot={[0, 0, Math.PI / 2]} />
          {[0, 1, 2, 3].map((k) => (
            <B key={k} p={[0, 0, 0]} s={[0.1, 0.6, 0.05]} c="#FFF8EC" rot={[(k * Math.PI) / 4, 0, 0]} />
          ))}
        </group>
        <Cy p={[0, 0.5, 0.25]} rt={0.03} rb={0.03} h={1.0} c="#3B4A6B" rot={[-0.5, 0, 0]} />
      </group>

      {/* swan float drifting in the distance */}
      <group position={[-2.7 + 0.35 * Math.sin(t * 0.45), -0.26 + 0.05 * Math.sin(t * 1.7 + 1), -2.75]} rotation={[0, 0.35, 0.05 * Math.sin(t * 1.5)]}>
        <Sp p={[0, 0.28, 0]} rad={0.55} c="#FFFFFF" s={[1.05, 0.62, 1.45]} r={0.55} seg={18} />
        <Sp p={[0, 0.42, 0.55]} rad={0.28} c="#FFFFFF" s={[0.8, 1.5, 0.8]} />
        <Sp p={[0, 0.78, 0.32]} rad={0.26} c="#FFFFFF" />
        <Sp p={[0, 0.82, 0.1]} rad={0.24} c="#FF7A1A" s={[1.5, 1.3, 1.1]} />
        <Sp p={[0, 0.8, 0.62]} rad={0.16} c="#FF8A2A" s={[0.8, 0.7, 1.3]} />
        <Co p={[0, 0.52, -0.62]} rad={0.25} h={0.45} c="#FFFFFF" rot={[0.9, 0, 0]} />
      </group>

      {/* buoys */}
      {[
        [2.5, 0.7, '#E63946'],
        [-2.9, 1.2, '#FFD23F'],
      ].map(([x, z, c], i) => (
        <group key={i} position={[x as number, -0.22 + 0.06 * Math.sin(t * 2 + i * 1.7), z as number]}>
          <Sp p={[0, 0, 0]} rad={0.2} c={c as string} r={0.4} />
          <Cy p={[0, 0.2, 0]} rt={0.04} rb={0.05} h={0.24} c="#FFF8EC" />
        </group>
      ))}

      {/* seagulls */}
      {[0, 1, 2].map((i) => {
        const a = t * 0.5 + i * 2.1;
        return (
          <group key={i} position={[Math.cos(a) * (3.4 + i * 0.5), 4.4 + 0.4 * Math.sin(a * 1.7), -2.5 + Math.sin(a) * 1.6]} rotation={[0, -a, 0.2 * Math.sin(t * 4 + i)]}>
            <B p={[-0.2, 0, 0]} s={[0.42, 0.035, 0.1]} c="#FFFFFF" rot={[0, 0, 0.35]} />
            <B p={[0.2, 0, 0]} s={[0.42, 0.035, 0.1]} c="#FFFFFF" rot={[0, 0, -0.35]} />
            <Sp p={[0, 0, 0]} rad={0.07} c="#FFFFFF" s={[1.2, 0.8, 1.6]} />
          </group>
        );
      })}
    </>
  );
}

// ============================================================================ KITCHEN
function Kitchen({ t }: { t: number }) {
  return (
    <>
      <color attach="background" args={['#FFEBCF']} />
      <fog attach="fog" args={['#FFE4C2', 10, 28]} />
      <hemisphereLight args={['#FFF6E6', '#9A6A4A', 1.0]} />
      <KeyLight pos={[2.8, 6.4, 5.6]} intensity={2.3} color="#FFEBD0" />
      <RimLight color="#FFC08A" intensity={1.25} pos={[-4.4, 3.2, 1.4]} />
      <pointLight position={[0.4, 3.2, -0.6]} intensity={12} distance={8} color="#FFD9A0" />

      {/* checker floor */}
      <Plane p={[0, 0, 2]} w={26} d={24} c="#F4E9D8" r={0.55} />
      {Array.from({ length: 8 }).map((_, r) =>
        Array.from({ length: 9 }).map((_, c) =>
          (r + c) % 2 === 0 ? <B key={`${r}-${c}`} p={[-3.2 + c * 0.8, 0.012, -2.7 + r * 0.8]} s={[0.78, 0.014, 0.78]} c="#C96B4B" r={0.55} recv /> : null
        )
      )}

      {/* back wall + tiles */}
      <B p={[0, 2.9, -3.5]} s={[16, 5.8, 0.3]} c="#FFE2B8" />
      <B p={[0, 0.75, -3.3]} s={[16, 1.5, 0.08]} c="#BFE7EA" r={0.4} />
      {Array.from({ length: 11 }).map((_, i) => (
        <B key={i} p={[-5 + i * 1.0, 0.75, -3.25]} s={[0.04, 1.5, 0.03]} c="#9ED3D6" />
      ))}
      <B p={[0, 1.55, -3.3]} s={[16, 0.12, 0.1]} c="#C96B4B" />

      {/* upper cabinets left */}
      {[-3.9, -3.1, -2.3].map((x, i) => (
        <group key={i} position={[x, 2.75, -3.0]}>
          <B p={[0, 0, 0]} s={[0.74, 0.9, 0.42]} c="#3D8B8B" r={0.55} />
          <B p={[0, 0, 0.22]} s={[0.6, 0.74, 0.03]} c="#4FA3A3" />
          <Sp p={[0.22, -0.26, 0.26]} rad={0.04} c="#FFD24A" r={0.3} m={0.6} />
        </group>
      ))}

      {/* lower counter along the back */}
      <group position={[0.5, 0, -2.55]}>
        <B p={[0, 0.45, 0]} s={[5.4, 0.9, 0.8]} c="#E9D6BC" r={0.6} recv />
        <B p={[0, 0.93, 0.02]} s={[5.5, 0.09, 0.9]} c="#C98B4F" r={0.5} />
        {[-2.1, -1.3, -0.5, 0.3, 1.1, 1.9].map((x, i) => (
          <B key={i} p={[x, 0.45, 0.42]} s={[0.7, 0.74, 0.04]} c="#F2E2CC" />
        ))}
        {[-2.1, -1.3, -0.5, 0.3, 1.1, 1.9].map((x, i) => (
          <Cy key={`h${i}`} p={[x + 0.22, 0.62, 0.46]} rt={0.022} rb={0.022} h={0.18} c="#7A4423" rot={[0, 0, Math.PI / 2]} />
        ))}
      </group>

      {/* stove + kettle */}
      <group position={[2.45, 0, -2.55]}>
        <B p={[0, 0.45, 0]} s={[0.95, 0.9, 0.8]} c="#D9DEE8" r={0.35} m={0.4} />
        <B p={[0, 0.93, 0.02]} s={[1.0, 0.06, 0.88]} c="#2B2F3C" r={0.4} />
        {[
          [-0.24, -0.18],
          [0.24, -0.18],
          [-0.24, 0.2],
          [0.24, 0.2],
        ].map(([x, z], i) => (
          <To key={i} p={[x, 0.975, z]} R={0.12} T={0.028} c={i === 0 ? '#FF4D5E' : '#6A7080'} e={i === 0 ? '#FF4D5E' : undefined} ei={i === 0 ? 0.7 + 0.3 * Math.sin(t * 4) : 0} rot={[Math.PI / 2, 0, 0]} />
        ))}
        {/* kettle */}
        <group position={[-0.24, 0.98, -0.18]}>
          <Sp p={[0, 0.22, 0]} rad={0.22} c="#E63946" s={[1, 0.92, 1]} r={0.3} />
          <Cy p={[0, 0.45, 0]} rt={0.05} rb={0.09} h={0.08} c="#2B2F3C" />
          <Sp p={[0, 0.5, 0]} rad={0.045} c="#2B2F3C" />
          <Co p={[0.24, 0.28, 0]} rad={0.06} h={0.2} c="#E63946" rot={[0, 0, -0.9]} />
          <To p={[-0.18, 0.32, 0]} R={0.14} T={0.03} c="#2B2F3C" rot={[0, 0, 0.3]} arc={Math.PI * 1.2} />
        </group>
        {/* oven front */}
        <B p={[0, 0.5, 0.41]} s={[0.8, 0.5, 0.04]} c="#3B3F4E" r={0.3} />
        <B p={[0, 0.68, 0.45]} s={[0.66, 0.06, 0.05]} c="#C6D2EA" r={0.3} m={0.5} />
      </group>

      {/* sink */}
      <group position={[-1.3, 0.98, -2.55]}>
        <B p={[0, 0, 0]} s={[0.8, 0.05, 0.55]} c="#C6D2EA" r={0.3} m={0.5} />
        <Cy p={[0, 0.2, -0.2]} rt={0.03} rb={0.035} h={0.4} c="#C6D2EA" r={0.3} m={0.6} />
        <Cy p={[0, 0.42, -0.1]} rt={0.03} rb={0.03} h={0.24} c="#C6D2EA" r={0.3} m={0.6} rot={[Math.PI / 2, 0, 0]} />
      </group>

      {/* fridge */}
      <group position={[-3.2, 0, -2.35]}>
        <B p={[0, 1.2, 0]} s={[1.1, 2.4, 0.85]} c="#9AD5E8" r={0.35} m={0.15} cast recv />
        <B p={[0, 1.62, 0.44]} s={[1.04, 0.78, 0.05]} c="#B2E2F1" r={0.35} />
        <B p={[0, 0.62, 0.44]} s={[1.04, 1.1, 0.05]} c="#B2E2F1" r={0.35} />
        {[1.45, 0.95].map((y, i) => (
          <Cy key={i} p={[0.42, y, 0.5]} rt={0.03} rb={0.03} h={0.42} c="#F4F1EA" r={0.3} />
        ))}
        <B p={[-0.25, 1.25, 0.475]} s={[0.18, 0.18, 0.02]} c="#FFD23F" rot={[0, 0, 0.15]} />
        <B p={[-0.05, 1.05, 0.475]} s={[0.15, 0.15, 0.02]} c="#FF5C7A" rot={[0, 0, -0.2]} />
        <B p={[0.16, 1.3, 0.475]} s={[0.14, 0.18, 0.02]} c="#7CF2D4" rot={[0, 0, 0.3]} />
      </group>

      {/* window right */}
      <group position={[3.6, 2.8, -3.32]}>
        <B p={[0, 0, 0]} s={[2.1, 2.2, 0.1]} c="#FFF8EC" r={0.4} />
        <B p={[0, 0, 0.06]} s={[1.84, 1.94, 0.03]} c="#8FD3FF" e="#7AC8FF" ei={0.9} r={0.2} />
        <B p={[0, 0, 0.09]} s={[0.08, 1.94, 0.03]} c="#FFF8EC" />
        <B p={[0, 0.1, 0.09]} s={[1.84, 0.08, 0.03]} c="#FFF8EC" />
        <B p={[-1.15, 0.05, 0.12]} s={[0.34, 2.3, 0.1]} c="#FF5C7A" />
        <B p={[1.15, 0.05, 0.12]} s={[0.34, 2.3, 0.1]} c="#FF5C7A" />
        <Cloud p={[0.3 + 0.2 * Math.sin(t * 0.3), 0.35, 0.12]} s={0.34} />
      </group>

      {/* hanging pans */}
      <group position={[-0.3, 2.25, -1.95]}>
        <Cy p={[0, 0, 0]} rt={0.03} rb={0.03} h={2.4} c="#3B3F4E" rot={[0, 0, Math.PI / 2]} />
        {[
          [-0.75, 0.2, '#2B2F3C', 0.24],
          [-0.15, 0.16, '#C6D2EA', 0.2],
          [0.5, 0.22, '#2B2F3C', 0.26],
          [1.05, 0.17, '#C96B4B', 0.2],
        ].map(([x, len, c, rad], i) => (
          <group key={i} position={[x as number, -0.06, 0]} rotation={[0, 0, 0.07 * Math.sin(t * 1.4 + i * 1.3)]}>
            <Cy p={[0, -(len as number) / 2 - 0.06, 0]} rt={0.018} rb={0.018} h={len as number} c="#3B3F4E" />
            <Cy p={[0, -(len as number) - 0.1, 0]} rt={rad as number} rb={(rad as number) - 0.02} h={0.07} c={c as string} r={0.35} m={0.45} rot={[Math.PI / 2, 0, 0]} />
          </group>
        ))}
      </group>

      {/* pendant lamp */}
      <group position={[0.5, 0, -1.0]}>
        <Cy p={[0, 4.4, 0]} rt={0.015} rb={0.015} h={1.2} c="#3B2A22" />
        <Co p={[0, 3.62, 0]} rad={0.42} h={0.38} c="#FF6B4A" open />
        <Sp p={[0, 3.54, 0]} rad={0.16} c="#FFE9A8" e="#FFD97A" ei={1.2} r={0.3} />
      </group>

      {/* shelf with jars right-center */}
      <group position={[1.3, 2.55, -3.15]}>
        <B p={[0, 0, 0]} s={[1.9, 0.07, 0.3]} c="#C98B4F" r={0.5} />
        {[-0.6, -0.15, 0.3, 0.7].map((x, i) => (
          <group key={i} position={[x, 0.22, 0]}>
            <Cy p={[0, 0, 0]} rt={0.13} rb={0.13} h={0.3} c={['#FFE08A', '#FFB3C7', '#BDE8C8', '#C9B8F5'][i]} r={0.3} opacity={0.85} />
            <Cy p={[0, 0.18, 0]} rt={0.14} rb={0.14} h={0.06} c="#FF5C7A" r={0.4} />
          </group>
        ))}
      </group>
    </>
  );
}

// ============================================================================ THEATRE
function Theatre({ t }: { t: number }) {
  return (
    <>
      <color attach="background" args={['#1B0E33']} />
      <fog attach="fog" args={['#241243', 11, 30]} />
      <hemisphereLight args={['#FFD9C2', '#241243', 0.6]} />
      <KeyLight pos={[1.5, 9.5, 5.0]} intensity={2.4} color="#FFE8CC" />
      <RimLight color="#FF7AA8" intensity={1.6} pos={[-4.0, 4.0, -1.5]} />
      <pointLight position={[0, 4.6, 1.2]} intensity={22} distance={11} color="#FFD7A0" />

      {/* stage floor */}
      <Plane p={[0, 0, 2.2]} w={26} d={24} c="#3A2018" r={0.85} />
      <B p={[0, 0.01, -0.65]} s={[8.2, 0.06, 5.6]} c="#B8743A" r={0.42} recv />
      {Array.from({ length: 9 }).map((_, i) => (
        <B key={i} p={[-3.6 + i * 0.9, 0.045, -0.65]} s={[0.03, 0.012, 5.6]} c="#8E5626" />
      ))}
      {/* stage front lip */}
      <B p={[0, -0.02, 2.22]} s={[8.6, 0.34, 0.3]} c="#6E3A1A" r={0.6} />
      <B p={[0, 0.0, 2.22]} s={[8.6, 0.04, 0.06]} c="#FFC83D" r={0.3} m={0.55} e="#FFB020" ei={0.3} />

      {/* starry backdrop */}
      <B p={[0, 3.2, -3.9]} s={[14, 7.2, 0.3]} c="#101A44" />
      <B p={[0, 3.2, -3.7]} s={[7.4, 6.4, 0.1]} c="#16265E" r={0.8} e="#0E1B4A" ei={0.5} />
      {Array.from({ length: 34 }).map((_, i) => {
        const x = -3.6 + rand(i * 3 + 1) * 7.2;
        const y = 0.9 + rand(i * 7 + 2) * 5.4;
        const tw = 0.6 + 0.4 * Math.sin(t * 2.2 + i * 1.9);
        const s = 0.045 + rand(i * 11) * 0.05;
        return <Sp key={i} p={[x, y, -3.62]} rad={s} c={i % 5 === 0 ? '#FFE08A' : '#FFFFFF'} e={i % 5 === 0 ? '#FFD24A' : '#DCE8FF'} ei={1.2 * tw} seg={6} />;
      })}
      <Sp p={[-2.1, 4.9, -3.6]} rad={0.62} c="#FFE9A8" e="#FFE08A" ei={0.9} r={0.4} seg={22} />
      <Sp p={[-2.36, 5.12, -3.56]} rad={0.14} c="#FFE9A8" opacity={0.35} r={0.4} seg={10} />

      {/* red curtains: side columns + valance */}
      {[-1, 1].map((side) =>
        [2.75, 3.3, 3.85].map((ax, i) => {
          const x = side * ax;
          return (
            <group key={`${side}-${i}`} position={[x, 0, -1.9 + i * 0.18]}>
              <Cy p={[0, 2.6, 0]} rt={0.42} rb={0.52} h={5.2} c={i % 2 ? '#8E1029' : '#A6152F'} r={0.78} seg={14} />
              <Cy p={[0, 0.45, 0]} rt={0.55} rb={0.6} h={0.5} c="#7A0E24" r={0.78} seg={14} />
            </group>
          );
        })
      )}
      {/* curtain tiebacks */}
      {[-1, 1].map((s) => (
        <To key={s} p={[s * 2.72, 1.5, -1.72]} R={0.5} T={0.07} c="#FFC83D" r={0.3} m={0.6} rot={[Math.PI / 2, 0, 0]} />
      ))}
      {/* valance */}
      <group position={[0, 4.95, -1.75]}>
        <B p={[0, 0, 0]} s={[6.2, 0.9, 0.42]} c="#8E1029" r={0.8} />
        {Array.from({ length: 9 }).map((_, i) => (
          <Sp key={i} p={[-2.8 + i * 0.7, -0.42, 0.05]} rad={0.4} c={i % 2 ? '#A6152F' : '#8E1029'} s={[1, 0.62, 0.6]} r={0.8} seg={14} />
        ))}
        <B p={[0, 0.48, 0.08]} s={[6.2, 0.1, 0.1]} c="#FFC83D" r={0.3} m={0.6} />
      </group>

      {/* side columns */}
      {[-4.3, 4.3].map((x, i) => (
        <group key={i} position={[x, 0, -0.8]}>
          <Cy p={[0, 2.5, 0]} rt={0.34} rb={0.4} h={5.0} c="#3A1C55" seg={14} />
          {Array.from({ length: 7 }).map((_, k) => (
            <Cy key={k} p={[0, 0.35 + k * 0.72, 0]} rt={0.43} rb={0.43} h={0.07} c="#FFC83D" r={0.3} m={0.6} />
          ))}
        </group>
      ))}

      {/* footlights */}
      {Array.from({ length: 7 }).map((_, i) => (
        <group key={i} position={[-3.0 + i * 1.0, 0.14, 2.0]}>
          <Co p={[0, 0.1, 0]} rad={0.13} h={0.24} c="#3A2A55" open rot={[Math.PI, 0, 0]} />
          <Sp p={[0, 0.26, 0]} rad={0.085} c="#FFE9A8" e="#FFD24A" ei={1.3 + 0.3 * Math.sin(t * 5 + i)} seg={10} />
        </group>
      ))}

      {/* spotlight rigs with sweeping beams */}
      {[
        [-2.4, '#FFD9A0', 0.0],
        [0.0, '#FFB86B', 1.2],
        [2.4, '#FF9CC8', 2.4],
      ].map(([x, c, ph], i) => {
        const ang = 0.42 * Math.sin(t * 0.8 + (ph as number));
        return (
          <group key={i} position={[x as number, 5.15, 1.6]}>
            <Cy p={[0, 0.5, 0]} rt={0.04} rb={0.04} h={1.0} c="#2B2030" />
            <group rotation={[0.62 + 0.12 * Math.sin(t * 0.7 + i), ang, 0]}>
              <Cy p={[0, 0, 0]} rt={0.17} rb={0.21} h={0.44} c="#2B2030" r={0.35} m={0.5} rot={[Math.PI / 2, 0, 0]} />
              <Sp p={[0, 0, 0.16]} rad={0.15} c={c as string} e={c as string} ei={1.6} />
              <Co p={[0, 0, -2.3]} rad={0.95} h={4.4} c={c as string} opacity={0.09} open rot={[-Math.PI / 2, 0, 0]} />
            </group>
          </group>
        );
      })}

      {/* audience seat silhouettes in the foreground corners */}
      {[-2.9, -2.0, 2.0, 2.9].map((x, i) => (
        <group key={i} position={[x, 0, 3.0]} rotation={[0, x > 0 ? -0.3 : 0.3, 0]}>
          <B p={[0, 0.42, 0]} s={[0.78, 0.84, 0.3]} c="#5A0E22" r={0.85} />
          <B p={[0, 0.94, -0.08]} s={[0.82, 0.36, 0.3]} c="#4A0B1C" r={0.85} />
          <B p={[0, 0.08, 0.14]} s={[0.82, 0.16, 0.5]} c="#3A0816" r={0.85} />
        </group>
      ))}

      {/* floating sparkles */}
      {[0, 1, 2, 3, 4, 5].map((i) => {
        const p = (t * 0.22 + i * 0.17) % 1;
        return <Sp key={i} p={[-2.6 + i * 1.05 + 0.3 * Math.sin(t + i), 0.6 + p * 3.6, 0.4 + 0.3 * Math.cos(i)]} rad={0.05} c="#FFE08A" e="#FFD24A" ei={1.2 * (1 - p * 0.6)} seg={6} />;
      })}
    </>
  );
}

export const ENVIRONMENTS: Record<string, React.FC<{ t: number }>> = {
  office: Office,
  church: Church,
  cafe: Cafe,
  laboratory: Laboratory,
  supermarket: Supermarket,
  gym: Gym,
  street: Street,
  harbour: Harbour,
  kitchen: Kitchen,
  theatre: Theatre,
};

export const PALETTE_REF = PALETTE;
