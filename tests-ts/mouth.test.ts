import test from 'node:test';
import assert from 'node:assert/strict';
import { mouthAt, mouthFromWords } from '../src/lipsync';
import type { Line } from '../src/types';

function makeLine(extra: Partial<Line> = {}): Line {
  return {
    key: 's01_l1',
    speaker: 'you',
    text: 'hello big world',
    emotion: 'happy',
    action: 'idle',
    highlight: [],
    start: 100 / 30,
    end: 104 / 30,
    startFrame: 100,
    endFrame: 104,
    words: [
      { text: 'hello', start: 100 / 30, end: 101.5 / 30 },
      { text: 'big', start: 101.6 / 30, end: 102.6 / 30 },
      { text: 'world', start: 102.7 / 30, end: 103.9 / 30 },
    ],
    ...extra,
  };
}

test('mouthAt follows the audio envelope frame-for-frame when present', () => {
  const line = makeLine({ mouth: [0, 0.5, 1, 0.25] });
  assert.equal(mouthAt(line, 99), 0);
  assert.equal(mouthAt(line, 100), 0);
  assert.equal(mouthAt(line, 101), 0.5);
  assert.equal(mouthAt(line, 102), 1);
  assert.equal(mouthAt(line, 103), 0.25);
  // After the measured audio ends the mouth is closed, even if the line frame range is longer.
  assert.equal(mouthAt(line, 104), 0);
  assert.equal(mouthAt(line, 140), 0);
});

test('mouthAt interpolates fractional positions and clamps to 0..1', () => {
  const line = makeLine({ mouth: [0.2, 0.8] });
  assert.ok(Math.abs(mouthAt(line, 100.5) - 0.5) < 1e-9);
  const clamped = makeLine({ mouth: [1.4, -0.2] });
  assert.equal(mouthAt(clamped, 100), 1);
  assert.equal(mouthAt(clamped, 101), 0);
});

test('mouthAt falls back to word timings when there is no envelope', () => {
  const line = makeLine();
  assert.ok(mouthAt(line, 100.5) > 0.1, 'inside first word the mouth opens');
  assert.equal(mouthAt(line, 150), 0, 'long after the line the mouth is closed');
  assert.ok(mouthFromWords(line, 101.2 / 30) > 0);
});

test('empty envelope falls back instead of freezing the mouth', () => {
  const line = makeLine({ mouth: [] });
  assert.ok(mouthAt(line, 100.5) > 0.1);
});
