import type { Scene, Timeline } from './types';

export type Shot = {
  type: string;
  startFrame: number;
  endFrame: number;
  index: number;
  count: number;
};

/**
 * Split a scene into 2-4 camera set-ups. Interior cuts snap to the start of a spoken line
 * (one frame before the first word) so no shot cuts into the middle of a sentence: a two-shot
 * scene puts the first line in the first set-up and the second line in the second. When there
 * are more cuts than un-snapped line starts, the remaining cuts fall back to a weighted split.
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

  const MIN_SHOT = 12;
  // Only lines after the first can move a cut: line 1 belongs to the opening shot.
  const lineCuts = scene.lines
    .slice(1)
    .map((l) => l.startFrame - 1)
    .filter((f) => f > start + MIN_SHOT && f < end - MIN_SHOT);
  const usedLineCuts = new Set<number>();

  const weights: number[] = types.map((_, i) => (i === 0 ? 1.18 : 1));
  const wsum = weights.reduce((a, b) => a + b, 0);
  let acc = 0;
  const bounds: number[] = [start];
  for (let i = 0; i < n - 1; i++) {
    acc += weights[i];
    let cut = Math.round(start + (total * acc) / wsum);
    // Keep minimum shot length and leave room for the remaining shots.
    const remaining = n - 1 - i;
    const lo = bounds[bounds.length - 1] + MIN_SHOT;
    const hi = end - MIN_SHOT * remaining;
    const candidates = lineCuts.filter((f) => !usedLineCuts.has(f) && f >= lo && f <= hi);
    if (candidates.length) {
      let best = candidates[0];
      for (const f of candidates) {
        if (Math.abs(f - cut) < Math.abs(best - cut)) best = f;
      }
      cut = best;
      usedLineCuts.add(cut);
    }
    cut = Math.max(cut, lo);
    cut = Math.min(cut, hi);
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
