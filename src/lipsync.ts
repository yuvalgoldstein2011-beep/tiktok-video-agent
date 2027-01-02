import type { Line } from './types';
import { clamp01 } from './theme';

/**
 * Mouth opening (0..1) for a frame.
 *
 * When the timeline carries a `mouth` envelope (one value per frame, measured from the exact
 * WAV that is mixed into the video's master audio) it is authoritative. Older timelines
 * without an envelope fall back to a syllable-like estimate from the word timings.
 */
export function mouthAt(line: Line, frame: number, fps = 30): number {
  const env = line.mouth;
  if (env && env.length) {
    const pos = frame - line.startFrame;
    if (pos <= 0) return pos === 0 ? clamp01(env[0] ?? 0) : 0;
    if (pos > env.length - 1) return 0;
    const i = Math.floor(pos);
    const frac = pos - i;
    const a = env[i] ?? 0;
    const b = env[Math.min(i + 1, env.length - 1)] ?? a;
    return clamp01(a + (b - a) * frac);
  }
  return mouthFromWords(line, frame / fps);
}

/** Fallback: syllable-like oscillation derived only from word start/end times. */
export function mouthFromWords(line: Line, t: number): number {
  const words = line.words;
  if (!words.length) return 0;
  const w = words.find((x) => t >= x.start - 0.02 && t <= x.end + 0.03);
  if (!w) return 0;
  const span = Math.max(0.07, w.end - w.start);
  const u = clamp01((t - (w.start - 0.02)) / (span + 0.05));
  const letters = w.text.replace(/[^a-zA-Z']/g, '').length;
  const syllables = Math.max(1, Math.round(letters / 2.4));
  const env = Math.pow(Math.sin(Math.PI * u), 0.65);
  const osc = 0.55 + 0.45 * Math.abs(Math.sin(Math.PI * (u * syllables * 0.9 + 0.15)));
  return clamp01(env * osc);
}
