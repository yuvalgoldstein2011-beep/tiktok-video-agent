import { useCurrentFrame, useVideoConfig } from 'remotion';
import type { Scene, Timeline } from './types';

/** Shared palette for the chibi_absurd_pov look: saturated candy colours, warm light, deep shadows. */
export const PALETTE = {
  ink: '#0B0A14',
  cream: '#FFF4DC',
  gold: '#FFD60A',
  orange: '#FF6B1A',
  coral: '#FF5C7A',
  burgundy: '#7A1230',
  royal: '#2B47D6',
  navy: '#1A237E',
  teal: '#12B5A5',
  mint: '#7CF2D4',
  sky: '#54B8FF',
  plum: '#3A1C55',
  pink: '#FF8FCB',
  yellow: '#FFC93C',
  wood: '#B5652A',
  woodDark: '#6D3A1A',
  stone: '#C9B8A6',
  leaf: '#2FBF6B',
};

export const FONT_CAPTION = '"Montserrat", "Baloo 2", "Arial Black", sans-serif';
export const FONT_DISPLAY = '"Baloo 2", "Montserrat", "Arial Rounded MT Bold", sans-serif';

/** Lighten (amount > 0, toward white) or darken (amount < 0, toward black) a #RRGGBB hex colour. */
export function shade(hex: string, amount: number): string {
  const clean = /^#[0-9a-fA-F]{6}$/.test(hex) ? hex.slice(1) : '888888';
  const num = parseInt(clean, 16);
  let r = (num >> 16) & 255;
  let g = (num >> 8) & 255;
  let b = num & 255;
  if (amount >= 0) {
    r = Math.round(r + (255 - r) * amount);
    g = Math.round(g + (255 - g) * amount);
    b = Math.round(b + (255 - b) * amount);
  } else {
    const k = 1 + amount;
    r = Math.round(r * k);
    g = Math.round(g * k);
    b = Math.round(b * k);
  }
  return `#${((1 << 24) + (r << 16) + (g << 8) + b).toString(16).slice(1)}`;
}

/** Deterministic pseudo-random in [0, 1) from an integer seed. */
export function rand(seed: number): number {
  const x = Math.sin(seed * 127.1 + 311.7) * 43758.5453123;
  return x - Math.floor(x);
}

/** Deterministic hash for strings (seeds per-character motion). */
export function hashString(value: string): number {
  let h = 2166136261;
  for (let i = 0; i < value.length; i++) {
    h ^= value.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return Math.abs(h % 100000) / 1000;
}

export function clamp01(v: number): number {
  return Math.max(0, Math.min(1, v));
}

export function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

/** Smooth ease used for pops and camera pushes. */
export function easeOutCubic(t: number): number {
  const x = clamp01(t);
  return 1 - Math.pow(1 - x, 3);
}

export function easeInOut(t: number): number {
  const x = clamp01(t);
  return x < 0.5 ? 2 * x * x : 1 - Math.pow(-2 * x + 2, 2) / 2;
}

/** Scene that contains the given absolute frame (or null when in the end card). */
export function findScene(timeline: Timeline, frame: number): Scene | null {
  if (frame >= timeline.endCard.startFrame) return null;
  for (const scene of timeline.scenes) {
    if (frame >= scene.startFrame && frame < scene.endFrame) return scene;
  }
  return timeline.scenes[timeline.scenes.length - 1] ?? null;
}

export function useFrameTime(): { frame: number; fps: number } {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return { frame, fps };
}
