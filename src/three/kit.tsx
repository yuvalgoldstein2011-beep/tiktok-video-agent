import React from 'react';
import * as THREE from 'three';

export type Vec3 = [number, number, number];

type MatProps = {
  c: string;
  rough?: number;
  metal?: number;
  e?: string;
  ei?: number;
  opacity?: number;
  side?: THREE.Side;
  flat?: boolean;
};

export const Mat: React.FC<MatProps> = ({ c, rough = 0.62, metal = 0.04, e, ei = 0, opacity, side, flat }) => (
  <meshStandardMaterial
    color={c}
    roughness={rough}
    metalness={metal}
    emissive={e ?? '#000000'}
    emissiveIntensity={ei}
    transparent={opacity !== undefined}
    opacity={opacity ?? 1}
    side={side ?? THREE.FrontSide}
    flatShading={flat ?? false}
  />
);

/** Emissive material that ignores scene lighting (lamps, screens, LEDs). */
export const Glow: React.FC<{ c: string; k?: number; opacity?: number }> = ({ c, k = 1, opacity }) => (
  <meshStandardMaterial
    color={c}
    emissive={c}
    emissiveIntensity={(k ?? 1) * 1.6}
    roughness={0.3}
    transparent={opacity !== undefined}
    opacity={opacity ?? 1}
  />
);

type BoxProps = {
  p: Vec3;
  s: Vec3;
  c: string;
  r?: number;
  m?: number;
  e?: string;
  ei?: number;
  rot?: Vec3;
  cast?: boolean;
  recv?: boolean;
  opacity?: number;
};

export const B: React.FC<BoxProps> = ({ p, s, c, r = 0.62, m = 0.04, e, ei, rot, cast, recv, opacity }) => (
  <mesh position={p} rotation={rot ?? [0, 0, 0]} castShadow={cast ?? false} receiveShadow={recv ?? false}>
    <boxGeometry args={s} />
    <Mat c={c} rough={r} metal={m} e={e} ei={ei ?? 0} opacity={opacity} />
  </mesh>
);

type CylProps = {
  p: Vec3;
  rt: number;
  rb: number;
  h: number;
  c: string;
  seg?: number;
  r?: number;
  m?: number;
  e?: string;
  ei?: number;
  rot?: Vec3;
  cast?: boolean;
  recv?: boolean;
  opacity?: number;
  open?: boolean;
};

export const Cy: React.FC<CylProps> = ({ p, rt, rb, h, c, seg = 18, r = 0.6, m = 0.04, e, ei, rot, cast, recv, opacity, open }) => (
  <mesh position={p} rotation={rot ?? [0, 0, 0]} castShadow={cast ?? false} receiveShadow={recv ?? false}>
    <cylinderGeometry args={[rt, rb, h, seg, 1, open ?? false]} />
    <Mat c={c} rough={r} metal={m} e={e} ei={ei ?? 0} opacity={opacity} />
  </mesh>
);

type SpProps = {
  p: Vec3;
  rad: number;
  c: string;
  s?: Vec3;
  r?: number;
  m?: number;
  e?: string;
  ei?: number;
  rot?: Vec3;
  seg?: number;
  cast?: boolean;
  opacity?: number;
};

export const Sp: React.FC<SpProps> = ({ p, rad, c, s, r = 0.6, m = 0.04, e, ei, rot, seg = 16, cast, opacity }) => (
  <mesh position={p} rotation={rot ?? [0, 0, 0]} scale={s ?? [1, 1, 1]} castShadow={cast ?? false}>
    <sphereGeometry args={[rad, seg, Math.max(8, Math.round(seg * 0.7))]} />
    <Mat c={c} rough={r} metal={m} e={e} ei={ei ?? 0} opacity={opacity} />
  </mesh>
);

type CoProps = {
  p: Vec3;
  rad: number;
  h: number;
  c: string;
  seg?: number;
  r?: number;
  m?: number;
  e?: string;
  ei?: number;
  rot?: Vec3;
  cast?: boolean;
  opacity?: number;
  open?: boolean;
};

export const Co: React.FC<CoProps> = ({ p, rad, h, c, seg = 16, r = 0.62, m = 0.04, e, ei, rot, cast, opacity, open }) => (
  <mesh position={p} rotation={rot ?? [0, 0, 0]} castShadow={cast ?? false}>
    <coneGeometry args={[rad, h, seg, 1, open ?? false]} />
    <Mat c={c} rough={r} metal={m} e={e} ei={ei ?? 0} opacity={opacity} />
  </mesh>
);

type ToProps = {
  p: Vec3;
  R: number;
  T: number;
  c: string;
  rot?: Vec3;
  arc?: number;
  rs?: number;
  ts?: number;
  r?: number;
  m?: number;
  e?: string;
  ei?: number;
  s?: Vec3;
  opacity?: number;
};

export const To: React.FC<ToProps> = ({ p, R, T, c, rot, arc = Math.PI * 2, rs = 10, ts = 28, r = 0.5, m = 0.2, e, ei, s, opacity }) => (
  <mesh position={p} rotation={rot ?? [0, 0, 0]} scale={s ?? [1, 1, 1]}>
    <torusGeometry args={[R, T, rs, ts, arc]} />
    <Mat c={c} rough={r} metal={m} e={e} ei={ei ?? 0} opacity={opacity} />
  </mesh>
);

export const Plane: React.FC<{ p: Vec3; w: number; d: number; c: string; r?: number; m?: number; rot?: Vec3; recv?: boolean; opacity?: number; e?: string; ei?: number }> = ({
  p,
  w,
  d,
  c,
  r = 0.7,
  m = 0.04,
  rot,
  recv = true,
  opacity,
  e,
  ei,
}) => (
  <mesh position={p} rotation={rot ?? [-Math.PI / 2, 0, 0]} receiveShadow={recv}>
    <planeGeometry args={[w, d]} />
    <Mat c={c} rough={r} metal={m} e={e} ei={ei ?? 0} opacity={opacity} />
  </mesh>
);

/** Warm key light with soft shadow map + cool fill: the shared cinematic base rig. */
export const KeyLight: React.FC<{ color?: string; intensity?: number; pos?: Vec3; shadow?: boolean }> = ({ color = '#FFF0DA', intensity = 2.5, pos = [3.4, 6.4, 5.4], shadow = true }) => (
  <directionalLight
    position={pos}
    intensity={intensity}
    color={color}
    castShadow={shadow}
    shadow-mapSize-width={2048}
    shadow-mapSize-height={2048}
    shadow-camera-left={-5}
    shadow-camera-right={5}
    shadow-camera-top={5}
    shadow-camera-bottom={-5}
    shadow-camera-near={0.5}
    shadow-camera-far={22}
    shadow-bias={-0.0006}
    shadow-normalBias={0.035}
  />
);

export const RimLight: React.FC<{ color?: string; intensity?: number; pos?: Vec3 }> = ({ color = '#7FB4FF', intensity = 2.2, pos = [-4.5, 3.4, -3.2] }) => <directionalLight position={pos} intensity={intensity} color={color} />;
