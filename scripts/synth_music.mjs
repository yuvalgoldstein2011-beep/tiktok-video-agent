#!/usr/bin/env node
/**
 * Procedural, original music + sound-effect synthesiser for TikTok Video Agent.
 *
 * Everything is generated from scratch with pure maths (sine/noise/no samples, no loops,
 * no downloaded audio): a bouncy storybook underscore that changes energy per scene mood,
 * a whoosh + pop on every scene cut, and a short fanfare for the end card.
 *
 * Usage: node scripts/synth_music.mjs --timeline work/<slot>/timeline.json --out work/<slot>/audio/music.wav --seed 12345
 */
import fs from 'node:fs';
import path from 'node:path';

const SR = 48000;

function parseArgs(argv) {
  const out = {};
  for (let i = 2; i < argv.length; i++) {
    const a = argv[i];
    if (a.startsWith('--')) {
      const key = a.slice(2);
      const next = argv[i + 1];
      if (next === undefined || next.startsWith('--')) out[key] = true;
      else {
        out[key] = next;
        i++;
      }
    }
  }
  return out;
}

function hashString(s) {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

function mulberry32(seed) {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const midiHz = (m) => 440 * Math.pow(2, (m - 69) / 12);

// Diatonic-ish four-bar progressions as smooth voice-led triads (MIDI note numbers).
const PROGRESSIONS = [
  [[60, 64, 67], [59, 62, 67], [57, 60, 64], [57, 60, 65]], // C  G  Am F
  [[60, 64, 67], [57, 60, 64], [57, 60, 65], [59, 62, 67]], // C  Am F  G
  [[57, 60, 64], [57, 60, 65], [60, 64, 67], [59, 62, 67]], // Am F  C  G
  [[57, 60, 65], [59, 62, 67], [57, 60, 64], [60, 64, 67]], // F  G  Am C
  [[60, 64, 67], [55, 59, 64], [57, 60, 65], [59, 62, 67]], // C  Em F  G
  [[57, 60, 64], [60, 64, 67], [59, 62, 67], [57, 60, 65]], // Am C  G  F
];
const BASS_OFFSET = { 60: -12, 59: -12, 57: -12, 55: -12 };

const CALM = new Set(['deadpan', 'neutral', 'sad', 'crying']);
const BRIGHT = new Set(['happy', 'excited', 'smug']);

function energyForMood(mood) {
  if (BRIGHT.has(mood)) return 2;
  if (CALM.has(mood)) return 1;
  return 3; // angry, scared, shocked, confused, disgusted -> dramatic
}

class Mix {
  constructor(n) {
    this.n = n;
    this.L = new Float32Array(n);
    this.R = new Float32Array(n);
  }
  add(buf, startSec, gain = 1, pan = 0) {
    const start = Math.round(startSec * SR);
    const gl = gain * Math.cos(((pan + 1) * Math.PI) / 4);
    const gr = gain * Math.sin(((pan + 1) * Math.PI) / 4);
    const L = this.L;
    const R = this.R;
    const n = this.n;
    const len = buf.length;
    for (let i = 0; i < len; i++) {
      const j = start + i;
      if (j < 0) continue;
      if (j >= n) break;
      const s = buf[i];
      L[j] += s * gl;
      R[j] += s * gr;
    }
  }
}

/** Soft marimba-ish pluck. */
function tonePluck(freq, dur, vel = 1) {
  const len = Math.max(1, Math.round(dur * SR));
  const out = new Float32Array(len);
  for (let i = 0; i < len; i++) {
    const t = i / SR;
    const atk = Math.min(1, t / 0.006);
    const env = atk * Math.exp(-t * 6.5);
    const s =
      Math.sin(2 * Math.PI * freq * t) +
      0.38 * Math.sin(2 * Math.PI * freq * 2.0 * t) * Math.exp(-t * 9) +
      0.16 * Math.sin(2 * Math.PI * freq * 3.01 * t) * Math.exp(-t * 16);
    out[i] = s * env * vel * 0.5;
  }
  return out;
}

/** Bell / glockenspiel sparkle. */
function toneBell(freq, dur, vel = 1) {
  const len = Math.max(1, Math.round(dur * SR));
  const out = new Float32Array(len);
  for (let i = 0; i < len; i++) {
    const t = i / SR;
    const env = Math.min(1, t / 0.004) * Math.exp(-t * 4.2);
    const s =
      Math.sin(2 * Math.PI * freq * t) +
      0.5 * Math.sin(2 * Math.PI * freq * 2.76 * t) * Math.exp(-t * 8) +
      0.25 * Math.sin(2 * Math.PI * freq * 5.4 * t) * Math.exp(-t * 14);
    out[i] = s * env * vel * 0.32;
  }
  return out;
}

/** Round bass with a touch of second harmonic. */
function toneBass(freq, dur, vel = 1) {
  const len = Math.max(1, Math.round(dur * SR));
  const out = new Float32Array(len);
  for (let i = 0; i < len; i++) {
    const t = i / SR;
    const atk = Math.min(1, t / 0.012);
    const rel = Math.min(1, (dur - t) / 0.05);
    const env = atk * rel * (0.55 + 0.45 * Math.exp(-t * 5));
    const s = Math.sin(2 * Math.PI * freq * t) + 0.22 * Math.sin(2 * Math.PI * freq * 2 * t) + 0.08 * Math.sin(2 * Math.PI * freq * 3 * t);
    out[i] = Math.tanh(s * 1.15) * env * vel * 0.62;
  }
  return out;
}

/** Warm detuned pad; returns [L, R]. */
function tonePad(freqs, dur, vel = 1) {
  const len = Math.max(1, Math.round(dur * SR));
  const L = new Float32Array(len);
  const R = new Float32Array(len);
  const atk = 0.35;
  const rel = 0.5;
  for (let i = 0; i < len; i++) {
    const t = i / SR;
    const env = Math.min(1, t / atk) * Math.min(1, (dur - t) / rel);
    let sl = 0;
    let sr = 0;
    for (let k = 0; k < freqs.length; k++) {
      const f = freqs[k];
      const det = 1 + (k - 1) * 0.0022;
      const lfo = 0.86 + 0.14 * Math.sin(2 * Math.PI * (0.22 + 0.07 * k) * t + k);
      sl += Math.sin(2 * Math.PI * f * det * t) + 0.28 * Math.sin(2 * Math.PI * f * det * 2 * t) + 0.1 * Math.sin(2 * Math.PI * f * det * 3 * t);
      sr += Math.sin(2 * Math.PI * f * (1 / det) * t + 0.6) + 0.28 * Math.sin(2 * Math.PI * f * (1 / det) * 2 * t) + 0.1 * Math.sin(2 * Math.PI * f * (1 / det) * 3 * t);
    }
    L[i] = (sl * env * vel * 0.075) / Math.sqrt(freqs.length);
    R[i] = (sr * env * vel * 0.075) / Math.sqrt(freqs.length);
  }
  return [L, R];
}

/** Soft kick drum. */
function toneKick(vel = 1) {
  const len = Math.round(0.22 * SR);
  const out = new Float32Array(len);
  let phase = 0;
  for (let i = 0; i < len; i++) {
    const t = i / SR;
    const f = 46 + 110 * Math.exp(-t * 34);
    phase += (2 * Math.PI * f) / SR;
    const env = Math.exp(-t * 15) * Math.min(1, t / 0.002);
    out[i] = Math.sin(phase) * env * vel * 0.8 + Math.exp(-t * 180) * 0.25 * vel;
  }
  return out;
}

/** Filtered-noise shaker. */
function toneShaker(rand, dur = 0.07, vel = 1) {
  const len = Math.round(dur * SR);
  const out = new Float32Array(len);
  let prev = 0;
  for (let i = 0; i < len; i++) {
    const t = i / SR;
    const n = rand() * 2 - 1;
    const hp = n - prev * 0.92;
    prev = n;
    out[i] = hp * Math.exp(-t * 70) * Math.min(1, t / 0.003) * vel * 0.17;
  }
  return out;
}

/** Low tom / dramatic hit. */
function toneTom(freq = 96, vel = 1) {
  const len = Math.round(0.3 * SR);
  const out = new Float32Array(len);
  let phase = 0;
  for (let i = 0; i < len; i++) {
    const t = i / SR;
    const f = freq * (0.72 + 0.5 * Math.exp(-t * 22));
    phase += (2 * Math.PI * f) / SR;
    const env = Math.exp(-t * 9) * Math.min(1, t / 0.003);
    out[i] = Math.sin(phase) * env * vel * 0.7;
  }
  return out;
}

/** Noise sweep used as a scene-change whoosh. */
function toneWhoosh(rand, dur = 0.5, rising = true, vel = 1) {
  const len = Math.round(dur * SR);
  const out = new Float32Array(len);
  let lp = 0;
  let bp = 0;
  for (let i = 0; i < len; i++) {
    const t = i / SR;
    const u = t / dur;
    const n = rand() * 2 - 1;
    // time-varying one-pole low-pass + high-pass difference -> band sweep
    const cut = rising ? 0.02 + 0.5 * u * u : 0.5 - 0.46 * u;
    lp += cut * (n - lp);
    bp = lp - bp * 0.02;
    const env = Math.pow(Math.sin(Math.PI * Math.min(1, u)), 1.6);
    out[i] = (bp * 1.8) * env * vel * 0.55;
  }
  return out;
}

/** Cartoon pop. */
function tonePop(freq = 520, vel = 1) {
  const len = Math.round(0.16 * SR);
  const out = new Float32Array(len);
  let phase = 0;
  for (let i = 0; i < len; i++) {
    const t = i / SR;
    const f = freq * (1 + 1.2 * Math.exp(-t * 60));
    phase += (2 * Math.PI * f) / SR;
    out[i] = Math.sin(phase) * Math.exp(-t * 26) * vel * 0.85;
  }
  return out;
}

function main() {
  const args = parseArgs(process.argv);
  if (!args.timeline || !args.out) {
    console.error('Usage: node scripts/synth_music.mjs --timeline <timeline.json> --out <music.wav> [--seed N] [--gain 1.0]');
    process.exit(2);
  }
  const timeline = JSON.parse(fs.readFileSync(args.timeline, 'utf8'));
  const duration = Number(timeline.durationInSeconds || (timeline.durationInFrames || 0) / (timeline.fps || 30));
  if (!(duration > 1)) {
    console.error('Timeline has no duration');
    process.exit(2);
  }
  const seedBase = args.seed !== undefined && args.seed !== true ? Number(args.seed) : hashString(String(timeline.title || 'story'));
  const rand = mulberry32(seedBase >>> 0);
  const n = Math.round(duration * SR);
  const mix = new Mix(n);

  const BPM = 112;
  const beat = 60 / BPM;
  const bar = beat * 4;
  const eighth = beat / 2;
  const scenes = (timeline.scenes || []).map((s, i) => ({ start: Number(s.start || 0), end: Number(s.end || duration), mood: s.mood || 'deadpan', index: i }));
  const endcardStart = Number(timeline.endCard?.start ?? (timeline.contentEndFrame || timeline.durationInFrames || 0) / (timeline.fps || 30));
  if (!scenes.length) scenes.push({ start: 0, end: endcardStart, mood: 'deadpan', index: 0 });

  const progIdx = Math.floor(rand() * PROGRESSIONS.length);
  const prog = PROGRESSIONS[progIdx];
  // Melodic cell: 8 eighth-note steps per bar, values index into expanded chord tones or -1 for rest.
  const cells = [
    [0, 2, 1, 3, 2, 4, 1, 3],
    [0, 1, 2, 1, 3, 2, 4, 2],
    [0, 2, 3, -1, 1, 3, 4, 2],
    [2, 1, 0, 2, 3, 4, 2, 1],
  ];
  const cell = cells[Math.floor(rand() * cells.length)];

  const energyAt = (t) => {
    for (const s of scenes) if (t >= s.start && t < s.end) return energyForMood(s.mood);
    return 1;
  };

  // ---- music grid ------------------------------------------------------
  const totalBars = Math.ceil(Math.max(duration, endcardStart) / bar) + 1;
  for (let b = 0; b < totalBars; b++) {
    const barStart = b * bar;
    if (barStart >= duration - 0.2) break;
    const chord = prog[b % prog.length];
    const energy = energyAt(barStart + 0.05);
    const inEnd = barStart >= endcardStart - 0.05;
    const bright = inEnd || energy === 2;
    const tense = !inEnd && energy === 3;
    const calm = !inEnd && energy === 1;

    const root = chord[0] + (BASS_OFFSET[chord[0]] ?? -12);
    // Bass: beat 1 & 3 long, beat 2/4 lighter (root / fifth).
    const bassSteps = bright ? [0, 2, 3] : [0, 2];
    mix.add(toneBass(midiHz(root), beat * 0.92, 0.95), barStart, 0.95, 0);
    if (bassSteps.includes(2)) mix.add(toneBass(midiHz(root), beat * 0.8, 0.6), barStart + 2 * beat, 0.9, 0);
    if (bassSteps.includes(3)) mix.add(toneBass(midiHz(root + 7), beat * 0.7, 0.5), barStart + 3 * beat, 0.9, 0);
    if (bright && b % 2 === 1) mix.add(toneBass(midiHz(root + 12), beat * 0.35, 0.45), barStart + 3.5 * beat, 0.85, 0);

    // Pad: one chord per bar (softer in calm scenes, fuller in end card).
    const padNotes = chord.map((m) => midiHz(m));
    const [pl, pr] = tonePad(padNotes, Math.min(bar + 0.25, duration - barStart), calm ? 0.92 : bright ? 0.8 : 0.85);
    const pStart = Math.round(barStart * SR);
    for (let i = 0; i < pl.length && pStart + i < n; i++) {
      mix.L[pStart + i] += pl[i];
      mix.R[pStart + i] += pr[i];
    }

    // Pluck arpeggio.
    const tones = [];
    for (let k = 0; k < 3; k++) tones.push(chord[k] + 12);
    tones.push(chord[0] + 24, chord[1] + 24, chord[2] + 24);
    const activeSteps = calm ? [0, 2, 4, 6] : tense ? [0, 1, 2, 3, 4, 5, 6, 7] : [0, 1, 2, 3, 4, 5, 6, 7];
    for (const step of activeSteps) {
      const ci = step % 8;
      let idx = cell[(ci + (b % 2)) % 8];
      if (idx < 0) continue;
      if (calm && ci % 4 === 2) idx = (idx + 2) % tones.length;
      const note = tones[idx % tones.length];
      const t = barStart + step * eighth;
      if (t >= duration - 0.3) continue;
      const pan = step % 2 === 0 ? -0.32 : 0.32;
      const isTense = tense && step % 2 === 0;
      const f = midiHz(isTense ? note - 12 : note);
      mix.add(tonePluck(f, eighth * 2.4, (calm ? 0.82 : 0.95) * (step % 2 === 0 ? 1 : 0.8)), t, 0.62, pan);
    }

    // Glockenspiel answers in bright scenes / end card.
    if (bright) {
      for (const step of [3, 7]) {
        const t = barStart + step * eighth + 0.02;
        if (t >= duration - 0.3) continue;
        const note = chord[(step + b) % 3] + 24 + ((step + b) % 2 === 0 ? 0 : 12);
        mix.add(toneBell(midiHz(note), 0.9, 0.9), t, 0.5, step === 3 ? 0.4 : -0.4);
      }
    }

    // Percussion.
    if (bright) {
      mix.add(toneKick(1), barStart, 0.62, 0);
      mix.add(toneKick(0.85), barStart + 2 * beat, 0.62, 0);
      for (let s = 0; s < 8; s++) {
        const off = s % 2 === 1;
        mix.add(toneShaker(rand, 0.06, off ? 1 : 0.55), barStart + s * eighth, 0.55, off ? 0.22 : -0.18);
      }
    } else if (tense) {
      mix.add(toneKick(1), barStart, 0.6, 0);
      mix.add(toneTom(92, 0.8), barStart + 2 * beat, 0.42, -0.2);
      mix.add(toneTom(80, 0.7), barStart + 3 * beat, 0.4, 0.2);
      mix.add(toneTom(108, 0.55), barStart + 3.5 * beat, 0.36, 0.1);
    } else {
      mix.add(toneShaker(rand, 0.05, 0.65), barStart + beat, 0.42, 0.2);
      mix.add(toneShaker(rand, 0.05, 0.65), barStart + 3 * beat, 0.42, -0.2);
    }
  }

  // ---- scene transitions: whoosh + pop on every cut --------------------
  scenes.forEach((s, i) => {
    if (i === 0) {
      mix.add(toneWhoosh(rand, 0.55, true, 0.75), 0.0, 0.6, 0);
    } else {
      const t = Math.max(0, s.start - 0.16);
      mix.add(toneWhoosh(rand, 0.5, i % 2 === 0, 1.0), t, 0.62, i % 2 === 0 ? -0.35 : 0.35);
      mix.add(tonePop(470 + (i % 5) * 45, 0.8), s.start + 0.02, 0.34, 0);
    }
  });

  // ---- end card fanfare ------------------------------------------------
  const endChord = prog[(Math.floor(endcardStart / bar) + 1) % prog.length];
  mix.add(toneWhoosh(rand, 0.55, true, 0.9), Math.max(0, endcardStart - 0.22), 0.55, 0);
  mix.add(tonePop(620, 1), endcardStart, 0.5, 0);
  const fanfare = [...endChord.map((m) => m + 12), endChord[0] + 24, endChord[1] + 24, endChord[2] + 24, endChord[0] + 36];
  fanfare.forEach((m, k) => {
    const t = endcardStart + 0.06 + k * 0.085;
    if (t < duration - 0.2) mix.add(toneBell(midiHz(m), 1.6, 1), t, 0.56, (k % 2 === 0 ? -1 : 1) * 0.3);
  });
  mix.add(toneBell(midiHz(endChord[0] + 24), 2.2, 0.9), endcardStart + 0.06 + fanfare.length * 0.085, 0.5, 0);

  // ---- master: gentle limiter, fades, normalise ------------------------
  const fadeIn = 0.12 * SR;
  const fadeOut = Math.min(1.4, duration * 0.2) * SR;
  let peak = 0;
  for (let i = 0; i < n; i++) {
    let g = 1;
    if (i < fadeIn) g *= i / fadeIn;
    if (i > n - fadeOut) g *= Math.max(0, (n - i) / fadeOut);
    mix.L[i] = Math.tanh(mix.L[i] * 0.95) * g;
    mix.R[i] = Math.tanh(mix.R[i] * 0.95) * g;
    peak = Math.max(peak, Math.abs(mix.L[i]), Math.abs(mix.R[i]));
  }
  const norm = peak > 0 ? 0.84 / peak : 1;
  const gainArg = args.gain !== undefined && args.gain !== true ? Number(args.gain) : 1;
  const targetPeak = 0.84 * gainArg;

  // ---- write 16-bit stereo WAV ----------------------------------------
  const dataBytes = n * 4;
  const buf = Buffer.alloc(44 + dataBytes);
  buf.write('RIFF', 0);
  buf.writeUInt32LE(36 + dataBytes, 4);
  buf.write('WAVE', 8);
  buf.write('fmt ', 12);
  buf.writeUInt32LE(16, 16);
  buf.writeUInt16LE(1, 20); // PCM
  buf.writeUInt16LE(2, 22); // stereo
  buf.writeUInt32LE(SR, 24);
  buf.writeUInt32LE(SR * 4, 28);
  buf.writeUInt16LE(4, 32);
  buf.writeUInt16LE(16, 34);
  buf.write('data', 36);
  buf.writeUInt32LE(dataBytes, 40);
  let off = 44;
  const scale = peak > 0 ? targetPeak / peak : 1;
  let sumSq = 0;
  for (let i = 0; i < n; i++) {
    const l = Math.max(-1, Math.min(1, mix.L[i] * scale));
    const r = Math.max(-1, Math.min(1, mix.R[i] * scale));
    buf.writeInt16LE(Math.round(l * 32767), off);
    buf.writeInt16LE(Math.round(r * 32767), off + 2);
    off += 4;
    sumSq += l * l + r * r;
  }
  fs.mkdirSync(path.dirname(path.resolve(args.out)), { recursive: true });
  fs.writeFileSync(args.out, buf);
  const rms = Math.sqrt(sumSq / (2 * n));
  console.log(
    JSON.stringify({
      ok: true,
      out: args.out,
      seconds: Number(duration.toFixed(3)),
      samples: n,
      seed: seedBase,
      progression: progIdx,
      peak: Number((Math.min(1, 0.84 * gainArg)).toFixed(3)),
      rmsDb: Number((20 * Math.log10(Math.max(1e-9, rms))).toFixed(2)),
      scenes: scenes.length,
      endcardStart: Number(endcardStart.toFixed(2)),
    })
  );
}

main();
