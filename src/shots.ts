import type { Scene, Timeline } from './types';

export type Shot = {
  type: string;
  startFrame: number;
  endFrame: number;
  index: number;
  count: number;
};

/**
 * Split a scene into 2-4 camera set-ups. Interior cuts are snapped to the nearest spoken
 * line start when one is close, so a new angle usually lands on a new sentence.
 */
export function planSceneShots(scene: Scene): Shot[] {
  const types = scene.cameraShots.length >= 2 ? scene.cameraShots : [...scene.cameraShots, 'closeup'];
  const n = types.length;
  const start = scene.startFrame;
  const end = scene.endFrame;
  const total = Math.max(n * 12, end - start);
  if (n === 1) {
    return [{ type: types[0], startFrame: start, endFrame: end, index: 0, count: 1 }];
  }

  const weights: number[] = types.map((_, i) => (i === 0 ? 1.18 : 1));
  const wsum = weights.reduce((a, b) => a + b, 0);
  let acc = 0;
  const bounds: number[] = [start];
  for (let i = 0; i < n - 1; i++) {
    acc += weights[i];
    let cut = Math.round(start + (total * acc) / wsum);
    const lineStarts = scene.lines.map((l) => l.startFrame - 1).filter((f) => f > bounds[bounds.length - 1] + 14 && f < end - 14);
    let best: number | null = null;
    let bestDist = Math.round(0.42 * (timelineFpsGuess(scene) || 30));
    for (const ls of lineStarts) {
      const d = Math.abs(ls - cut);
      if (d < bestDist) {
        best = ls;
        bestDist = d;
      }
    }
    if (best !== null) cut = best;
    // Keep minimum shot length and leave room for the remaining shots.
    const minLen = 12;
    const remaining = n - 1 - i;
    cut = Math.max(cut, bounds[bounds.length - 1] + minLen);
    cut = Math.min(cut, end - minLen * remaining);
    bounds.push(cut);
  }
  bounds.push(end);
  const shots: Shot[] = [];
  for (let i = 0; i < n; i++) {
    const s = bounds[i];
    const e = Math.max(s + 1, bounds[i + 1]);
    shots.push({ type: types[i], startFrame: s, endFrame: e, index: i, count: n });
  }
  return shots;
}

/** The fps is encoded in the scene timing; 30 is the project default. */
function timelineFpsGuess(_scene: Scene): number {
  return 30;
}

export type ShotPlan = {
  scenes: { scene: Scene; shots: Shot[] }[];
};

export function planTimeline(timeline: Timeline): ShotPlan {
  return { scenes: timeline.scenes.map((scene) => ({ scene, shots: planSceneShots(scene) })) };
}

/** Absolute frame numbers of every hard cut (scene changes + interior camera set-ups). */
export function cutFrames(timeline: Timeline): number[] {
  const cuts = new Set<number>();
  for (const scene of timeline.scenes) {
    cuts.add(scene.startFrame);
    for (const shot of planSceneShots(scene)) {
      if (shot.index > 0) cuts.add(shot.startFrame);
    }
  }
  cuts.add(timeline.endCard.startFrame);
  return [...cuts].sort((a, b) => a - b);
}

/** Current shot + progress for a scene at an absolute frame. */
export function shotAt(shots: Shot[], frame: number): { shot: Shot; localFrame: number; progress: number } {
  let current = shots[0];
  for (const shot of shots) {
    if (frame >= shot.startFrame) current = shot;
  }
  const len = Math.max(1, current.endFrame - current.startFrame);
  const localFrame = Math.max(0, frame - current.startFrame);
  return { shot: current, localFrame, progress: Math.min(1, localFrame / len) };
}
