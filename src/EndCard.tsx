import React, { useMemo } from 'react';
import { spring, useVideoConfig } from 'remotion';
import type { Timeline } from './types';
import { clamp01, rand } from './theme';

const CONFETTI_COLORS = ['#FF5C7A', '#FFD018', '#3CE0A0', '#54B8FF', '#FF8FCB', '#FF6B1A', '#FFF4DC', '#7A4DFF'];

/**
 * 2-second end card: dark stage, slow rotating aurora, falling confetti and a
 * springy "follow" call to action.
 */
export const EndCard: React.FC<{ timeline: Timeline; frame: number }> = ({ timeline, frame }) => {
  const { fps } = useVideoConfig();
  const card = timeline.endCard;
  const local = frame - card.startFrame;
  const duration = Math.max(1, card.endFrame - card.startFrame);

  const titleSpring = spring({ frame: local - 2, fps, config: { damping: 11, stiffness: 150, mass: 0.7 } });
  const ctaSpring = spring({ frame: local - 13, fps, config: { damping: 8, stiffness: 190, mass: 0.6 } });
  const pillK = clamp01(local / 6);

  const title = card.title || timeline.title;
  const titleSize = title.length > 26 ? 104 : title.length > 18 ? 122 : title.length > 12 ? 140 : 158;

  const confetti = useMemo(
    () =>
      Array.from({ length: 44 }).map((_, i) => ({
        x: rand(i * 3.7 + 11) * 1080,
        y0: rand(i * 5.9 + 3) * 2100,
        speed: 15 + rand(i * 7.3 + 5) * 20,
        drift: 40 + rand(i * 9.1) * 90,
        phase: rand(i * 11.3 + 1) * 6.28,
        rotSpeed: (rand(i * 13.7) - 0.5) * 0.5,
        w: 16 + rand(i * 17.9) * 16,
        h: 12 + rand(i * 19.1) * 22,
        color: CONFETTI_COLORS[i % CONFETTI_COLORS.length],
        round: i % 4 === 0,
      })),
    [],
  );

  const title2 = timeline.title.includes(' ') ? title : title;

  return (
    <div
      style={{
        position: 'absolute',
        inset: 0,
        overflow: 'hidden',
        background: 'linear-gradient(165deg, #2A1257 0%, #150A2B 48%, #3D0F35 100%)',
      }}
    >
      {/* rotating aurora */}
      <div
        style={{
          position: 'absolute',
          left: '50%',
          top: '40%',
          width: 1500,
          height: 1500,
          marginLeft: -750,
          marginTop: -750,
          borderRadius: '50%',
          background: 'conic-gradient(from 0deg, #FF5C7A, #FFD018, #3CE0A0, #54B8FF, #FF8FCB, #FF5C7A)',
          transform: `rotate(${local * 2.4}deg) scale(${1 + 0.04 * Math.sin(local * 0.2)})`,
          opacity: 0.24,
          filter: 'blur(26px)',
        }}
      />
      <div
        style={{
          position: 'absolute',
          left: '50%',
          top: '40%',
          width: 1000,
          height: 1000,
          marginLeft: -500,
          marginTop: -500,
          borderRadius: '50%',
          background: 'radial-gradient(circle, rgba(21,10,43,0.98) 0%, rgba(21,10,43,0.9) 42%, rgba(21,10,43,0) 72%)',
        }}
      />

      {/* confetti */}
      {confetti.map((p, i) => {
        const y = ((p.y0 + local * p.speed) % 2100) - 90;
        const x = p.x + Math.sin(local * 0.16 + p.phase) * p.drift;
        const rot = local * p.rotSpeed + p.phase;
        return (
          <div
            key={i}
            style={{
              position: 'absolute',
              left: x,
              top: y,
              width: p.w,
              height: p.h,
              borderRadius: p.round ? '50%' : 4,
              background: p.color,
              transform: `rotate(${rot}rad)`,
              opacity: 0.92,
              boxShadow: '0 2px 6px rgba(0,0,0,0.25)',
            }}
          />
        );
      })}

      <div
        style={{
          position: 'absolute',
          left: 50,
          right: 50,
          top: 0,
          bottom: 0,
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
          textAlign: 'center',
        }}
      >
        {/* tagline pill */}
        <div
          style={{
            transform: `translateY(${(1 - pillK) * 30}px) scale(${0.85 + 0.15 * pillK})`,
            opacity: pillK,
            background: '#FFD018',
            color: '#170A24',
            fontFamily: '"Montserrat", sans-serif',
            fontWeight: 900,
            fontSize: 28,
            letterSpacing: 3,
            textTransform: 'uppercase',
            padding: '14px 34px 12px 34px',
            borderRadius: 999,
            boxShadow: '0 8px 0 rgba(8,3,16,0.6)',
            marginBottom: 46,
          }}
        >
          {card.tagline}
        </div>

        {/* title */}
        <div
          style={{
            fontFamily: '"Baloo 2", "Montserrat", sans-serif',
            fontWeight: 800,
            fontSize: titleSize,
            lineHeight: 0.95,
            color: '#FFF4DC',
            WebkitTextStroke: '14px #170A24',
            paintOrder: 'stroke fill',
            textShadow: '0 12px 0 rgba(8,3,16,0.55), 0 0 60px rgba(255,208,24,0.35)',
            transform: `scale(${0.55 + 0.45 * titleSpring}) translateY(${(1 - titleSpring) * 60}px)`,
            opacity: clamp01(local / 4),
            maxWidth: 960,
          }}
        >
          {title2}
        </div>

        {/* CTA button */}
        <div
          style={{
            marginTop: 72,
            display: 'flex',
            flexDirection: 'row',
            alignItems: 'center',
            gap: 18,
            background: '#FF3D6E',
            borderRadius: 999,
            padding: '26px 54px 22px 48px',
            boxShadow: '0 14px 0 #8E1029, 0 24px 46px rgba(0,0,0,0.45)',
            transform: `scale(${ctaSpring}) translateY(${(1 - ctaSpring) * 90}px)`,
            opacity: clamp01((local - 10) / 4),
          }}
        >
          <div
            style={{
              width: 62,
              height: 62,
              borderRadius: 31,
              background: '#FFD018',
              color: '#170A24',
              fontFamily: '"Montserrat", sans-serif',
              fontWeight: 900,
              fontSize: 50,
              lineHeight: '58px',
              textAlign: 'center',
            }}
          >
            +
          </div>
          <div
            style={{
              fontFamily: '"Montserrat", sans-serif',
              fontWeight: 900,
              fontSize: 52,
              letterSpacing: 1.5,
              color: '#FFFFFF',
              WebkitTextStroke: '5px #170A24',
              paintOrder: 'stroke fill',
            }}
          >
            FOLLOW FOR MORE
          </div>
        </div>

        {/* disclaimer */}
        <div
          style={{
            position: 'absolute',
            left: 110,
            right: 110,
            bottom: 150,
            fontFamily: '"Montserrat", sans-serif',
            fontWeight: 600,
            fontSize: 26,
            lineHeight: 1.4,
            color: 'rgba(255,244,220,0.62)',
            opacity: clamp01((local - 8) / 8),
          }}
        >
          {card.disclaimer}
        </div>
      </div>

      {/* fade to ink on the final frames so looping back feels smooth */}
      <div
        style={{
          position: 'absolute',
          inset: 0,
          background: '#0B0A14',
          opacity: clamp01((local - (duration - 5)) / 5) * 0.85,
          pointerEvents: 'none',
        }}
      />
    </div>
  );
};
