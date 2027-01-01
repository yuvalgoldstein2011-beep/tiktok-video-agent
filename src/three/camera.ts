import { clamp01, easeInOut } from '../theme';

export type Vec2 = [number, number];

export type CamPose = {
  pos: [number, number, number];
  target: [number, number, number];
  fov: number;
  roll: number;
};

export type CameraContext = {
  /** [x, z] of the focus character (the person the shot is about). */
  focus: Vec2;
  /** Height multiplier of the focus character (0.93..1.02) so we aim at their eyes. */
  focusScale: number;
  /** [x, z] of every other actor in the scene. */
  others: Vec2[];
  /** 0..1 progress through the current shot. */
  progress: number;
  /** Seconds since the scene started (drives gentle handheld drift). */
  localTime: number;
  /** Deterministic seed per scene/shot. */
  seed: number;
  /** +1 or -1: which side the camera favours. */
  side: number;
  /** Frame index inside the shot (used for the opening zoom punch). */
  localFrame: number;
};

/**
 * Computes a camera pose for one of the eight shot types. Every shot has a slow
 * dolly/orbit plus a tiny handheld drift so no two frames are identical.
 * All heights are multiplied by the focus character's scale so short and tall
 * chibis are always framed at eye level.
 */
export function computeCamera(shot: string, ctx: CameraContext): CamPose {
  const { focus, others, progress, localTime, seed, side, localFrame } = ctx;
  const s = ctx.focusScale || 1;
  const [fx, fz] = focus;
  const e = easeInOut(progress);
  const t = localTime;

  // Mean lateral offset of the other actors relative to the focus character.
  let bx = 0;
  for (const o of others) bx += o[0] - fx;
  bx = others.length ? Math.max(-1.3, Math.min(1.3, bx / others.length)) : 0;
  const sgn = bx >= 0 ? 1 : -1;

  let pos: [number, number, number];
  let target: [number, number, number];
  let fov: number;
  let roll = 0;

  switch (shot) {
    case 'medium': {
      const pipe = others.length > 0;
      const dist = (pipe ? 6.35 : 5.15) - 0.45 * e;
      target = [fx + (pipe ? 0.3 * bx : 0), 1.38 * s, fz];
      pos = [fx + (pipe ? 0.26 * bx : 0) + 0.5 * sgn * side, 1.78 * s + 0.05 * e, fz + dist];
      fov = 34;
      roll = 0.012 * sgn;
      break;
    }
    case 'closeup': {
      // Head-and-shoulders portrait: the whole head (with hair) stays inside the frame.
      target = [fx + 0.05 * bx, 1.58 * s, fz + 0.05];
      pos = [fx + 0.32 * sgn + 0.05 * bx, 1.72 * s - 0.04 * e, fz + 3.85 - 0.25 * e];
      fov = 30;
      roll = -0.02 * sgn;
      break;
    }
    case 'extreme': {
      // Bold face-filling close-up: eyes near the upper third, chin and mouth fully visible, hair inside frame.
      target = [fx + 0.02 * sgn, 1.53 * s, fz + 0.06];
      pos = [fx + 0.05 * sgn, 1.62 * s + 0.012 * Math.sin(t * 0.9), fz + 4.7 - 0.25 * e];
      fov = 28;
      roll = 0.025 * side;
      break;
    }
    case 'low': {
      const dist = (others.length ? 5.6 : 4.55) - 0.35 * e;
      target = [fx + 0.22 * bx, 1.52 * s, fz];
      pos = [fx + 0.62 * sgn, 0.44 + 0.08 * e, fz + dist];
      fov = 38;
      roll = 0.032 * sgn;
      break;
    }
    case 'orbit': {
      const a = side * 0.12 - 0.4 + 0.8 * e;
      const r = (others.length > 1 ? 5.6 : 4.9) - 0.25 * e;
      target = [fx + 0.12 * bx, 1.4 * s, fz];
      pos = [fx + 0.12 * bx + Math.sin(a) * r, 1.75 * s + 0.2 * Math.sin(e * Math.PI), fz + Math.cos(a) * r];
      fov = 34;
      roll = 0.02 * Math.sin(a * 1.3);
      break;
    }
    case 'side': {
      const a = sgn * side * (0.56 + 0.18 * e);
      const r = 5.15 - 0.2 * e;
      target = [fx + 0.28 * bx, 1.42 * s, fz];
      pos = [fx + Math.sin(a) * r, 1.78 * s, fz + Math.cos(a) * r];
      fov = 34;
      roll = 0.02 * sgn;
      break;
    }
    case 'topdown': {
      // High three-quarter angle (about 45 degrees): reads the floor layout but still shows faces.
      target = [fx * 0.6 + 0.3 * bx, 0.95, fz + 0.1];
      pos = [fx * 0.5 + 0.5 * sgn, 4.95 - 0.3 * e, fz + 4.1 - 0.3 * e];
      fov = 40;
      roll = 0.04 * side;
      break;
    }
    case 'wide':
    default: {
      // Frame the whole group; slow lateral drift + push-in.
      const cx = others.length ? (fx + others.reduce((a, o) => a + o[0], 0) / others.length) / 2 : fx;
      const base = others.length ? 7.9 : 7.15;
      const maxSpread = others.reduce((m, o) => Math.max(m, Math.abs(o[0] - fx)), 0);
      const extra = Math.max(0, maxSpread - 0.65) * 1.5;
      target = [cx * 0.7 + 0.12 * bx, 1.44 * s, fz - 0.15];
      pos = [
        cx * 0.55 + 0.55 * side + (e - 0.5) * 0.9,
        1.64 * s + 0.08 * e,
        fz + base + extra - 0.75 * e,
      ];
      fov = 36;
      roll = 0.008 * side;
      break;
    }
  }

  // Opening zoom punch on every cut: short snap that settles quickly.
  if (localFrame < 6) {
    const k = 1 - localFrame / 6;
    fov -= 2.2 * k * k;
  }

  // Handheld drift (deterministic, tiny).
  const hx = 0.03 * Math.sin(t * 1.45 + seed * 1.7) + 0.014 * Math.sin(t * 2.9 + seed);
  const hy = 0.022 * Math.sin(t * 1.9 + seed * 2.3) + 0.01 * Math.sin(t * 3.7 + seed * 0.7);
  const tx = 0.02 * Math.sin(t * 1.15 + seed * 0.9);
  const ty = 0.015 * Math.sin(t * 1.6 + seed * 1.3);

  return {
    pos: [pos[0] + hx, pos[1] + hy, pos[2]],
    target: [target[0] + tx, target[1] + ty, target[2]],
    fov,
    roll: roll + 0.006 * Math.sin(t * 1.2 + seed),
  };
}

export function shotSeed(sceneIndex: number, shotIndex: number): number {
  return sceneIndex * 13.7 + shotIndex * 5.1 + 1.3;
}

export function shotSide(sceneIndex: number, shotIndex: number): number {
  const v = Math.sin(sceneIndex * 3.3 + shotIndex * 2.4 + 0.7);
  return v >= 0 ? 1 : -1;
}

/** Blend factor used for characters popping into a newly cut scene (0..1). */
export function entranceScale(localFrame: number, delay: number): number {
  const x = clamp01((localFrame - delay) / 9);
  return 0.8 + 0.2 * (1 - Math.pow(1 - x, 3));
}
