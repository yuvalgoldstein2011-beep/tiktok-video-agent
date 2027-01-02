import test from 'node:test';
import assert from 'node:assert/strict';
import {
  planShotStaging,
  checkPose,
  stagedCameraAt,
  stagingBodies,
  featuredActor,
  characterRadius,
  type ActorInput,
} from '../src/three/staging';
import type { Scene, Line } from '../src/types';
import type { Shot } from '../src/shots';

const SHOT_TYPES = ['wide', 'medium', 'closeup', 'extreme', 'low', 'over_shoulder', 'orbit', 'topdown', 'side'];

function line(speaker: string, startFrame: number, endFrame: number): Line {
  return {
    key: `${speaker}-${startFrame}`,
    speaker,
    text: 'hello there',
    emotion: 'happy',
    action: 'idle',
    highlight: [],
    start: startFrame / 30,
    end: endFrame / 30,
    startFrame,
    endFrame,
    words: [{ text: 'hello', start: startFrame / 30, end: (endFrame - 1) / 30 }],
  };
}

function makeScene(actors: string[], speakers: string[], focus = actors[0]): Scene {
  return {
    id: 's1',
    index: 0,
    title: 'Test',
    environment: 'office',
    description: '',
    animation: '',
    mood: 'happy',
    actors,
    focus,
    cameraShots: ['wide', 'closeup'],
    props: [],
    start: 0,
    end: 6,
    startFrame: 0,
    endFrame: 180,
    lines: speakers.map((sp, i) => line(sp, i * 90 + 4, i * 90 + 80)),
  };
}

function shotOf(type: string, startFrame: number, endFrame: number, index = 0): Shot {
  return { type, startFrame, endFrame, index, count: 2 };
}

test('featuredActor picks the speaker of the line that fills the shot', () => {
  const scene = makeScene(['you', 'mum', 'dog'], ['you', 'mum']);
  assert.equal(featuredActor(scene, shotOf('closeup', 4, 80, 0)), 'you');
  assert.equal(featuredActor(scene, shotOf('closeup', 94, 176, 1)), 'mum');
  // With no overlapping line it falls back to the scene focus.
  assert.equal(featuredActor(scene, shotOf('wide', 170, 180, 0)), 'you');
});

test('close-ups isolate exactly one character: the shot speaker', () => {
  const scene = makeScene(['you', 'mum', 'dog'], ['you', 'mum']);
  const actors: ActorInput[] = scene.actors.map((id, i) => ({ id, scale: [1, 1.02, 0.93][i] }));
  for (const type of ['closeup', 'extreme']) {
    for (const [start, end, expected] of [
      [4, 80, 'you'],
      [94, 176, 'mum'],
    ] as [number, number, string][]) {
      for (const side of [-1, 1]) {
        const stg = planShotStaging({ scene, shot: shotOf(type, start, end), actors, props: ['cake', 'robot'], side });
        assert.equal(stg.solo, true, `${type} must be a solo shot`);
        assert.deepEqual(stg.visible, [expected]);
        assert.deepEqual(Object.keys(stg.actors), [expected]);
        assert.equal(stg.props.length, 0, 'no props in a close-up');
      }
    }
  }
});

test('over_shoulder is a real two-shot with the listener outside the speaker silhouette', () => {
  const scene = makeScene(['you', 'mum', 'dog'], ['you', 'mum']);
  const actors: ActorInput[] = scene.actors.map((id) => ({ id, scale: 1 }));
  const stg = planShotStaging({ scene, shot: shotOf('over_shoulder', 4, 80), actors, props: [], side: 1 });
  assert.equal(stg.solo, false);
  assert.equal(stg.visible.length, 2);
  assert.equal(stg.featured, 'you');
  const speaker = stg.actors.you;
  const listener = stg.actors[stg.visible.find((id) => id !== 'you')!];
  assert.ok(speaker && listener);
  // Listener is in the foreground and to the left, facing the speaker.
  assert.ok(listener.z > speaker.z);
  assert.ok(listener.x < speaker.x);
  assert.ok(listener.radius + speaker.radius < speaker.x - listener.x);
  // Even with the biggest possible chibi the solver keeps every projected box apart.
  for (const p of [0, 0.25, 0.5, 0.75, 1]) {
    const pose = stagedCameraAt(stg, p);
    const check = checkPose(pose, stagingBodies(stg));
    assert.ok(check.ok, `over_shoulder progress ${p}: ${check.offenders.join(', ')}`);
  }
});

test('every group shot frames all actors and props with zero overlap across the whole camera move', () => {
  const scalesPool = [0.93, 0.96, 1, 1.02];
  const propSets: string[][] = [[], ['cake'], ['cake', 'balloon'], ['cake', 'balloon', 'robot']];
  for (let n = 1; n <= 4; n++) {
    const ids = ['you', 'mum', 'dog', 'chef'].slice(0, n);
    const speakers = n >= 2 ? ['you', 'mum'] : ['you'];
    const scene = makeScene(ids, speakers);
    const actors: ActorInput[] = ids.map((id, i) => ({ id, scale: scalesPool[(i + n) % scalesPool.length] }));
    for (const type of SHOT_TYPES) {
      for (const start of [4, 94]) {
        const shot = shotOf(type, start, start + 76, start === 4 ? 0 : 1);
        for (const side of [-1, 1]) {
          for (const props of propSets) {
            const stg = planShotStaging({ scene, shot, actors, props, side });
            const label = `${type} n=${n} start=${start} side=${side} props=${props.length}`;
            if (type === 'closeup' || type === 'extreme') {
              assert.equal(stg.visible.length, 1, label);
              continue;
            }
            if (type === 'over_shoulder') {
              assert.equal(stg.visible.length, n >= 2 ? 2 : 1, label);
              assert.ok(stg.visible.includes(stg.featured), label);
            } else {
              assert.deepEqual([...stg.visible].sort(), [...ids].sort(), label);
            }
            assert.equal(stg.props.length, Math.min(3, props.length), label);
            // Ground-plane silhouettes never intersect (3D guarantee, any angle).
            const placed = Object.values(stg.actors);
            for (let i = 0; i < placed.length; i++) {
              for (let j = i + 1; j < placed.length; j++) {
                const a = placed[i];
                const b = placed[j];
                const gap = Math.hypot(a.x - b.x, a.z - b.z) - a.radius - b.radius;
                assert.ok(gap >= 0.25, `${label}: ${a.id}/${b.id} ground gap ${gap.toFixed(3)}`);
              }
            }
            for (const a of placed) {
              for (const p of stg.props) {
                const gap = Math.hypot(a.x - p.x, a.z - p.z) - a.radius - p.radius;
                assert.ok(gap >= 0.1, `${label}: prop ${p.name}/${a.id} ground gap ${gap.toFixed(3)}`);
              }
            }
            // Projected bounding boxes: in frame and pairwise disjoint at every sampled moment.
            const bodies = stagingBodies(stg);
            for (let k = 0; k <= 10; k++) {
              const progress = k / 10;
              const pose = stagedCameraAt(stg, progress);
              const check = checkPose(pose, bodies);
              assert.ok(check.ok, `${label} progress=${progress}: ${check.offenders.join(', ')}`);
            }
          }
        }
      }
    }
  }
});

test('character clearance radius covers the widest chibi silhouette', () => {
  // Dreads reach ~0.81 from centre and a waving hand ~0.95; the radius must cover the waving arm.
  assert.ok(characterRadius(1) >= 0.95);
  assert.ok(characterRadius(1.02) > characterRadius(1));
});
