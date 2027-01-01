import React from 'react';
import { PALETTE, rand, shade } from '../theme';

export type PropProps = { name: string; time: number; seed?: number };

const M = ({ color, rough = 0.55, metal = 0.05, emissive, ei = 0 }: { color: string; rough?: number; metal?: number; emissive?: string; ei?: number }) => (
  <meshStandardMaterial color={color} roughness={rough} metalness={metal} emissive={emissive ?? '#000000'} emissiveIntensity={ei} />
);

function Biscuit({ r = 0.24, time, glow = false, seed = 0 }: { r?: number; time: number; glow?: boolean; seed?: number }) {
  return (
    <group rotation={[0.18, time * 1.4 + seed, 0.12 * Math.sin(time * 1.3 + seed)]}>
      <mesh castShadow>
        <cylinderGeometry args={[r, r, r * 0.34, 26]} />
        <M color={glow ? '#F2B33D' : '#D99A4E'} rough={0.6} emissive={glow ? '#FFB020' : undefined} ei={glow ? 0.35 : 0} />
      </mesh>
      {/* scalloped rim */}
      {Array.from({ length: 12 }).map((_, i) => {
        const a = (i / 12) * Math.PI * 2;
        return (
          <mesh key={i} position={[Math.cos(a) * r * 0.98, 0, Math.sin(a) * r * 0.98]}>
            <sphereGeometry args={[r * 0.14, 8, 6]} />
            <M color={glow ? '#F7C25A' : '#E3AA62'} rough={0.6} />
          </mesh>
        );
      })}
      {/* jam window */}
      <mesh position={[0, r * 0.171, 0]} rotation={[-Math.PI / 2, 0, 0]}>
        <circleGeometry args={[r * 0.52, 18]} />
        <M color={glow ? '#FF3D6E' : '#D6204E'} rough={0.25} emissive={glow ? '#FF2D64' : undefined} ei={glow ? 0.5 : 0} />
      </mesh>
      <mesh position={[0, -r * 0.171, 0]} rotation={[Math.PI / 2, 0, 0]}>
        <circleGeometry args={[r * 0.52, 18]} />
        <M color="#D6204E" rough={0.3} />
      </mesh>
      {Array.from({ length: 8 }).map((_, i) => {
        const a = (i / 8) * Math.PI * 2 + 0.3;
        return (
          <mesh key={i} position={[Math.cos(a) * r * 0.2, r * 0.18, Math.sin(a) * r * 0.2]} rotation={[Math.PI / 2, 0, a]}>
            <boxGeometry args={[r * 0.28, 0.012, r * 0.05]} />
            <M color={glow ? '#FFF0B8' : '#F6DFAE'} rough={0.5} />
          </mesh>
        );
      })}
    </group>
  );
}

export const Prop: React.FC<PropProps> = ({ name, time, seed = 0 }) => {
  switch (name) {
    case 'golden_biscuit':
      return (
        <group>
          <mesh position={[0, 0.11, 0]} castShadow receiveShadow>
            <cylinderGeometry args={[0.52, 0.58, 0.2, 26]} />
            <M color="#B3183F" rough={0.6} />
          </mesh>
          <mesh position={[0, 0.22, 0]}>
            <torusGeometry args={[0.5, 0.055, 10, 30]} />
            <M color="#FFC83D" rough={0.3} metal={0.65} />
          </mesh>
          <group position={[0, 0.82 + 0.07 * Math.sin(time * 2.2), 0]}>
            <Biscuit r={0.3} time={time} glow seed={seed} />
          </group>
          <pointLight position={[0, 0.9, 0.35]} color="#FFC94A" intensity={2.2} distance={3.2} decay={2} />
          {/* sparkles */}
          {[0, 1, 2, 3, 4].map((i) => {
            const a = time * 1.1 + i * 1.257 + seed;
            const r = 0.5 + 0.12 * Math.sin(time * 2 + i);
            return (
              <mesh key={i} position={[Math.cos(a) * r, 0.75 + 0.3 * Math.sin(a * 1.7 + i), Math.sin(a) * r]}>
                <octahedronGeometry args={[0.055, 0]} />
                <M color="#FFE680" rough={0.2} emissive="#FFD23F" ei={1.2} />
              </mesh>
            );
          })}
          <mesh rotation={[-Math.PI / 2, 0, time * 0.4]}>
            <ringGeometry args={[0.62, 0.72, 32]} />
            <meshBasicMaterial color="#FFD45A" transparent opacity={0.45 + 0.2 * Math.sin(time * 3)} />
          </mesh>
        </group>
      );
    case 'biscuit_tin':
      return (
        <group>
          <mesh position={[0, 0.3, 0]} castShadow receiveShadow>
            <cylinderGeometry args={[0.34, 0.34, 0.56, 26]} />
            <M color="#D7263D" rough={0.35} metal={0.3} />
          </mesh>
          <mesh position={[0, 0.6, 0]} castShadow>
            <cylinderGeometry args={[0.37, 0.37, 0.1, 26]} />
            <M color="#F4C542" rough={0.3} metal={0.45} />
          </mesh>
          <mesh position={[0, 0.69, 0]}>
            <sphereGeometry args={[0.075, 12, 10]} />
            <M color="#F4C542" rough={0.25} metal={0.5} />
          </mesh>
          <mesh position={[0, 0.3, 0.335]} rotation={[0, 0, 0]}>
            <circleGeometry args={[0.22, 24]} />
            <M color="#FFF1D0" rough={0.5} />
          </mesh>
          <group position={[0, 0.3, 0.345]}>
            <Biscuit r={0.13} time={0.6} seed={seed} />
          </group>
        </group>
      );
    case 'cake':
      return (
        <group>
          <mesh position={[0, 0.06, 0]} castShadow receiveShadow>
            <cylinderGeometry args={[0.46, 0.48, 0.1, 24]} />
            <M color="#F5F1EA" rough={0.4} />
          </mesh>
          <mesh position={[0, 0.28, 0]} castShadow>
            <cylinderGeometry args={[0.36, 0.38, 0.36, 26]} />
            <M color="#FFB3C7" rough={0.55} />
          </mesh>
          <mesh position={[0, 0.475, 0]}>
            <cylinderGeometry args={[0.38, 0.38, 0.07, 26]} />
            <M color="#FFF6EA" rough={0.45} />
          </mesh>
          <mesh position={[0, 0.66, 0]} castShadow>
            <cylinderGeometry args={[0.24, 0.26, 0.3, 24]} />
            <M color="#9B5DE5" rough={0.55} />
          </mesh>
          <mesh position={[0, 0.83, 0]}>
            <cylinderGeometry args={[0.26, 0.26, 0.06, 24]} />
            <M color="#FFF6EA" rough={0.45} />
          </mesh>
          {Array.from({ length: 7 }).map((_, i) => {
            const a = (i / 7) * Math.PI * 2 + seed;
            return (
              <mesh key={i} position={[Math.cos(a) * 0.32, 0.52, Math.sin(a) * 0.32]}>
                <sphereGeometry args={[0.055, 10, 8]} />
                <M color="#E63946" rough={0.3} />
              </mesh>
            );
          })}
          <mesh position={[0, 0.95, 0]}>
            <sphereGeometry args={[0.085, 12, 10]} />
            <M color="#E63946" rough={0.3} />
          </mesh>
          <mesh position={[0.02, 1.06, 0]} rotation={[0.3, 0, 0.2]}>
            <cylinderGeometry args={[0.012, 0.016, 0.14, 6]} />
            <M color="#3B6E2A" rough={0.6} />
          </mesh>
        </group>
      );
    case 'trophy':
      return (
        <group>
          <mesh position={[0, 0.07, 0]} castShadow>
            <cylinderGeometry args={[0.26, 0.3, 0.14, 20]} />
            <M color="#3B2415" rough={0.5} />
          </mesh>
          <mesh position={[0, 0.24, 0]}>
            <cylinderGeometry args={[0.06, 0.09, 0.22, 14]} />
            <M color="#FFC93C" rough={0.25} metal={0.85} />
          </mesh>
          <mesh position={[0, 0.56, 0]} castShadow>
            <cylinderGeometry args={[0.3, 0.14, 0.42, 22]} />
            <M color="#FFD24A" rough={0.22} metal={0.85} />
          </mesh>
          {[-1, 1].map((s) => (
            <mesh key={s} position={[s * 0.31, 0.58, 0]} rotation={[0, 0, Math.PI / 2]}>
              <torusGeometry args={[0.12, 0.035, 8, 18]} />
              <M color="#FFD24A" rough={0.22} metal={0.85} />
            </mesh>
          ))}
          <mesh position={[0, 0.8, 0]} rotation={[time * 0.8, 0, 0]}>
            <octahedronGeometry args={[0.11, 0]} />
            <M color="#FFF2B0" rough={0.2} metal={0.6} emissive="#FFD24A" ei={0.3} />
          </mesh>
        </group>
      );
    case 'suitcase':
      return (
        <group>
          <mesh position={[0, 0.3, 0]} castShadow receiveShadow>
            <boxGeometry args={[0.72, 0.5, 0.3]} />
            <M color="#1F8A8A" rough={0.5} />
          </mesh>
          {[-1, 1].map((s) => (
            <mesh key={s} position={[s * 0.2, 0.3, 0.155]}>
              <boxGeometry args={[0.05, 0.52, 0.02]} />
              <M color="#0E5E5E" rough={0.5} />
            </mesh>
          ))}
          <mesh position={[0, 0.6, 0]} rotation={[0, 0, Math.PI / 2]}>
            <torusGeometry args={[0.12, 0.03, 8, 16, Math.PI]} />
            <M color="#2B2030" rough={0.4} />
          </mesh>
          <mesh position={[0.24, 0.42, 0.16]}>
            <boxGeometry args={[0.13, 0.06, 0.02]} />
            <M color="#FFD24A" rough={0.3} metal={0.6} />
          </mesh>
        </group>
      );
    case 'shopping_cart':
      return (
        <group>
          {[-1, 1].map((s) => (
            <mesh key={s} position={[s * 0.26, 0.5, 0.28]} rotation={[0, 0, Math.PI / 2]}>
              <cylinderGeometry args={[0.022, 0.022, 0.36, 8]} />
              <M color="#D9DEE8" rough={0.3} metal={0.7} />
            </mesh>
          ))}
          <mesh position={[0, 0.28, 0]} castShadow>
            <boxGeometry args={[0.56, 0.42, 0.78]} />
            <M color="#2F6FDF" rough={0.4} metal={0.35} />
          </mesh>
          {[0, 1, 2].map((i) => (
            <mesh key={i} position={[0, 0.08 + i * 0.0, -0.3 + i * 0.3]}>
              <boxGeometry args={[0.58, 0.03, 0.04]} />
              <M color="#E8EEF8" rough={0.4} metal={0.4} />
            </mesh>
          ))}
          {[-1, 1].map((s) =>
            [-0.28, 0.28].map((z) => (
              <mesh key={`${s}-${z}`} position={[s * 0.24, 0.09, z]} rotation={[Math.PI / 2, 0, 0]}>
                <cylinderGeometry args={[0.09, 0.09, 0.06, 14]} />
                <M color="#1D1B26" rough={0.6} />
              </mesh>
            ))
          )}
          {/* goodies poking out */}
          <mesh position={[-0.1, 0.6, 0.05]} rotation={[0.2, 0.3, 0.1]}>
            <boxGeometry args={[0.26, 0.3, 0.2]} />
            <M color="#FFC93C" rough={0.55} />
          </mesh>
          <mesh position={[0.14, 0.56, -0.1]} rotation={[-0.1, 0.5, -0.15]}>
            <boxGeometry args={[0.2, 0.26, 0.18]} />
            <M color="#FF5C7A" rough={0.55} />
          </mesh>
          <mesh position={[0.02, 0.66, 0.14]} rotation={[0.3, 0, 0.4]}>
            <capsuleGeometry args={[0.06, 0.26, 6, 10]} />
            <M color="#42C66B" rough={0.5} />
          </mesh>
        </group>
      );
    case 'flask':
      return (
        <group>
          <mesh position={[0, 0.26, 0]} castShadow>
            <cylinderGeometry args={[0.07, 0.3, 0.46, 20]} />
            <meshStandardMaterial color="#CFF6FF" roughness={0.08} metalness={0.1} transparent opacity={0.6} />
          </mesh>
          <mesh position={[0, 0.2, 0]}>
            <cylinderGeometry args={[0.055, 0.24, 0.3, 20]} />
            <M color="#39E6A0" rough={0.2} emissive="#1FE08F" ei={0.7} />
          </mesh>
          <mesh position={[0, 0.52, 0]}>
            <cylinderGeometry args={[0.085, 0.085, 0.14, 16]} />
            <meshStandardMaterial color="#CFF6FF" roughness={0.1} transparent opacity={0.55} />
          </mesh>
          {[0, 1, 2, 3].map((i) => {
            const p = (time * 0.6 + i * 0.27 + seed) % 1;
            return (
              <mesh key={i} position={[Math.sin(i * 2.1 + time) * 0.08, 0.08 + p * 0.36, Math.cos(i * 1.7) * 0.08]}>
                <sphereGeometry args={[0.035 + 0.02 * (i % 2), 8, 6]} />
                <meshBasicMaterial color="#D6FFF1" transparent opacity={0.85} />
              </mesh>
            );
          })}
          <pointLight position={[0, 0.3, 0.25]} color="#3CF0B0" intensity={1.2} distance={2.2} decay={2} />
        </group>
      );
    case 'robot':
      return (
        <group position={[0, 0.03 * Math.abs(Math.sin(time * 5)), 0]}>
          {[-1, 1].map((s) => (
            <mesh key={s} position={[s * 0.15, 0.07, 0.02]} castShadow>
              <sphereGeometry args={[0.1, 12, 8]} />
              <M color="#5A6B8C" rough={0.4} metal={0.5} />
            </mesh>
          ))}
          <mesh position={[0, 0.36, 0]} castShadow>
            <boxGeometry args={[0.44, 0.48, 0.32]} />
            <M color="#AFC3E3" rough={0.3} metal={0.55} />
          </mesh>
          <mesh position={[0, 0.38, 0.165]}>
            <boxGeometry args={[0.24, 0.16, 0.02]} />
            <M color="#22304A" rough={0.3} />
          </mesh>
          {[-1, 1].map((s) => (
            <mesh key={s} position={[s * 0.07, 0.4, 0.18]}>
              <sphereGeometry args={[0.035, 8, 6]} />
              <meshStandardMaterial color="#5CF2FF" emissive="#5CF2FF" emissiveIntensity={1.25 + 0.6 * Math.sin(time * 9 + s)} />
            </mesh>
          ))}
          {[-1, 1].map((s) => (
            <mesh key={s} position={[s * 0.29, 0.38, 0]} rotation={[0, 0, s * 0.5 * Math.sin(time * 4 + seed)]}>
              <capsuleGeometry args={[0.055, 0.22, 6, 10]} />
              <M color="#8EA3C6" rough={0.35} metal={0.5} />
            </mesh>
          ))}
          <mesh position={[0, 0.72, 0]} castShadow>
            <boxGeometry args={[0.38, 0.28, 0.3]} />
            <M color="#C6D6F0" rough={0.3} metal={0.5} />
          </mesh>
          {[-1, 1].map((s) => (
            <mesh key={s} position={[s * 0.09, 0.74, 0.155]}>
              <sphereGeometry args={[0.055, 10, 8]} />
              <meshStandardMaterial color="#5CF2FF" emissive="#5CF2FF" emissiveIntensity={1.4 + 0.5 * Math.sin(time * 7)} />
            </mesh>
          ))}
          <mesh position={[0, 0.8, 0.155]}>
            <boxGeometry args={[0.16, 0.03, 0.02]} />
            <M color="#FF5C7A" rough={0.4} emissive="#FF5C7A" ei={0.4 + 0.3 * Math.sin(time * 11)} />
          </mesh>
          <mesh position={[0, 0.92, 0]}>
            <cylinderGeometry args={[0.015, 0.015, 0.14, 6]} />
            <M color="#5A6B8C" rough={0.4} metal={0.5} />
          </mesh>
          <mesh position={[0, 1.0, 0]}>
            <sphereGeometry args={[0.055, 10, 8]} />
            <meshStandardMaterial color="#FFD24A" emissive="#FFB020" emissiveIntensity={0.8 + 0.8 * Math.sin(time * 6)} />
          </mesh>
        </group>
      );
    case 'guitar':
      return (
        <group position={[0, 0.06, 0]} rotation={[0.15, 0.3, -0.5]}>
          <mesh position={[0, 0.35, 0]} castShadow>
            <sphereGeometry args={[0.24, 18, 12]} />
            <M color="#E0662A" rough={0.35} />
          </mesh>
          <mesh position={[0, 0.62, 0.01]} scale={[0.82, 1, 0.9]} castShadow>
            <sphereGeometry args={[0.19, 18, 12]} />
            <M color="#E0662A" rough={0.35} />
          </mesh>
          <mesh position={[0, 0.5, 0.215]}>
            <circleGeometry args={[0.075, 18]} />
            <M color="#2A1508" rough={0.6} />
          </mesh>
          <mesh position={[0, 0.95, 0.045]} castShadow>
            <boxGeometry args={[0.07, 0.62, 0.045]} />
            <M color="#5A3418" rough={0.5} />
          </mesh>
          <mesh position={[0, 1.3, 0.045]}>
            <boxGeometry args={[0.12, 0.16, 0.05]} />
            <M color="#2A1508" rough={0.5} />
          </mesh>
          <mesh position={[0, 0.39, 0.235]}>
            <boxGeometry args={[0.18, 0.045, 0.03]} />
            <M color="#2A1508" rough={0.5} />
          </mesh>
          {[-0.03, -0.01, 0.01, 0.03].map((x, i) => (
            <mesh key={i} position={[x, 0.86, 0.075]}>
              <cylinderGeometry args={[0.006, 0.006, 0.95, 4]} />
              <meshStandardMaterial color="#F4EFE2" metalness={0.6} roughness={0.3} />
            </mesh>
          ))}
        </group>
      );
    case 'umbrella':
      return (
        <group rotation={[0.12, 0, 0.28 + 0.05 * Math.sin(time * 1.6)]}>
          <mesh position={[0, 0.62, 0]} castShadow>
            <coneGeometry args={[0.58, 0.36, 12, 1, true]} />
            <meshStandardMaterial color="#FF4D6D" roughness={0.5} side={2} />
          </mesh>
          <mesh position={[0, 0.45, 0]}>
            <cylinderGeometry args={[0.58, 0.58, 0.06, 12, 1, true]} />
            <meshStandardMaterial color="#FF8FA3" roughness={0.5} side={2} />
          </mesh>
          <mesh position={[0, 0.55, 0]}>
            <cylinderGeometry args={[0.02, 0.02, 1.1, 8]} />
            <M color="#F2E6C9" rough={0.4} />
          </mesh>
          <mesh position={[0.08, 0.03, 0]} rotation={[0, 0, Math.PI / 2]}>
            <torusGeometry args={[0.09, 0.025, 8, 14, Math.PI]} />
            <M color="#7A4A21" rough={0.5} />
          </mesh>
        </group>
      );
    case 'pizza':
      return (
        <group>
          <mesh position={[0, 0.06, 0]} rotation={[-Math.PI / 2, 0, 0]} castShadow receiveShadow>
            <cylinderGeometry args={[0.46, 0.46, 0.07, 26]} />
            <M color="#E9B45C" rough={0.7} />
          </mesh>
          <mesh position={[0, 0.1, 0]} rotation={[-Math.PI / 2, 0, 0]}>
            <cylinderGeometry args={[0.4, 0.4, 0.04, 26]} />
            <M color="#FFD24A" rough={0.6} />
          </mesh>
          {Array.from({ length: 8 }).map((_, i) => {
            const a = (i / 8) * Math.PI * 2 + 0.2;
            return (
              <mesh key={i} position={[Math.cos(a) * 0.24, 0.135, Math.sin(a) * 0.24]} rotation={[-Math.PI / 2, 0, a]}>
                <cylinderGeometry args={[0.07, 0.07, 0.025, 12]} />
                <M color="#D62839" rough={0.4} />
              </mesh>
            );
          })}
          {[0.3, 2.4, 4.5].map((a, i) => (
            <mesh key={i} position={[Math.cos(a) * 0.14, 0.135, Math.sin(a) * 0.14]} rotation={[0, a, 0]} scale={[1, 1, 1.5]}>
              <sphereGeometry args={[0.045, 8, 6]} />
              <M color="#2E7D32" rough={0.5} />
            </mesh>
          ))}
        </group>
      );
    case 'duck':
      return (
        <group position={[0, 0.08 * Math.sin(time * 2.4 + seed), 0]} rotation={[0, 0.35 * Math.sin(time * 0.9 + seed), 0.06 * Math.sin(time * 2.4)]}>
          <mesh position={[0, 0.4, 0]} scale={[1, 0.82, 1.25]} castShadow>
            <sphereGeometry args={[0.42, 22, 16]} />
            <M color="#FFD21F" rough={0.35} />
          </mesh>
          <mesh position={[0, 0.78, 0.24]} castShadow>
            <sphereGeometry args={[0.26, 20, 14]} />
            <M color="#FFD21F" rough={0.35} />
          </mesh>
          <mesh position={[0, 0.74, 0.49]} rotation={[Math.PI / 2, 0, 0]} scale={[1.25, 1, 0.55]}>
            <sphereGeometry args={[0.11, 14, 10]} />
            <M color="#FF7A1A" rough={0.4} />
          </mesh>
          {[-1, 1].map((s) => (
            <mesh key={s} position={[s * 0.11, 0.86, 0.42]}>
              <sphereGeometry args={[0.038, 10, 8]} />
              <M color="#1B1220" rough={0.2} />
            </mesh>
          ))}
          <mesh position={[0, 0.48, -0.46]} rotation={[-0.7, 0, 0]} scale={[0.7, 1.2, 0.5]}>
            <sphereGeometry args={[0.2, 14, 10]} />
            <M color="#FFC400" rough={0.4} />
          </mesh>
        </group>
      );
    case 'balloon': {
      const cols = ['#FF4D6D', '#42B7FF', '#FFD23F', '#7C5CFF', '#3CE0A0'];
      return (
        <group>
          {cols.map((c, i) => {
            const x = (i - 2) * 0.2 + 0.05 * Math.sin(time * 1.4 + i);
            const y = 1.05 + 0.22 * Math.cos(i * 0.9) + 0.05 * Math.sin(time * 2 + i);
            const z = -0.08 * Math.abs(i - 2);
            return (
              <group key={i}>
                <mesh position={[x, y, z]} scale={[1, 1.2, 1]} castShadow>
                  <sphereGeometry args={[0.16, 16, 12]} />
                  <M color={c} rough={0.2} />
                </mesh>
                <mesh position={[x, y - 0.21, z]}>
                  <coneGeometry args={[0.035, 0.06, 8]} />
                  <M color={c} rough={0.3} />
                </mesh>
                <mesh position={[x * 0.6, y * 0.5, z]} rotation={[0, 0, -x * 0.5]}>
                  <cylinderGeometry args={[0.006, 0.006, y * 1.0, 4]} />
                  <meshStandardMaterial color="#F5EFE0" roughness={0.6} />
                </mesh>
              </group>
            );
          })}
        </group>
      );
    }
    case 'briefcase':
      return (
        <group>
          <mesh position={[0, 0.28, 0]} castShadow receiveShadow>
            <boxGeometry args={[0.74, 0.46, 0.2]} />
            <M color="#7A4A21" rough={0.5} />
          </mesh>
          <mesh position={[0, 0.53, 0]}>
            <boxGeometry args={[0.26, 0.06, 0.06]} />
            <M color="#4A2A10" rough={0.5} />
          </mesh>
          <mesh position={[0, 0.38, 0.105]}>
            <boxGeometry args={[0.1, 0.06, 0.02]} />
            <M color="#FFD24A" rough={0.3} metal={0.7} />
          </mesh>
          <mesh position={[0, 0.29, 0.105]}>
            <boxGeometry args={[0.75, 0.025, 0.02]} />
            <M color="#4A2A10" rough={0.5} />
          </mesh>
        </group>
      );
    case 'donut':
      return (
        <group rotation={[0.5, 0, 0.15 * Math.sin(time * 2 + seed)]} position={[0, 0.5 + 0.03 * Math.sin(time * 2.4), 0]}>
          <mesh castShadow>
            <torusGeometry args={[0.24, 0.13, 14, 26]} />
            <M color="#E2A45A" rough={0.6} />
          </mesh>
          <mesh position={[0, 0.045, 0]}>
            <torusGeometry args={[0.24, 0.125, 14, 26, Math.PI * 1.55]} />
            <M color="#FF7EB6" rough={0.4} />
          </mesh>
          {Array.from({ length: 10 }).map((_, i) => {
            const a = (i / 10) * Math.PI * 2;
            return (
              <mesh key={i} position={[Math.cos(a) * 0.25, 0.155, Math.sin(a) * 0.25]} rotation={[0, -a, 0]} scale={[1.6, 0.5, 0.5]}>
                <sphereGeometry args={[0.03, 8, 6]} />
                <M color={['#FFE066', '#FFFFFF', '#5CE1E6', '#B6FF6B'][i % 4]} rough={0.4} />
              </mesh>
            );
          })}
        </group>
      );
    case 'crown':
      return (
        <group position={[0, 0.5 + 0.04 * Math.sin(time * 2.2), 0]} rotation={[0, time * 0.9, 0.05 * Math.sin(time * 1.8)]}>
          <mesh castShadow>
            <cylinderGeometry args={[0.27, 0.25, 0.22, 20, 1, true]} />
            <meshStandardMaterial color="#FFD24A" roughness={0.22} metalness={0.85} side={2} />
          </mesh>
          {Array.from({ length: 8 }).map((_, i) => {
            const a = (i / 8) * Math.PI * 2;
            return (
              <mesh key={i} position={[Math.cos(a) * 0.25, 0.16, Math.sin(a) * 0.25]}>
                <coneGeometry args={[0.065, 0.2, 8]} />
                <M color="#FFD24A" rough={0.2} metal={0.85} />
              </mesh>
            );
          })}
          {[0, 2, 4, 6].map((i) => {
            const a = (i / 8) * Math.PI * 2;
            return (
              <mesh key={i} position={[Math.cos(a) * 0.27, 0.02, Math.sin(a) * 0.27]}>
                <sphereGeometry args={[0.04, 10, 8]} />
                <M color={i === 0 ? '#FF3D6E' : '#3DA5FF'} rough={0.15} emissive={i === 0 ? '#FF3D6E' : '#3DA5FF'} ei={0.4} />
              </mesh>
            );
          })}
        </group>
      );
    case 'megaphone':
      return (
        <group rotation={[0, 0, 0.25]} position={[0, 0.05, 0]}>
          <mesh position={[0, 0.45, 0.1]} rotation={[Math.PI / 2, 0, 0]} castShadow>
            <cylinderGeometry args={[0.3, 0.12, 0.46, 22, 1, true]} />
            <meshStandardMaterial color="#FF3D6E" roughness={0.4} side={2} />
          </mesh>
          <mesh position={[0, 0.45, 0.33]}>
            <torusGeometry args={[0.3, 0.035, 8, 24]} />
            <M color="#FFF1D0" rough={0.4} />
          </mesh>
          <mesh position={[0, 0.45, -0.15]} rotation={[Math.PI / 2, 0, 0]}>
            <cylinderGeometry args={[0.13, 0.13, 0.12, 18]} />
            <M color="#2B2030" rough={0.5} />
          </mesh>
          <mesh position={[0, 0.26, -0.14]}>
            <boxGeometry args={[0.07, 0.24, 0.1]} />
            <M color="#FFD24A" rough={0.4} />
          </mesh>
        </group>
      );
    case 'book':
      return (
        <group rotation={[0, -0.2, 0]}>
          <mesh position={[0, 0.07, 0]} castShadow receiveShadow>
            <boxGeometry args={[0.52, 0.11, 0.68]} />
            <M color="#7A1230" rough={0.55} />
          </mesh>
          <mesh position={[0.02, 0.085, 0]}>
            <boxGeometry args={[0.46, 0.1, 0.62]} />
            <M color="#FFF4DC" rough={0.7} />
          </mesh>
          <mesh position={[-0.255, 0.07, 0]}>
            <boxGeometry args={[0.03, 0.12, 0.68]} />
            <M color="#5C0C22" rough={0.55} />
          </mesh>
          <mesh position={[0, 0.2, 0]} rotation={[0, 0, 0.9]}>
            <boxGeometry args={[0.3, 0.1, 0.68]} />
            <M color="#7A1230" rough={0.55} />
          </mesh>
        </group>
      );
    case 'teapot':
      return (
        <group>
          <mesh position={[0, 0.3, 0]} scale={[1, 0.9, 1]} castShadow>
            <sphereGeometry args={[0.28, 22, 16]} />
            <M color="#3DA5FF" rough={0.25} />
          </mesh>
          <mesh position={[0, 0.52, 0]}>
            <torusGeometry args={[0.13, 0.03, 8, 18]} />
            <M color="#FFD24A" rough={0.3} metal={0.5} />
          </mesh>
          <mesh position={[0, 0.6, 0]}>
            <sphereGeometry args={[0.055, 10, 8]} />
            <M color="#FFD24A" rough={0.3} metal={0.5} />
          </mesh>
          <mesh position={[0.32, 0.36, 0]} rotation={[0, 0, -0.9]}>
            <coneGeometry args={[0.07, 0.3, 12]} />
            <M color="#3DA5FF" rough={0.25} />
          </mesh>
          <mesh position={[-0.3, 0.32, 0]} rotation={[0, 0, Math.PI / 2]}>
            <torusGeometry args={[0.14, 0.035, 8, 18, Math.PI * 1.2]} />
            <M color="#3DA5FF" rough={0.25} />
          </mesh>
          {/* steam */}
          {[0, 1, 2].map((i) => {
            const p = (time * 0.35 + i * 0.33) % 1;
            return (
              <mesh key={i} position={[0.42 + 0.05 * Math.sin(time * 3 + i), 0.48 + p * 0.5, 0]}>
                <sphereGeometry args={[0.04 + p * 0.06, 8, 6]} />
                <meshBasicMaterial color="#FFFFFF" transparent opacity={0.5 * (1 - p)} />
              </mesh>
            );
          })}
          <mesh position={[0, 0.07, 0]}>
            <cylinderGeometry args={[0.2, 0.22, 0.12, 18]} />
            <M color="#1F5FAE" rough={0.35} />
          </mesh>
        </group>
      );
    default:
      return null;
  }
};

/** Deterministic little prop cluster placed near the focus character. */
export const SceneProps: React.FC<{ names: string[]; offset?: [number, number, number]; time: number; seed?: number; scale?: number }> = ({
  names,
  offset = [1.05, 0, 0.45],
  time,
  seed = 0,
  scale = 1,
}) => {
  const list = names.filter((n) => n && n !== 'none').slice(0, 3);
  if (!list.length) return null;
  const anchors: [number, number, number][] = [
    [offset[0], offset[1], offset[2]],
    [offset[0] - 2.1, offset[1], offset[2] - 0.25],
    [offset[0] + 0.25, offset[1], offset[2] - 0.85],
  ];
  return (
    <>
      {list.map((n, i) => {
        const big = n === 'shopping_cart' || n === 'suitcase' || n === 'cake' ? 0.82 : 1;
        const s = (scale * big * (i === 2 ? 0.8 : 1)) / (list.length > 1 && i === 0 ? 1.0 : 1.0);
        return (
          <group key={`${n}-${i}`} position={anchors[i]} scale={[s, s, s]} rotation={[0, i === 1 ? 0.55 : i === 2 ? -0.2 : -0.3, 0]}>
            <Prop name={n} time={time} seed={seed + i * 1.7} />
          </group>
        );
      })}
    </>
  );
};

export const PROP_COLORS = { gold: PALETTE.gold, shade };
