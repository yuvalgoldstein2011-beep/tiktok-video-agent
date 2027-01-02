import test from 'node:test';
import assert from 'node:assert/strict';
import { planSceneShots, cutFrames, shotAt } from '../src/shots';
import type { Scene, Line, Timeline } from '../src/types';

function line(speaker: string, startFrame: number, endFrame: number): Line {
  return {
    key: `${speaker}-${startFrame}`,
    speaker,
    text: 'line',
    emotion: 'happy',
    action: 'idle',
    highlight: [],
    start: startFrame / 30,
    end: endFrame / 30,
    startFrame,
    endFrame,
    words: [],
  };
}

function makeScene(
  cameraShots: string[],
  lines: Line[],
  startFrame = 100,
  endFrame = 265,
): Scene {
  return {
    id: 's1',
    index: 0,
    title: 'Test',
    environment: 'office',
    description: '',
    animation: '',
    mood: 'happy',
    actors: ['you', 'mum'],
    focus: 'you',
    cameraShots,
    props: [],
    start: startFrame / 30,
    end: endFrame / 30,
    startFrame,
    endFrame,
    lines,
  };
}

test('a two-shot scene cuts exactly one frame before the second speaker starts', () => {
  // The weighted midpoint lands inside the second line; the cut must snap back to its start.
  const scene = makeScene(['wide', 'closeup'], [line('you', 110, 170), line('mum', 176, 250)]);
  const shots = planSceneShots(scene);
  assert.equal(shots.length, 2);
  assert.equal(shots[0].type, 'wide');
  assert.equal(shots[1].type, 'closeup');
  assert.equal(shots[0].startFrame, 100);
  assert.equal(shots[0].endFrame, 175, 'cut lands one frame before the first word');
  assert.equal(shots[1].startFrame, 175);
  assert.equal(shots[1].endFrame, 265);
  // Each shot fully contains exactly one spoken line.
  for (const shot of shots) {
    const inside = scene.lines.filter((l) => l.startFrame >= shot.startFrame && l.endFrame <= shot.endFrame);
    assert.equal(inside.length, 1, `${shot.type} should contain one full line`);
  }
  // shotAt resolves the frame right before the cut to shot 0, and the cut frame to shot 1.
  assert.equal(shotAt(shots, 174).shot.index, 0);
  assert.equal(shotAt(shots, 175).shot.index, 1);
  assert.equal(shotAt(shots, 175).localFrame, 0);
});

test('close-up shots always isolate one complete line even when the second line is short', () => {
  const scene = makeScene(['wide', 'closeup'], [line('you', 104, 160), line('mum', 163, 200)], 100, 240);
  const shots = planSceneShots(scene);
  const close = shots[1];
  assert.equal(close.type, 'closeup');
  assert.equal(close.startFrame, 162);
  const inside = scene.lines.filter((l) => l.startFrame >= close.startFrame && l.endFrame <= close.endFrame);
  assert.deepEqual(inside.map((l) => l.speaker), ['mum']);
});

test('three set-ups use the one line start for the nearest cut and split the rest by weight', () => {
  const scene = makeScene(['wide', 'medium', 'closeup'], [line('you', 104, 170), line('mum', 176, 250)], 100, 265);
  const shots = planSceneShots(scene);
  assert.equal(shots.length, 3);
  // Cut 1 (weighted ~189) snaps back to the line start 175; cut 2 keeps a later weighted position.
  assert.equal(shots[1].startFrame, 175);
  assert.ok(shots[2].startFrame > shots[1].startFrame + 12);
  assert.equal(shots[2].endFrame, 265);
  assert.ok(shots.every((s) => s.endFrame - s.startFrame >= 12), 'every shot has a minimum length');
});

test('scenes with a single line fall back to a clean weighted split', () => {
  const scene = makeScene(['wide', 'closeup'], [line('you', 104, 180)], 100, 265);
  const shots = planSceneShots(scene);
  assert.equal(shots.length, 2);
  assert.ok(shots[0].endFrame > 100 + 12 && shots[0].endFrame < 265 - 12);
  assert.equal(shots[0].endFrame, shots[1].startFrame);
});

test('more cuts than lines still yields strictly increasing, minimum-length shots', () => {
  const scene = makeScene(
    ['wide', 'medium', 'over_shoulder', 'closeup'],
    [line('you', 104, 150), line('mum', 153, 190)],
    100,
    240,
  );
  const shots = planSceneShots(scene);
  assert.equal(shots.length, 4);
  assert.equal(shots[0].startFrame, 100);
  assert.equal(shots[shots.length - 1].endFrame, 240);
  for (let i = 0; i < shots.length; i++) {
    assert.equal(shots[i].index, i);
    assert.equal(shots[i].count, 4);
    assert.ok(shots[i].endFrame - shots[i].startFrame >= 12);
    if (i > 0) assert.equal(shots[i].startFrame, shots[i - 1].endFrame);
  }
});

test('an empty shot list becomes one close-up covering the whole scene', () => {
  const scene = makeScene([], [line('you', 104, 180)]);
  assert.deepEqual(planSceneShots(scene).map((s) => [s.type, s.startFrame, s.endFrame]), [['closeup', 100, 265]]);
});

test('a single listed shot gets a close-up companion at a minimum-length cut', () => {
  const scene = makeScene(['wide'], [line('you', 104, 180)]);
  const shots = planSceneShots(scene);
  assert.equal(shots.length, 2);
  assert.deepEqual(shots.map((s) => s.type), ['wide', 'closeup']);
  assert.ok(shots[0].endFrame - shots[0].startFrame >= 12);
  assert.ok(shots[1].endFrame - shots[1].startFrame >= 12);
});

test('cutFrames lists every scene start, interior cut and the end card', () => {
  const scenes = [
    makeScene(['wide', 'closeup'], [line('you', 10, 70), line('mum', 76, 150)], 0, 180),
    makeScene([], [line('you', 190, 250)], 180, 300),
  ];
  const tl = { scenes, endCard: { startFrame: 300 } } as unknown as Timeline;
  assert.deepEqual(cutFrames(tl), [0, 75, 180, 300]);
});
