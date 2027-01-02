export type Appearance = {
  skin: string;
  shirt: string;
  pants: string;
  hair: string;
  accent: string;
  eyeShadow: string;
  outfit: string;
  hairStyle: string;
  glasses: boolean;
  gender: string;
  scale: number;
};

export type Character = {
  id: string;
  name: string;
  role: string;
  description: string;
  personality: string;
  voice: string;
  voiceRate: string;
  isNarrator: boolean;
  appearance: Appearance;
};

export type Word = {
  text: string;
  start: number;
  end: number;
};

export type Line = {
  key: string;
  speaker: string;
  text: string;
  emotion: string;
  action: string;
  highlight: string[];
  start: number;
  end: number;
  startFrame: number;
  endFrame: number;
  words: Word[];
  /** Audio-derived mouth opening (0..1) per frame, relative to startFrame. */
  mouth?: number[];
};

export type Scene = {
  id: string;
  index: number;
  title: string;
  environment: string;
  description: string;
  animation: string;
  mood: string;
  actors: string[];
  focus: string;
  cameraShots: string[];
  props: string[];
  start: number;
  end: number;
  startFrame: number;
  endFrame: number;
  lines: Line[];
};

export type CaptionWord = {
  text: string;
  start: number;
  end: number;
  highlight: boolean;
};

export type Caption = {
  text: string;
  start: number;
  end: number;
  speaker: string;
  highlight: boolean;
  words: CaptionWord[];
  sceneIndex: number;
};

export type EndCard = {
  startFrame: number;
  endFrame: number;
  start: number;
  end: number;
  title: string;
  tagline: string;
  disclaimer: string;
};

export type Timeline = {
  timelineVersion: number;
  title: string;
  styleId: string;
  fps: number;
  width: number;
  height: number;
  durationInFrames: number;
  durationInSeconds: number;
  contentEndFrame: number;
  endCard: EndCard;
  audioSrc: string;
  /** Supersampling factor used for the 3D render (ThreeCanvas pixel ratio). */
  renderScale?: number;
  storySource: string;
  wordCount?: number;
  characters: Character[];
  scenes: Scene[];
  captions: Caption[];
  layout?: Record<string, number>;
};

export type RenderProps = {
  timeline: Timeline;
};
