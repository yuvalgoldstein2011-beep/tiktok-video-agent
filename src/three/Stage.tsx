import React, { useMemo } from 'react';
import { useFrame, useThree } from '@react-three/fiber';
import * as THREE from 'three';
import { useVideoConfig } from 'remotion';
import type { Appearance, Character, Line, Scene, Timeline } from '../types';
import { clamp01, hashString, rand } from '../theme';
import { planSceneShots, shotAt } from '../shots';
import { computeCamera, entranceScale, shotSeed, shotSide } from './camera';
import { ChibiCharacter } from './ChibiCharacter';
import { Prop } from './Props';
import { ENVIRONMENTS, envSpec } from './environments';

type Slot = { x: number; z: number };

const ACTOR_SLOTS: Slot[] = [
  { x: 0, z: 0.25 }, // hero slot
  { x: 1.08, z: -0.35 }, // right
  { x: -1.08, z: -0.35 }, // left
  { x: 0, z: -1.45 }, // back
];

const FALLBACK_APPEARANCE: Appearance = {
  skin: '#8D5524',
  shirt: '#FF6B1A',
  pants: '#3B4A6B',
  hair: '#231A2B',
  accent: '#FFFFFF',
  eyeShadow: '#6B4F6B',
  outfit: 'hoodie',
  hairStyle: 'crop',
  glasses: false,
  gender: 'neutral',
  scale: 1,
};

const KNOWN_EMOTIONS = new Set([
  'neutral',
  'deadpan',
  'happy',
  'excited',
  'shocked',
  'angry',
  'scared',
  'sad',
  'smug',
  'confused',
  'disgusted',
  'crying',
]);

const MOOD_MAP: Record<string, string> = {
  tense: 'scared',
  dramatic: 'shocked',
  mysterious: 'smug',
  suspicious: 'confused',
  warm: 'happy',
  triumphant: 'excited',
  chaotic: 'excited',
  absurd: 'confused',
  calm: 'neutral',
  epic: 'excited',
  sweet: 'happy',
  serious: 'deadpan',
  playful: 'happy',
  awkward: 'confused',
  hopeful: 'happy',
  ominous: 'scared',
};

function moodEmotion(mood: string | undefined): string {
  const m = (mood || 'neutral').toLowerCase();
  if (KNOWN_EMOTIONS.has(m)) return m;
  return MOOD_MAP[m] ?? 'neutral';
}

/** Determine each actor's floor slot: focus gets the hero slot, companions fan out. */
export function placeActors(scene: Scene): Record<string, { slot: Slot; isFocus: boolean; index: number }> {
  const focusId = scene.actors.includes(scene.focus) ? scene.focus : scene.actors[0];
  const companions = scene.actors.filter((a) => a !== focusId).slice(0, 3);
  const order: number[] =
    companions.length <= 1
      ? [scene.index % 2 === 0 ? 1 : 2]
      : companions.length === 2
        ? [1, 2]
        : [1, 2, 3];
  const out: Record<string, { slot: Slot; isFocus: boolean; index: number }> = {};
  scene.actors.forEach((id, i) => {
    if (id === focusId) {
      out[id] = { slot: ACTOR_SLOTS[0], isFocus: true, index: 0 };
    } else {
      const ci = companions.indexOf(id);
      const slotIdx = ci >= 0 ? order[ci] ?? 3 : 3;
      out[id] = { slot: ACTOR_SLOTS[slotIdx], isFocus: false, index: i };
    }
  });
  return out;
}

/** Mouth opening 0..1 from the word timings of a line (syllable-like oscillation). */
export function mouthAt(line: Line, t: number): number {
  const words = line.words;
  if (!words.length) return 0;
  let w = words.find((x) => t >= x.start - 0.02 && t <= x.end + 0.03);
  if (!w) return 0;
  const span = Math.max(0.07, w.end - w.start);
  const u = clamp01((t - (w.start - 0.02)) / (span + 0.05));
  const letters = w.text.replace(/[^a-zA-Z']/g, '').length;
  const syllables = Math.max(1, Math.round(letters / 2.4));
  const env = Math.pow(Math.sin(Math.PI * u), 0.65);
  const osc = 0.55 + 0.45 * Math.abs(Math.sin(Math.PI * (u * syllables * 0.9 + 0.15)));
  return clamp01(env * osc);
}

function lineForSpeaker(scene: Scene, frame: number, speaker: string): { line: Line; active: boolean } | null {
  let best: Line | null = null;
  for (const line of scene.lines) {
    if (line.speaker !== speaker) continue;
    if (frame >= line.startFrame - 2 && frame <= line.endFrame + 14) {
      if (!best || line.startFrame > best.startFrame) best = line;
    }
  }
  if (!best) return null;
  return { line: best, active: frame >= best.startFrame && frame < best.endFrame };
}

/** Any line currently being spoken (used for listener reactions). */
function currentSpeakerLine(scene: Scene, frame: number): Line | null {
  for (const line of scene.lines) {
    if (frame >= line.startFrame && frame < line.endFrame) return line;
  }
  return null;
}

function findCharacter(timeline: Timeline, id: string): { id: string; appearance: Appearance; name: string } | null {
  const c: Character | undefined = timeline.characters.find((x) => x.id === id);
  if (!c) return null;
  return { id: c.id, appearance: c.appearance ?? FALLBACK_APPEARANCE, name: c.name };
}

const PROP_ANCHORS: [number, number][] = [
  [1.48, 0.72],
  [-1.52, 0.58],
  [0.92, -0.72],
];

// --------------------------------------------------------------------------- camera
const CameraRig: React.FC<{ shot: string; ctx: Parameters<typeof computeCamera>[1] }> = ({ shot, ctx }) => {
  const camera = useThree((s) => s.camera) as THREE.PerspectiveCamera;
  const pose = computeCamera(shot, ctx);
  useFrame(() => {
    if (!camera.isPerspectiveCamera) return;
    camera.position.set(pose.pos[0], pose.pos[1], pose.pos[2]);
    camera.up.set(0, 1, 0);
    camera.lookAt(pose.target[0], pose.target[1], pose.target[2]);
    camera.rotateZ(pose.roll);
    if (Math.abs(camera.fov - pose.fov) > 0.001) {
      camera.fov = pose.fov;
      camera.updateProjectionMatrix();
    }
  });
  return null;
};

// --------------------------------------------------------------------------- atmosphere
const Motes: React.FC<{ time: number; seed: number; color?: string }> = ({ time, seed, color = '#FFF1C4' }) => {
  const motes = useMemo(
    () =>
      Array.from({ length: 20 }).map((_, i) => ({
        x: -3.4 + rand(seed + i * 3.1) * 6.8,
        y0: rand(seed + i * 7.7) * 4.2,
        z: -2.6 + rand(seed + i * 5.3) * 5.2,
        r: 0.018 + rand(seed + i * 11.3) * 0.03,
        speed: 0.06 + rand(seed + i * 13.7) * 0.12,
        phase: rand(seed + i * 17.1) * 6.28,
        drift: 0.15 + rand(seed + i * 19.3) * 0.25,
      })),
    [seed],
  );
  return (
    <group>
      {motes.map((m, i) => {
        const y = ((m.y0 + time * m.speed) % 4.4) + 0.15;
        const x = m.x + Math.sin(time * m.drift + m.phase) * 0.35;
        const tw = 0.35 + 0.35 * (0.5 + 0.5 * Math.sin(time * 1.7 + m.phase * 2));
        return (
          <mesh key={i} position={[x, y, m.z]}>
            <sphereGeometry args={[m.r, 6, 5]} />
            <meshBasicMaterial color={color} transparent opacity={tw} depthWrite={false} />
          </mesh>
        );
      })}
    </group>
  );
};

// --------------------------------------------------------------------------- scene
const SceneStage: React.FC<{ timeline: Timeline; scene: Scene; frame: number }> = ({ timeline, scene, frame }) => {
  const { fps } = useVideoConfig();
  const shots = useMemo(() => planSceneShots(scene), [scene]);
  const { shot, localFrame, progress } = shotAt(shots, frame);
  const localTime = localFrame / fps;
  const absTime = frame / fps;
  const Env = ENVIRONMENTS[scene.environment] ?? ENVIRONMENTS.office;
  const spec = envSpec(scene.environment);

  const placement = useMemo(() => placeActors(scene), [scene]);
  const focusPlacement = placement[scene.focus] ?? Object.values(placement)[0];
  const focusPos = focusPlacement ? focusPlacement.slot : ACTOR_SLOTS[0];

  const speakerLine = currentSpeakerLine(scene, frame);
  const mood = moodEmotion(scene.mood);

  // Relative companion positions for camera framing.
  const otherPositions: [number, number][] = [];
  const actorNodes: React.ReactNode[] = [];

  scene.actors.forEach((actorId, i) => {
    const char = findCharacter(timeline, actorId);
    const place = placement[actorId];
    if (!char || !place) return;
    const { slot, isFocus } = place;
    if (!isFocus) otherPositions.push([slot.x, slot.z]);

    const found = lineForSpeaker(scene, frame, actorId);
    const active = !!found && found.active;
    const line = found?.line ?? null;
    const talking = active && frame >= (line as Line).startFrame && frame < (line as Line).endFrame;
    const tSec = frame / fps;
    const mouth = talking && line ? mouthAt(line, tSec) : 0;
    const emotion = line ? line.emotion : mood;
    const action = line ? line.action : 'idle';
    const actionProgress = line ? clamp01((frame - line.startFrame) / Math.max(1, line.endFrame - line.startFrame)) : 0;

    const seed = hashString(actorId) + i * 3.7;
    // Face the focus character a little; the focus faces the camera with a slight turn.
    let rotY: number;
    if (isFocus) {
      rotY = 0.2 * clamp01(Math.abs(otherPositions[0]?.[0] ?? 0)) * Math.sign(otherPositions[0]?.[0] ?? 0);
    } else {
      const dx = focusPos.x - slot.x;
      const dz = focusPos.z - slot.z;
      rotY = 0.55 * Math.atan2(dx, dz) + 0.06 * Math.sin(absTime * 0.9 + seed);
    }
    // Listeners pop a little whenever somebody else speaks or on beats.
    const reacting = !talking && speakerLine && speakerLine.speaker !== actorId;
    const reaction = talking
      ? 0.35 + 0.25 * Math.max(0, Math.sin(tSec * 2.4 + seed))
      : reacting
        ? 0.22 + 0.2 * Math.max(0, Math.sin(tSec * 2.1 + seed * 1.3))
        : 0.08 + 0.08 * Math.max(0, Math.sin(tSec * 1.3 + seed));

    const pop = entranceScale(localFrame, i * 1.5);
    actorNodes.push(
      <ChibiCharacter
        key={actorId}
        appearance={{ ...char.appearance, scale: (char.appearance.scale || 1) * pop }}
        seed={seed}
        emotion={emotion}
        action={action}
        actionProgress={actionProgress}
        talking={talking}
        mouthOpen={mouth}
        time={absTime}
        frame={frame}
        position={[slot.x, 0, slot.z]}
        rotationY={rotY}
        reaction={reaction}
        castShadow
      />,
    );
  });

  return (
    <>
      <Env t={absTime} />
      <CameraRig
        shot={shot.type}
        ctx={{
          focus: [focusPos.x, focusPos.z],
          focusScale: findCharacter(timeline, scene.focus)?.appearance?.scale || 1,
          others: otherPositions,
          progress,
          localTime,
          seed: shotSeed(scene.index, shot.index),
          side: shotSide(scene.index, shot.index),
          localFrame,
        }}
      />
      {/* soft focus key light so the hero always reads against the set */}
      <pointLight position={[focusPos.x + 0.6, 2.9, focusPos.z + 1.9]} intensity={9} distance={6} decay={2} color="#FFF0D2" />
      {actorNodes}
      {scene.props.slice(0, 3).map((name, i) => {
        const anchor = PROP_ANCHORS[i];
        const big = name === 'golden_biscuit' || name === 'cake' ? 1.05 : name === 'biscuit_tin' ? 0.9 : 1;
        const x = focusPos.x + anchor[0];
        const z = focusPos.z + anchor[1];
        return (
          <group key={`${name}-${i}`} position={[x, 0, z]} rotation={[0, i === 0 ? -0.35 : i === 1 ? 0.4 : 0.1, 0]} scale={[big, big, big]}>
            <Prop name={name} time={absTime} seed={scene.index * 1.7 + i * 2.3} />
          </group>
        );
      })}
      <Motes time={absTime} seed={scene.index * 3.1 + 2} color={spec.accent === '#FFC83D' ? '#FFE9A8' : '#FFF3D0'} />
      {/* gentle coloured bounce from the environment accent to tie the cast into the set */}
      <pointLight position={[-2.8, 2.2, 2.8]} intensity={5} distance={8} decay={2} color={spec.accent} />
    </>
  );
};

export const Stage: React.FC<{ timeline: Timeline; frame: number }> = ({ timeline, frame }) => {
  if (frame >= timeline.endCard.startFrame) return null;
  let scene: Scene | null = null;
  for (const s of timeline.scenes) {
    if (frame >= s.startFrame && frame < s.endFrame) {
      scene = s;
      break;
    }
  }
  if (!scene) scene = timeline.scenes[timeline.scenes.length - 1] ?? null;
  if (!scene) return null;
  return <SceneStage key={scene.id} timeline={timeline} scene={scene} frame={frame} />;
};
