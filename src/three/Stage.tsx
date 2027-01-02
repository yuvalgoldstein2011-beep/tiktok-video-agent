import React, { useMemo } from 'react';
import { useFrame, useThree } from '@react-three/fiber';
import * as THREE from 'three';
import { useVideoConfig } from 'remotion';
import type { Appearance, Character, Line, Scene, Timeline } from '../types';
import { clamp01, hashString, rand } from '../theme';
import { planSceneShots, shotAt } from '../shots';
import { entranceScale, shotSeed, shotSide } from './camera';
import { planShotStaging, stagedCameraAt, type Vec3 } from './staging';
import { ChibiCharacter } from './ChibiCharacter';
import { Prop } from './Props';
import { ENVIRONMENTS, envSpec } from './environments';
import { mouthAt } from '../lipsync';

export { mouthAt };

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

// --------------------------------------------------------------------------- camera
const CameraRig: React.FC<{ pos: Vec3; target: Vec3; fov: number }> = ({ pos, target, fov }) => {
  const camera = useThree((s) => s.camera) as THREE.PerspectiveCamera;
  useFrame(() => {
    if (!camera.isPerspectiveCamera) return;
    camera.position.set(pos[0], pos[1], pos[2]);
    camera.up.set(0, 1, 0);
    camera.lookAt(target[0], target[1], target[2]);
    if (Math.abs(camera.fov - fov) > 0.001) {
      camera.fov = fov;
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
  const absTime = frame / fps;
  const Env = ENVIRONMENTS[scene.environment] ?? ENVIRONMENTS.office;
  const spec = envSpec(scene.environment);

  const cast = useMemo(
    () => scene.actors.map((id) => findCharacter(timeline, id)).filter((c): c is { id: string; appearance: Appearance; name: string } => !!c),
    [timeline, scene],
  );
  const side = shotSide(scene.index, shot.index);
  // Per-shot, collision-free layout + camera solved from the real character sizes.
  const staging = useMemo(
    () =>
      planShotStaging({
        scene,
        shot,
        actors: cast.map((c) => ({ id: c.id, scale: c.appearance.scale || 1 })),
        props: scene.props,
        side,
      }),
    [scene, shot, cast, side],
  );

  const speakerLine = currentSpeakerLine(scene, frame);
  const mood = moodEmotion(scene.mood);
  const seed0 = shotSeed(scene.index, shot.index);

  // Gentle handheld drift, tiny enough to stay well inside the solved framing margins.
  const base = stagedCameraAt(staging, progress);
  const hx = 0.012 * Math.sin(absTime * 1.45 + seed0 * 1.7) + 0.006 * Math.sin(absTime * 2.9 + seed0);
  const hy = 0.009 * Math.sin(absTime * 1.9 + seed0 * 2.3);
  const camPos: Vec3 = [base.pos[0] + hx, base.pos[1] + hy, base.pos[2]];
  const camTarget: Vec3 = [base.target[0] + 0.006 * Math.sin(absTime * 1.15 + seed0), base.target[1] + 0.005 * Math.sin(absTime * 1.6 + seed0), base.target[2]];

  const featuredPos = staging.actors[staging.featured] ?? { x: 0, z: 0 };
  const actorNodes: React.ReactNode[] = [];

  staging.order.forEach((actorId) => {
    const char = findCharacter(timeline, actorId);
    const place = staging.actors[actorId];
    if (!char || !place) return;

    const found = lineForSpeaker(scene, frame, actorId);
    const active = !!found && found.active;
    const line = found?.line ?? null;
    const talking = active && frame >= (line as Line).startFrame && frame < (line as Line).endFrame;
    // Lips follow the measured envelope of this line's real audio (frame-accurate).
    const mouth = talking && line ? mouthAt(line, frame, fps) : 0;
    const emotion = line ? line.emotion : mood;
    const action = line ? line.action : 'idle';
    const actionProgress = line ? clamp01((frame - line.startFrame) / Math.max(1, line.endFrame - line.startFrame)) : 0;

    const sceneIndex = Math.max(0, scene.actors.indexOf(actorId));
    const seed = hashString(actorId) + sceneIndex * 3.7;
    // Listeners pop a little whenever somebody else speaks or on beats.
    const reacting = !talking && speakerLine && speakerLine.speaker !== actorId;
    const reaction = talking
      ? 0.35 + 0.25 * Math.max(0, Math.sin(absTime * 2.4 + seed))
      : reacting
        ? 0.22 + 0.2 * Math.max(0, Math.sin(absTime * 2.1 + seed * 1.3))
        : 0.08 + 0.08 * Math.max(0, Math.sin(absTime * 1.3 + seed));

    const pop = entranceScale(localFrame, sceneIndex * 1.5);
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
        position={[place.x, 0, place.z]}
        rotationY={place.rotationY}
        reaction={reaction}
        castShadow
      />,
    );
  });

  return (
    <>
      <Env t={absTime} />
      <CameraRig pos={camPos} target={camTarget} fov={base.fov} />
      {/* soft focus key light so the hero always reads against the set */}
      <pointLight position={[featuredPos.x + 0.6, 2.9, featuredPos.z + 1.9]} intensity={9} distance={6} decay={2} color="#FFF0D2" />
      {actorNodes}
      {staging.props.map((p, i) => (
        <group key={`${p.name}-${i}`} position={[p.x, 0, p.z]} rotation={[0, p.rotation, 0]} scale={[p.scale, p.scale, p.scale]}>
          <Prop name={p.name} time={absTime} seed={scene.index * 1.7 + i * 2.3} />
        </group>
      ))}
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
