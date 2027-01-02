import type { Line, Scene } from '../types';
import type { Shot } from '../shots';
import { clamp01, easeInOut } from '../theme';

/**
 * Collision-free shot staging.
 *
 * Every shot gets its own layout: close-ups isolate one character, over-the-shoulder is a real
 * two-shot, and group shots lay the cast out in a line perpendicular to the camera. Camera
 * distance is solved by projecting the cast (and props) into screen space and requiring that
 * every bounding box sits inside the frame with a margin AND that no two boxes overlap, at
 * every sampled phase of the shot's camera move. `tests-ts/staging.test.ts` checks this.
 */

export const ASPECT = 1080 / 1920;
/** Horizontal clearance radius of a chibi (wide hair + waving arm reach), per unit scale. */
export const CHARACTER_RADIUS_BASE = 0.98;
export const CHARACTER_HEIGHT_BASE = 2.72;
export const PROP_RADIUS_BASE = 0.5;
export const PROP_HEIGHT_BASE = 1.45;
export const FORMATION_GAP = 0.34;
const GAP_STEPS = [FORMATION_GAP, 0.46, 0.62, 0.82, 1.08, 1.4];
const FRAME_MARGIN = 0.055;
const PROP_MARGIN = 0.03;
const PUSH_IN = 0.06;

export type Vec3 = [number, number, number];

export type ActorPlacement = {
  id: string;
  x: number;
  z: number;
  rotationY: number;
  radius: number;
  height: number;
};

export type PropPlacement = {
  name: string;
  x: number;
  z: number;
  rotation: number;
  scale: number;
  radius: number;
  height: number;
};

export type StagedCamera = {
  fov: number;
  target: Vec3;
  mode: 'solo' | 'orbit';
  /** Solo: camera position at the start of the shot's slow push-in. */
  basePos?: Vec3;
  /** Orbit/group: closest distance, base azimuth + elevation, optional azimuth sweep. */
  distance?: number;
  az?: number;
  el?: number;
  orbit?: { from: number; to: number };
  pushIn: number;
};

export type ShotStaging = {
  shotIndex: number;
  shotType: string;
  featured: string;
  visible: string[];
  /** Visible actors in left-to-right display order. */
  order: string[];
  actors: Record<string, ActorPlacement>;
  props: PropPlacement[];
  camera: StagedCamera;
  solo: boolean;
};

export type ActorInput = { id: string; scale: number };

const KNOWN_SHOTS = new Set(['wide', 'medium', 'closeup', 'extreme', 'low', 'over_shoulder', 'orbit', 'topdown', 'side']);

export function normalizeShotType(type: string): string {
  const t = (type || 'wide').toLowerCase();
  return KNOWN_SHOTS.has(t) ? t : 'wide';
}

/** The actor a shot is about: speaker of the line that fills most of the shot, else the focus. */
export function featuredActor(scene: Scene, shot: Shot): string {
  let best: Line | null = null;
  let bestOverlap = 0;
  for (const line of scene.lines ?? []) {
    const overlap = Math.min(line.endFrame, shot.endFrame) - Math.max(line.startFrame, shot.startFrame);
    if (overlap > bestOverlap) {
      bestOverlap = overlap;
      best = line;
    }
  }
  const speaker = best?.speaker;
  if (speaker && scene.actors.includes(speaker)) return speaker;
  if (scene.actors.includes(scene.focus)) return scene.focus;
  return scene.actors[0];
}

export function characterRadius(scale: number): number {
  return CHARACTER_RADIUS_BASE * (scale || 1);
}

export function characterHeight(scale: number): number {
  return CHARACTER_HEIGHT_BASE * (scale || 1);
}

// --------------------------------------------------------------------------- camera math
type Basis = { f: Vec3; r: Vec3; u: Vec3; tanV: number };

function sub(a: Vec3, b: Vec3): Vec3 {
  return [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
}

function cross(a: Vec3, b: Vec3): Vec3 {
  return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
}

function norm(a: Vec3): Vec3 {
  const l = Math.hypot(a[0], a[1], a[2]) || 1;
  return [a[0] / l, a[1] / l, a[2] / l];
}

function dot(a: Vec3, b: Vec3): number {
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

function cameraBasis(pos: Vec3, target: Vec3, fov: number): Basis {
  const f = norm(sub(target, pos));
  const r = norm(cross(f, [0, 1, 0]));
  const u = cross(r, f);
  return { f, r, u, tanV: Math.tan((fov * Math.PI) / 360) };
}

function projectPoint(p: Vec3, pos: Vec3, b: Basis): { x: number; y: number; z: number } {
  const rel = sub(p, pos);
  const z = dot(rel, b.f);
  if (z <= 0.05) return { x: NaN, y: NaN, z };
  const x = dot(rel, b.r) / (z * b.tanV * ASPECT);
  const y = dot(rel, b.u) / (z * b.tanV);
  return { x, y, z };
}

export type StageBody = {
  key: string;
  kind: 'actor' | 'prop';
  x: number;
  z: number;
  radius: number;
  height: number;
};

type Box = { key: string; kind: 'actor' | 'prop'; minX: number; maxX: number; minY: number; maxY: number };

function bodyBox(body: StageBody, pos: Vec3, basis: Basis): Box | null {
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  for (let i = 0; i < 12; i++) {
    const a = (i / 12) * Math.PI * 2;
    const cx = body.x + Math.cos(a) * body.radius;
    const cz = body.z + Math.sin(a) * body.radius;
    for (const y of [0, body.height]) {
      const p = projectPoint([cx, y, cz], pos, basis);
      if (!Number.isFinite(p.x) || !Number.isFinite(p.y)) return null;
      minX = Math.min(minX, p.x);
      maxX = Math.max(maxX, p.x);
      minY = Math.min(minY, p.y);
      maxY = Math.max(maxY, p.y);
    }
  }
  return { key: body.key, kind: body.kind, minX, maxX, minY, maxY };
}

export type PoseCheck = { ok: boolean; inFrame: boolean; noOverlap: boolean; offenders: string[] };

/** Check one camera pose: every body fully in frame and no two projected boxes intersecting. */
export function checkPose(cam: { pos: Vec3; target: Vec3; fov: number }, bodies: StageBody[]): PoseCheck {
  const basis = cameraBasis(cam.pos, cam.target, cam.fov);
  const boxes: Box[] = [];
  let inFrame = true;
  const offenders: string[] = [];
  for (const body of bodies) {
    const box = bodyBox(body, cam.pos, basis);
    if (!box) {
      inFrame = false;
      offenders.push(`${body.key}:behind-camera`);
      continue;
    }
    const m = body.kind === 'actor' ? FRAME_MARGIN : PROP_MARGIN;
    if (box.minX < -1 + m || box.maxX > 1 - m || box.minY < -1 + m || box.maxY > 1 - m) {
      inFrame = false;
      offenders.push(`${body.key}:out-of-frame`);
    }
    boxes.push(box);
  }
  let noOverlap = true;
  for (let i = 0; i < boxes.length; i++) {
    for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i];
      const b = boxes[j];
      if (a.minX < b.maxX && b.minX < a.maxX && a.minY < b.maxY && b.minY < a.maxY) {
        noOverlap = false;
        offenders.push(`${a.key}x${b.key}`);
      }
    }
  }
  return { ok: inFrame && noOverlap, inFrame, noOverlap, offenders };
}

// --------------------------------------------------------------------------- solos
type SoloSpec = { fov: number; target: (s: number) => Vec3; pos: (s: number, sgn: number) => Vec3 };

const SOLO_SPECS: Record<string, SoloSpec> = {
  closeup: {
    fov: 30,
    target: (s) => [0.05, 1.58 * s, 0.05],
    pos: (s, sgn) => [0.32 * sgn, 1.72 * s, 3.85],
  },
  extreme: {
    fov: 28,
    target: (s) => [0.02, 1.53 * s, 0.06],
    pos: (s, sgn) => [0.04 * sgn, 1.62 * s, 4.7],
  },
};

// --------------------------------------------------------------------------- group solves
type GroupSpec = {
  fov: number;
  el: number;
  targetY: number;
  az?: number;
  orbit?: { from: number; to: number };
};

function dirFrom(az: number, el: number): Vec3 {
  return [Math.sin(az) * Math.cos(el), Math.sin(el), Math.cos(az) * Math.cos(el)];
}

function poseFrom(target: Vec3, az: number, el: number, distance: number, fov: number) {
  const d = dirFrom(az, el);
  return {
    pos: [target[0] + d[0] * distance, target[1] + d[1] * distance, target[2] + d[2] * distance] as Vec3,
    target,
    fov,
  };
}

function orbitDistances(spec: GroupSpec): number[] {
  if (!spec.orbit) return [spec.az ?? 0];
  const out: number[] = [];
  for (let i = 0; i <= 4; i++) out.push(spec.orbit.from + ((spec.orbit.to - spec.orbit.from) * i) / 4);
  return out;
}

/** Smallest camera distance that frames every body without overlaps throughout the move. */
export function solveGroupCamera(target: Vec3, bodies: StageBody[], spec: GroupSpec, pushIn = PUSH_IN): number | null {
  const azimuths = orbitDistances(spec);
  const feasible = (distance: number): boolean => {
    for (const az of azimuths) {
      for (const d of [distance, distance * (1 + pushIn)]) {
        if (!checkPose(poseFrom(target, az, spec.el, d, spec.fov), bodies).ok) return false;
      }
    }
    return true;
  };
  const FAR = 64;
  if (!feasible(FAR)) return null;
  let lo = 2.2;
  let hi = FAR;
  for (let i = 0; i < 32; i++) {
    const mid = (lo + hi) / 2;
    if (feasible(mid)) hi = mid;
    else lo = mid;
  }
  return feasible(hi) ? hi : null;
}

function propScale(name: string): number {
  if (name === 'golden_biscuit' || name === 'cake') return 1.05;
  if (name === 'biscuit_tin') return 0.9;
  return 1;
}

function buildPropPlacements(names: string[], leftEdge: number, rightEdge: number, z: number): PropPlacement[] {
  const list = names.filter((n) => n && n !== 'none').slice(0, 3);
  const out: PropPlacement[] = [];
  let right = rightEdge;
  let left = leftEdge;
  list.forEach((name, i) => {
    const scale = propScale(name);
    const radius = PROP_RADIUS_BASE * scale;
    let x: number;
    if (i % 2 === 0) {
      x = right + 0.42 + radius;
      right = x + radius;
    } else {
      x = left - 0.42 - radius;
      left = x - radius;
    }
    out.push({
      name,
      x,
      z,
      rotation: i % 2 === 0 ? -0.32 : 0.45,
      scale,
      radius,
      height: PROP_HEIGHT_BASE * scale,
    });
  });
  return out;
}

function bodiesOf(actors: ActorPlacement[], props: PropPlacement[]): StageBody[] {
  return [
    ...actors.map((a) => ({ key: a.id, kind: 'actor' as const, x: a.x, z: a.z, radius: a.radius, height: a.height })),
    ...props.map((p, i) => ({ key: `prop${i}:${p.name}`, kind: 'prop' as const, x: p.x, z: p.z, radius: p.radius, height: p.height })),
  ];
}

/** Line the actors up facing +z with the featured actor in the middle; companions alternate sides. */
export function lineFormation(order: string[], actors: ActorInput[], gap: number): { placements: ActorPlacement[]; leftEdge: number; rightEdge: number } {
  const n = order.length;
  const byId = new Map(actors.map((a) => [a.id, a]));
  const radii = order.map((id) => characterRadius(byId.get(id)?.scale ?? 1));
  let width = 0;
  for (let i = 0; i < n; i++) {
    width += radii[i] * 2;
    if (i > 0) width += gap;
  }
  let cursor = -width / 2;
  const placements: ActorPlacement[] = [];
  order.forEach((id, i) => {
    const r = radii[i];
    const x = cursor + r;
    cursor += r * 2 + gap;
    const scale = byId.get(id)?.scale ?? 1;
    placements.push({ id, x, z: 0, rotationY: 0, radius: r, height: characterHeight(scale) });
  });
  return { placements, leftEdge: -width / 2, rightEdge: width / 2 };
}

function orderWithFeaturedCenter(actors: ActorInput[], featured: string): string[] {
  const others = actors.filter((a) => a.id !== featured).map((a) => a.id);
  if (!others.length) return actors.some((a) => a.id === featured) ? [featured] : actors.map((a) => a.id);
  const n = others.length;
  const left = others.slice(0, Math.ceil(n / 2));
  const right = others.slice(Math.ceil(n / 2));
  return [...left, featured, ...right];
}

// --------------------------------------------------------------------------- main planner
export type PlanShotArgs = {
  scene: Scene;
  shot: Shot;
  actors: ActorInput[];
  props: string[];
  side: number;
};

export function planShotStaging({ scene, shot, actors, props, side }: PlanShotArgs): ShotStaging {
  const type = normalizeShotType(shot.type);
  const sceneActors = actors.filter((a) => scene.actors.includes(a.id));
  const pool = sceneActors.length ? sceneActors : actors.slice(0, 1);
  const featured = pool.some((a) => a.id === featuredActor(scene, shot)) ? featuredActor(scene, shot) : pool[0].id;
  const featuredScale = pool.find((a) => a.id === featured)?.scale ?? 1;

  // ---- solo close-ups: nobody else is on stage
  if (type === 'closeup' || type === 'extreme') {
    const spec = SOLO_SPECS[type];
    const placement: ActorPlacement = {
      id: featured,
      x: 0,
      z: 0,
      rotationY: 0.03 * side,
      radius: characterRadius(featuredScale),
      height: characterHeight(featuredScale),
    };
    const s = featuredScale;
    return {
      shotIndex: shot.index,
      shotType: type,
      featured,
      visible: [featured],
      order: [featured],
      actors: { [featured]: placement },
      props: [],
      solo: true,
      camera: {
        fov: spec.fov,
        target: spec.target(s),
        mode: 'solo',
        basePos: spec.pos(s, side >= 0 ? 1 : -1),
        pushIn: 0.065,
      },
    };
  }

  // ---- over the shoulder: a real two-shot with the listener in the left foreground
  if (type === 'over_shoulder') {
    const listener = pool.find((a) => a.id !== featured);
    if (listener) {
      const rf = characterRadius(featuredScale);
      const rl = characterRadius(listener.scale);
      const sx = 0.62;
      const lx = sx - rf - 0.3 - rl;
      const lz = 0.92;
      const speaker: ActorPlacement = {
        id: featured,
        x: sx,
        z: 0,
        rotationY: -0.24,
        radius: rf,
        height: characterHeight(featuredScale),
      };
      const other: ActorPlacement = {
        id: listener.id,
        x: lx,
        z: lz,
        rotationY: Math.atan2(sx - lx, 0 - lz),
        radius: rl,
        height: characterHeight(listener.scale),
      };
      const rightEdge = sx + rf;
      const propPlacements = buildPropPlacements(props, lx - rl, rightEdge, 0.05);
      const bodies = bodiesOf([speaker, other], propPlacements);
      const cx = (lx - rl + Math.max(rightEdge, ...propPlacements.map((p) => p.x + p.radius))) / 2;
      const target: Vec3 = [cx, 1.45, 0.1];
      const spec: GroupSpec = { fov: 38, el: 0.06, targetY: 1.45, az: 0.03 * side };
      const distance = solveGroupCamera(target, bodies, spec) ?? 16;
      return {
        shotIndex: shot.index,
        shotType: type,
        featured,
        visible: [listener.id, featured],
        order: [listener.id, featured],
        actors: { [featured]: speaker, [listener.id]: other },
        props: propPlacements,
        solo: false,
        camera: {
          fov: spec.fov,
          target,
          mode: 'orbit',
          distance,
          az: spec.az,
          el: spec.el,
          pushIn: PUSH_IN,
        },
      };
    }
    // No partner in this scene: a clean single-character medium shot.
    const spec: GroupSpec = { fov: 40, el: 0.04, targetY: 1.45, az: 0.05 * side };
    const order = [featured];
    const radius = characterRadius(featuredScale);
    const placement: ActorPlacement = {
      id: featured,
      x: 0,
      z: 0,
      rotationY: 0,
      radius,
      height: characterHeight(featuredScale),
    };
    const propPlacements = buildPropPlacements(props, -radius, radius, 0.05);
    const bodies = bodiesOf([placement], propPlacements);
    const minX = Math.min(-radius, ...propPlacements.map((p) => p.x - p.radius));
    const maxX = Math.max(radius, ...propPlacements.map((p) => p.x + p.radius));
    const target: Vec3 = [(minX + maxX) / 2, 1.45, 0.05];
    const distance = solveGroupCamera(target, bodies, spec) ?? 16;
    return {
      shotIndex: shot.index,
      shotType: type,
      featured,
      visible: order,
      order,
      actors: { [featured]: placement },
      props: propPlacements,
      solo: false,
      camera: { fov: spec.fov, target, mode: 'orbit', distance, az: spec.az, el: spec.el, pushIn: PUSH_IN },
    };
  }

  // ---- group shots
  const baseSpec: Record<string, GroupSpec> = {
    wide: { fov: 46, el: 0.02, targetY: 1.42, az: 0.1 * side },
    medium: { fov: 44, el: 0.03, targetY: 1.44, az: 0.08 * side },
    // Hero angle from below eye line but safely above the floor slab (a camera below y~0.3
    // clips the cast behind the diorama base in street sets).
    low: { fov: 46, el: -0.075, targetY: 1.45, az: 0.15 * side },
    orbit: { fov: 44, el: 0.03, targetY: 1.44, orbit: { from: -0.2, to: 0.2 } },
    side: { fov: 44, el: 0.03, targetY: 1.44, az: 0.3 * side },
    topdown: { fov: 46, el: 0.62, targetY: 1.1, az: 0.08 * side },
  };
  const spec = baseSpec[type] ?? baseSpec.wide;
  const order = orderWithFeaturedCenter(pool, featured);

  let fallback: ShotStaging | null = null;
  for (const gap of GAP_STEPS) {
    const { placements, leftEdge, rightEdge } = lineFormation(order, pool, gap);
    const propPlacements = buildPropPlacements(props, leftEdge, rightEdge, 0.18);
    const bodies = bodiesOf(placements, propPlacements);
    const minX = Math.min(leftEdge, ...propPlacements.map((p) => p.x - p.radius));
    const maxX = Math.max(rightEdge, ...propPlacements.map((p) => p.x + p.radius));
    const cx = (minX + maxX) / 2;
    const target: Vec3 = [cx, spec.targetY, 0.05];
    const distance = solveGroupCamera(target, bodies, spec);
    const azSamples = orbitDistances(spec);
    const azMid = azSamples.length > 1 ? (spec.orbit!.from + spec.orbit!.to) / 2 : spec.az ?? 0;
    const camDist = distance ?? 40;
    // Rotate actors toward the camera (slightly toward the featured actor for companions).
    for (const p of placements) {
      const dx = Math.sin(azMid) * camDist;
      const dz = Math.cos(azMid) * camDist;
      const faceCam = Math.atan2(cx + dx - p.x, 0.05 + dz - p.z);
      p.rotationY = Math.max(-0.5, Math.min(0.5, faceCam * 0.72));
    }
    const actorMap: Record<string, ActorPlacement> = {};
    for (const p of placements) actorMap[p.id] = p;
    const staging: ShotStaging = {
      shotIndex: shot.index,
      shotType: type,
      featured,
      visible: order,
      order,
      actors: actorMap,
      props: propPlacements,
      solo: false,
      camera: {
        fov: spec.fov,
        target,
        mode: 'orbit',
        distance: distance ?? 40,
        az: spec.az,
        el: spec.el,
        orbit: spec.orbit,
        pushIn: PUSH_IN,
      },
    };
    fallback = staging;
    if (distance !== null) return staging;
  }
  return fallback as ShotStaging;
}

// --------------------------------------------------------------------------- runtime camera
/** Camera pose at a moment in the shot (progress 0..1), including the gentle push-in / orbit. */
export function stagedCameraAt(stg: ShotStaging, progress: number): { pos: Vec3; target: Vec3; fov: number } {
  const c = stg.camera;
  const e = easeInOut(clamp01(progress));
  if (c.mode === 'solo' && c.basePos) {
    const k = c.pushIn * e;
    const pos: Vec3 = [
      c.basePos[0] + (c.target[0] - c.basePos[0]) * k,
      c.basePos[1] + (c.target[1] - c.basePos[1]) * k,
      c.basePos[2] + (c.target[2] - c.basePos[2]) * k,
    ];
    return { pos, target: c.target, fov: c.fov };
  }
  const orbit = c.orbit;
  const az = orbit ? orbit.from + (orbit.to - orbit.from) * e : c.az ?? 0;
  const el = c.el ?? 0;
  const distance = (c.distance ?? 10) * (1 + c.pushIn * (1 - e));
  const d = dirFrom(az, el);
  return {
    pos: [c.target[0] + d[0] * distance, c.target[1] + d[1] * distance, c.target[2] + d[2] * distance],
    target: c.target,
    fov: c.fov,
  };
}

export function stagingBodies(stg: ShotStaging): StageBody[] {
  return bodiesOf(Object.values(stg.actors), stg.props);
}
