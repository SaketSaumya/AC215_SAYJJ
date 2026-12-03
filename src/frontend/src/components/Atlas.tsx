// The ATLAS mascot, redrawn from the team's sketch: a figure in a SAYJJ top, kneeling on a rock and holding up a globe
// of servers, containers and clouds. It shows how a campaign is going and reacts to the person using the app:
// - status: idle (calm), running (straining, packets flow across the globe), healthy (smiles, cheers once),
//   warning (sweats, the globe cracks), failure (the crack sparks, the globe wobbles)
// - strain (0–1): how heavy the load is; overrides the status's default
// - eyeOffset / eyeIntensity: look towards a point and brighten as the cursor comes near
// - eyesClosed: eyes squeezed shut (the sign-in form uses it while a password is revealed)
// - beams: traffic lines coming in from both sides (the live run)
// - interactive: hover to get a smile, click to spin the globe
// Small sizes (xs, sm) draw only the globe mark, which stays legible at 16 px.
import { useEffect, useId, useRef, useState, type CSSProperties, type ReactElement } from 'react';
import { useTheme } from '../context/ThemeContext';
import type { HealthStatus } from '../lib/campaign';
import './atlas.css';

export type AtlasSize = 'xs' | 'sm' | 'md' | 'lg' | 'xl' | 'hero';

const WIDTH: Record<AtlasSize, number> = { xs: 18, sm: 28, md: 64, lg: 120, xl: 180, hero: 260 };

const STATUS_VAR: Record<HealthStatus, string> = {
  idle: 'var(--atlas-text-muted)',
  healthy: 'var(--atlas-ok)',
  warning: 'var(--atlas-warn)',
  failure: 'var(--atlas-bad)',
  running: 'var(--atlas-ok)',
};

const DEFAULT_STRAIN: Record<HealthStatus, number> = { idle: 0, healthy: 0.1, running: 0.55, warning: 0.8, failure: 1 };

const STATUS_WORD: Record<HealthStatus, string> = {
  idle: 'resting',
  healthy: 'holding steady',
  running: 'carrying the load',
  warning: 'struggling',
  failure: 'overloaded',
};

export interface AtlasProps {
  status?: HealthStatus;
  size?: AtlasSize;
  pulse?: boolean;
  strain?: number;
  beams?: boolean;
  eyeOffset?: { x: number; y: number };
  eyeIntensity?: number;
  eyesClosed?: boolean;
  interactive?: boolean;
  className?: string;
  style?: CSSProperties;
  title?: string;
}

export function Atlas({ size = 'md', ...props }: AtlasProps) {
  return size === 'xs' || size === 'sm' ? <AtlasMark size={size} {...props} /> : <AtlasFigure size={size} {...props} />;
}

type Mood = 'calm' | 'happy' | 'strain' | 'worried' | 'shocked';

function useCheer(status: HealthStatus) {
  // One short cheer whenever the status turns healthy (a sign-in, a passing run)
  const previous = useRef(status);
  const [cheering, setCheering] = useState(false);
  useEffect(() => {
    if (status === 'healthy' && previous.current !== 'healthy') {
      setCheering(true);
      const id = setTimeout(() => setCheering(false), 1100);
      previous.current = status;
      return () => clearTimeout(id);
    }
    previous.current = status;
  }, [status]);
  return cheering;
}

function AtlasFigure({
  status = 'idle', size = 'md', pulse = false, strain, beams = false, eyeOffset, eyeIntensity = 0, eyesClosed = false,
  interactive = false, className = '', style, title,
}: AtlasProps) {
  const uid = useId().replace(/:/g, '');
  const { reducedMotion } = useTheme();
  const [hover, setHover] = useState(false);
  const [spins, setSpins] = useState(0);
  const cheering = useCheer(status);
  const active = pulse || status === 'running';
  const load = Math.max(0, Math.min(1, strain ?? (active && status !== 'warning' && status !== 'failure' ? Math.max(DEFAULT_STRAIN.running, DEFAULT_STRAIN[status]) : DEFAULT_STRAIN[status])));
  const glow = Math.max(eyeIntensity, hover ? 0.8 : 0);

  const mood: Mood =
    status === 'failure' ? 'shocked'
      : status === 'warning' || load >= 0.85 ? 'worried'
        : cheering || status === 'healthy' || glow > 0.45 ? 'happy'
          : load >= 0.35 ? 'strain'
            : 'calm';
  // Cracks mean trouble, so only the status draws them; strain alone just makes the figure work harder
  const cracked = status === 'warning' || status === 'failure';
  const sparking = status === 'failure';
  const sweating = load >= 0.5 || status === 'warning';
  const trembling = load >= 0.35;
  const flow = active || beams;
  const animated = !reducedMotion;

  const w = WIDTH[size];
  const h = Math.round((w * 258) / 200);
  const look = eyeOffset ? { x: clamp(eyeOffset.x * 0.3, -1.5), y: clamp(eyeOffset.y * 0.3, -1.3) } : hover ? { x: 0, y: -1.2 } : { x: 0, y: 0 };
  const headTilt = eyeOffset ? clamp(eyeOffset.x * 0.9, -4) : 0;
  const statusColor = STATUS_VAR[status];

  const classes = [
    'atl', `atl-${size}`,
    animated && trembling ? (load >= 0.75 ? 'atl-tremble-hard' : 'atl-tremble') : '',
    animated && !trembling && !cheering ? 'atl-breathe' : '',
    animated && cheering ? 'atl-cheer' : '',
    animated && status === 'failure' ? 'atl-wobble' : '',
    animated && flow ? 'atl-flow' : '',
    interactive ? 'atl-interactive' : '',
    className,
  ].filter(Boolean).join(' ');

  const label = title ?? `ATLAS, ${STATUS_WORD[status]}`;
  const svg = (
    <svg
      width={w}
      height={h}
      viewBox="0 0 200 258"
      className={classes}
      style={{ ['--atl-status' as string]: statusColor, ['--atl-glow' as string]: String(glow), ['--atl-speed' as string]: `${(1.6 - load * 1.1).toFixed(2)}s`, flexShrink: 0, overflow: 'visible', ...style }}
      role={interactive ? undefined : 'img'}
      aria-label={interactive ? undefined : label}
      aria-hidden={interactive ? true : undefined}
    >
      <defs>
        <clipPath id={`${uid}-globe`}>
          <circle cx="100" cy="76" r="62" />
        </clipPath>
        <filter id={`${uid}-boil`} x="-10%" y="-10%" width="120%" height="120%">
          <feTurbulence type="fractalNoise" baseFrequency="0.03" numOctaves="2" seed="3">
            {animated && (flow || trembling) && (
              <animate attributeName="seed" values="3;7;11;5" dur={load >= 0.75 ? '0.36s' : '0.6s'} calcMode="discrete" repeatCount="indefinite" />
            )}
          </feTurbulence>
          <feDisplacementMap in="SourceGraphic" scale={size === 'md' ? 1.2 : 1.8} />
        </filter>
        <pattern id={`${uid}-hatch`} width="3" height="3" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <line x1="0" y1="0" x2="0" y2="3" className="atl-ink" strokeWidth="1" />
        </pattern>
      </defs>

      {beams && (
        <g className="atl-beams" aria-hidden>
          {[[-6, 40, 36, 56], [-10, 82, 36, 80], [-6, 122, 40, 104], [206, 40, 164, 56], [210, 82, 164, 80], [206, 122, 160, 104]].map(([x1, y1, x2, y2], i) => (
            <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} className="atl-beam" style={{ animationDelay: `${(i % 3) * 0.18}s` }} />
          ))}
        </g>
      )}

      <g filter={`url(#${uid}-boil)`}>
        {/* Rock and grass */}
        <g className="atl-rock">
          <path d="M44 254 C42 245 50 238 62 236 C77 233 92 236 106 235 C123 233 141 234 151 240 C158 244 158 250 156 254 Z" className="atl-ink atl-paper" strokeWidth="2.4" strokeLinejoin="round" />
          <path d="M70 242 L76 247 L74 252 M118 240 L112 246 L117 251 M136 243 L141 249 M92 246 L98 251" className="atl-ink" strokeWidth="1.2" fill="none" strokeLinecap="round" />
          <path d="M36 254 L40 247 M40 254 L44 249 M160 254 L163 248 M164 254 L168 249" className="atl-ink" strokeWidth="1.3" strokeLinecap="round" />
          <line x1="30" y1="254.5" x2="172" y2="254.5" className="atl-ink" strokeWidth="1.2" strokeLinecap="round" opacity="0.5" />
        </g>

        {/* The figure */}
        <g className="atl-body">
          {/* legs: kneeling on the left, foot planted on the right (outlined limbs: ink, then paper inside) */}
          <Limb d="M91 219 L80 236 L61 237" />
          <Limb d="M109 219 L126 222 L130 238" />
          <path d="M55 233 C55 238 60 240 66 239 L66 235 Z" className="atl-ink atl-fill-ink" strokeWidth="1" />
          <path d="M127 236 L139 237 C141 240 138 242 133 242 L127 241 Z" className="atl-ink atl-fill-ink" strokeWidth="1" />
          {/* shorts */}
          <path d="M86 209 Q100 212 114 209 L117 221 L103 222 L100 216 L97 222 L83 221 Z" className="atl-ink" fill={`url(#${uid}-hatch)`} strokeWidth="2" strokeLinejoin="round" />
          {/* tank top */}
          <path d="M89 183 Q100 188 111 183 L114 209 Q100 212 86 209 Z" className="atl-ink atl-paper" strokeWidth="2.2" strokeLinejoin="round" />
          <path d="M92 183 L93 188 M108 183 L107 188" className="atl-ink" strokeWidth="1.2" strokeLinecap="round" />
          <text x="100" y="202" textAnchor="middle" className="atl-ink-text">SAYJJ</text>
          {/* arms, up to the globe */}
          <g className="atl-arms">
            <Limb d="M90 185 L76 160 L65 131" />
            <Limb d="M110 185 L124 160 L135 131" />
            <ellipse cx="64" cy="129" rx="5" ry="4" transform="rotate(-30 64 129)" className="atl-ink atl-paper" strokeWidth="2" />
            <ellipse cx="136" cy="129" rx="5" ry="4" transform="rotate(30 136 129)" className="atl-ink atl-paper" strokeWidth="2" />
            {trembling && (
              <g className="atl-effort" strokeLinecap="round">
                <path d="M62 152 q-3 3 0 6 M58 150 q-3 4 0 8" className="atl-ink" strokeWidth="1.3" fill="none" />
                <path d="M138 152 q3 3 0 6 M142 150 q3 4 0 8" className="atl-ink" strokeWidth="1.3" fill="none" />
              </g>
            )}
          </g>
          {/* head */}
          <g className="atl-head">
          <g style={{ transform: `rotate(${headTilt}deg)`, transformOrigin: '100px 180px', transition: 'transform 0.2s ease-out' }}>
            <path d="M87 158 C77 157 69 167 72 179 C74 187 68 192 61 194 C70 197 80 192 82 184 C84 176 86 169 91 164" className="atl-ink atl-fill-ink" strokeWidth="2" strokeLinejoin="round" />
            <circle cx="100" cy="166" r="14.5" className="atl-ink atl-paper" strokeWidth="2.3" />
            <path d="M86.5 163 C88 153 96 150.5 103 151 C110 151.5 114 156 114.5 161 C108 157 98 156.5 86.5 163 Z" className="atl-ink atl-fill-ink" strokeWidth="1" />
                        {glow > 0.2 && mood !== 'shocked' && (
              <g className="atl-blush" style={{ opacity: Math.min(1, glow) * 0.7 }}>
                <ellipse cx="91" cy="171" rx="2.6" ry="1.4" />
                <ellipse cx="109" cy="171" rx="2.6" ry="1.4" />
              </g>
            )}
            <Face mood={mood} look={look} closed={eyesClosed} blink={animated && !eyesClosed} />
            {sweating && (
              <g className={animated ? 'atl-sweat' : ''}>
                <path d="M116 157 c-2 3 -2 5 0 5.5 c2 -0.5 2 -2.5 0 -5.5 Z" className="atl-ink atl-water" strokeWidth="0.9" />
                <path d="M83 168 c-1.6 2.4 -1.6 4 0 4.4 c1.6 -0.4 1.6 -2 0 -4.4 Z" className="atl-ink atl-water" strokeWidth="0.9" style={{ animationDelay: '0.45s' }} />
              </g>
            )}
          </g>
          </g>
        </g>

        {/* The globe */}
        <g className="atl-globe">
          <circle cx="100" cy="76" r="64" className="atl-ink atl-paper" strokeWidth="2.6" />
          <g clipPath={`url(#${uid}-globe)`}>
            <g className={spins ? 'atl-spin' : ''} key={spins} style={{ transformOrigin: '100px 76px' }}>
              <Continents />
              <Network glow={glow} />
            </g>
          </g>
          {cracked && (
            <g className="atl-crack">
              <path d="M165.5 66 L155 71 L160 75 L149 82 L155 85 L145 93 L152.5 84.5 L147.5 81.5 L157 76.5 L152.5 72.5 L164.5 69.5 Z" className="atl-ink atl-fill-ink" strokeWidth="1.2" strokeLinejoin="round" />
              <path d="M155 85 L158 90 M149 82 L144 80 M160 75 L163 78" className="atl-ink" strokeWidth="1.3" fill="none" strokeLinecap="round" />
              {sparking && (
                <g className="atl-spark" strokeLinecap="round">
                  <path d="M170 62 L178 56 M171 71 L181 71 M169 80 L177 86" className="atl-ink-status" strokeWidth="2" fill="none" />
                  <path d="M184 40 L183 54" className="atl-ink" strokeWidth="2.6" strokeLinecap="round" />
                  <circle cx="182.6" cy="59" r="1.5" className="atl-fill-ink" />
                </g>
              )}
            </g>
          )}
          {cheering && (
            <g className="atl-sparkles" aria-hidden>
              <Sparkle x={36} y={22} />
              <Sparkle x={168} y={30} delay={0.12} />
              <Sparkle x={176} y={108} delay={0.24} />
              <Sparkle x={26} y={100} delay={0.18} />
            </g>
          )}
        </g>
      </g>
    </svg>
  );

  if (!interactive) return svg;
  return (
    <button
      type="button"
      className="atl-button"
      aria-label="Spin the ATLAS globe"
      title="Spin the globe"
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      onFocus={() => setHover(true)}
      onBlur={() => setHover(false)}
      onClick={() => setSpins(n => n + 1)}
    >
      {svg}
    </button>
  );
}

function clamp(v: number, limit: number) {
  const m = Math.abs(limit);
  return Math.max(-m, Math.min(m, v));
}

function Limb({ d }: { d: string }) {
  return (
    <>
      <path d={d} className="atl-ink" strokeWidth="6.4" fill="none" strokeLinecap="round" strokeLinejoin="round" />
      <path d={d} className="atl-paper-stroke" strokeWidth="2.6" fill="none" strokeLinecap="round" strokeLinejoin="round" />
    </>
  );
}

function Face({ mood, look, closed, blink }: { mood: Mood; look: { x: number; y: number }; closed: boolean; blink: boolean }) {
  const brows: Record<Mood, string> = {
    calm: 'M91 159.5 Q94 158 97 159.5 M103 159.5 Q106 158 109 159.5',
    happy: 'M91 159 Q94 156.5 97 158.5 M103 158.5 Q106 156.5 109 159',
    strain: 'M91 158 L97 160.6 M103 160.6 L109 158',
    worried: 'M91 160.5 L97 158 M103 158 L109 160.5',
    shocked: 'M91 157.5 Q94 155.5 97 157.5 M103 157.5 Q106 155.5 109 157.5',
  };
  const mouths: Record<Mood, ReactElement> = {
    calm: <path d="M96 173 Q100 175 104 173" className="atl-ink" strokeWidth="1.5" fill="none" strokeLinecap="round" />,
    happy: <path d="M94.5 171.5 Q100 178.5 105.5 171.5 Q100 174 94.5 171.5 Z" className="atl-ink atl-fill-ink" strokeWidth="1.3" strokeLinejoin="round" />,
    strain: (
      <g>
        <rect x="95" y="171.6" width="10" height="3.4" rx="1" className="atl-ink atl-paper" strokeWidth="1.3" />
        <path d="M97.5 171.6 v3.4 M100 171.6 v3.4 M102.5 171.6 v3.4" className="atl-ink" strokeWidth="0.8" />
      </g>
    ),
    worried: <path d="M95 174.5 Q97.5 172 100 174.5 Q102.5 177 105 174.5" className="atl-ink" strokeWidth="1.5" fill="none" strokeLinecap="round" />,
    shocked: <ellipse cx="100" cy="174" rx="2.4" ry="3" className="atl-ink atl-fill-ink" strokeWidth="1" />,
  };
  return (
    <g>
      <path d={brows[mood]} className="atl-ink" strokeWidth="1.5" fill="none" strokeLinecap="round" />
      {closed ? (
        <path d="M92 166.5 L95 163.5 L98 166.5 M102 166.5 L105 163.5 L108 166.5" className="atl-ink" strokeWidth="1.6" fill="none" strokeLinecap="round" strokeLinejoin="round" />
      ) : (
        <g className={blink ? 'atl-blink' : ''} style={{ transformOrigin: '100px 165px' }}>
          <g style={{ transform: `translate(${look.x}px, ${look.y}px)`, transition: 'transform 0.12s ease-out' }}>
            {mood === 'strain' ? (
              <path d="M92.5 164 L96.5 165.5 L92.5 167 M107.5 164 L103.5 165.5 L107.5 167" className="atl-ink" strokeWidth="1.5" fill="none" strokeLinecap="round" strokeLinejoin="round" />
            ) : (
              <>
                <ellipse cx="95" cy="165.2" rx={mood === 'shocked' ? 2.3 : 1.7} ry={mood === 'shocked' ? 2.6 : 2.1} className="atl-fill-ink" />
                <ellipse cx="105" cy="165.2" rx={mood === 'shocked' ? 2.3 : 1.7} ry={mood === 'shocked' ? 2.6 : 2.1} className="atl-fill-ink" />
                <circle cx="95.6" cy="164.4" r="0.55" className="atl-fill-paper" />
                <circle cx="105.6" cy="164.4" r="0.55" className="atl-fill-paper" />
              </>
            )}
          </g>
        </g>
      )}
      {mouths[mood]}
    </g>
  );
}

function Continents() {
  return (
    <g className="atl-ink" strokeWidth="1.3" fill="none" strokeLinejoin="round" strokeLinecap="round">
      {/* North America and Central America, Greenland, South America */}
      <path d="M38 48 L44 38 L52 34 L60 30 L70 29 L78 31 L84 30 L88 34 L84 38 L86 42 L80 44 L78 50 L72 52 L70 58 L64 60 L60 66 L56 64 L54 58 L48 56 L44 52 Z" />
      <path d="M60 66 L63 69 L66 72" />
      <path d="M86 24 L92 21 L98 23 L96 28 L90 30 Z" />
      <path d="M66 72 L72 70 L78 72 L84 77 L83 84 L79 90 L76 98 L72 106 L70 114 L67 110 L66 100 L64 92 L62 84 L63 77 Z" />
      {/* Europe, Africa, Asia with India, Australia */}
      <path d="M108 36 L112 31 L118 30 L121 33 L126 32 L128 36 L124 39 L120 42 L114 43 L110 41 Z" />
      <path d="M108 50 L114 47 L122 48 L128 50 L133 54 L136 60 L134 68 L130 76 L126 84 L122 92 L119 94 L117 88 L115 80 L112 72 L110 66 L106 60 L106 54 Z" />
      <path d="M128 31 L134 26 L142 24 L150 26 L158 30 L162 36 L160 42 L156 46 L150 48 L146 54 L140 52 L136 48 L132 44 L128 40 Z" />
      <path d="M140 52 L144 58 L142 62 L139 57" />
      <path d="M140 96 L148 93 L155 96 L156 102 L150 106 L143 105 L140 101 Z" />
      {/* a few latitude ticks */}
      <path d="M40 76 Q100 86 160 76" strokeDasharray="1 5" opacity="0.5" />
    </g>
  );
}

const NODES = {
  s1: [60, 42], s2: [100, 22], s3: [131, 50], s4: [84, 100], s5: [148, 84],
  c1: [48, 80], c2: [118, 78], c3: [88, 60],
  k1: [108, 46], k2: [122, 116],
} as const;
const LINKS: [keyof typeof NODES, keyof typeof NODES][] = [
  ['s1', 'c3'], ['c3', 'k1'], ['k1', 's2'], ['k1', 's3'], ['s3', 's5'], ['c3', 's4'], ['s4', 'k2'], ['k2', 's5'],
  ['c1', 's1'], ['c1', 's4'], ['c2', 's3'], ['c2', 'k2'], ['s2', 's1'],
];

function Network({ glow }: { glow: number }) {
  return (
    <g>
      <g className="atl-links">
        {LINKS.map(([a, b]) => (
          <line key={a + b} x1={NODES[a][0]} y1={NODES[a][1]} x2={NODES[b][0]} y2={NODES[b][1]} />
        ))}
      </g>
      {(['s1', 's2', 's3', 's4', 's5'] as const).map((k, i) => <Server key={k} x={NODES[k][0]} y={NODES[k][1]} delay={i * 0.23} glow={glow} />)}
      {(['c1', 'c2', 'c3'] as const).map(k => <Cube key={k} x={NODES[k][0]} y={NODES[k][1]} />)}
      {(['k1', 'k2'] as const).map(k => <Cloud key={k} x={NODES[k][0]} y={NODES[k][1]} />)}
    </g>
  );
}

function Server({ x, y, delay, glow }: { x: number; y: number; delay: number; glow: number }) {
  return (
    <g transform={`translate(${x - 6} ${y - 8})`}>
      <rect width="12" height="16" rx="1.2" className="atl-ink atl-paper" strokeWidth="1.4" />
      <path d="M1.5 5.3 H10.5 M1.5 10.6 H10.5" className="atl-ink" strokeWidth="1" />
      {[2.7, 8, 13.3].map((ly, i) => (
        <circle key={i} cx="9" cy={ly} r={1 + glow * 0.4} className="atl-led" style={{ animationDelay: `${delay + i * 0.11}s` }} />
      ))}
      <path d="M2.3 2.7 H6 M2.3 8 H6 M2.3 13.3 H6" className="atl-ink" strokeWidth="0.9" strokeLinecap="round" />
    </g>
  );
}

function Cube({ x, y }: { x: number; y: number }) {
  return (
    <g transform={`translate(${x} ${y})`} className="atl-ink" strokeWidth="1.3" strokeLinejoin="round">
      <path d="M0 -6 L6 -3 L6 4 L0 7 L-6 4 L-6 -3 Z" className="atl-paper" />
      <path d="M-6 -3 L0 0 L6 -3 M0 0 V7" fill="none" />
    </g>
  );
}

function Cloud({ x, y }: { x: number; y: number }) {
  return (
    <path
      transform={`translate(${x - 11} ${y - 6})`}
      d="M4 12 C0 12 0 7 4 6.5 C4.5 2 10 1 12 4.5 C14 2.5 18.5 3.5 18 7 C22 7 22.5 12 18.5 12 Z"
      className="atl-ink atl-paper"
      strokeWidth="1.3"
      strokeLinejoin="round"
    />
  );
}

function Sparkle({ x, y, delay = 0 }: { x: number; y: number; delay?: number }) {
  return (
    <path
      d={`M${x} ${y - 6} L${x + 1.6} ${y - 1.6} L${x + 6} ${y} L${x + 1.6} ${y + 1.6} L${x} ${y + 6} L${x - 1.6} ${y + 1.6} L${x - 6} ${y} L${x - 1.6} ${y - 1.6} Z`}
      className="atl-sparkle"
      style={{ animationDelay: `${delay}s`, transformOrigin: `${x}px ${y}px` }}
    />
  );
}

// ── The globe mark: logo, favicon-sized badges and status dots ────────────────────────────────────────────────────
function AtlasMark({ status = 'idle', size = 'sm', pulse = false, className = '', style, title }: AtlasProps) {
  const { reducedMotion } = useTheme();
  const active = (pulse || status === 'running') && !reducedMotion;
  const w = WIDTH[size];
  const thin = size === 'xs';
  return (
    <svg
      width={w}
      height={w}
      viewBox="0 0 32 32"
      className={`atl-mark ${active ? 'atl-mark-active' : ''} ${className}`}
      style={{ ['--atl-status' as string]: STATUS_VAR[status], flexShrink: 0, overflow: 'visible', ...style }}
      role="img"
      aria-label={title ?? `ATLAS, ${STATUS_WORD[status]}`}
    >
      <circle cx="16" cy="15" r="12.5" className="atl-ink atl-paper" strokeWidth={thin ? 2.6 : 2.2} />
      <path d="M16 2.5 C10 7 10 23 16 27.5 C22 23 22 7 16 2.5 Z" className="atl-ink" strokeWidth={thin ? 1.6 : 1.3} fill="none" />
      <path d="M4 15 H28" className="atl-ink" strokeWidth={thin ? 1.6 : 1.3} />
      {!thin && <path d="M6 9 Q16 11.5 26 9 M6 21 Q16 18.5 26 21" className="atl-ink" strokeWidth="1" fill="none" opacity="0.7" />}
      {(status === 'failure' || status === 'warning') && <path d="M27 9 L24.5 12 L26.5 14 L24 17" className="atl-ink" strokeWidth={thin ? 1.8 : 1.4} fill="none" strokeLinejoin="round" />}
      <circle cx="16" cy="15" r={thin ? 4.2 : 3.6} className="atl-mark-dot" />
      {!thin && (
        <>
          <circle cx="9.5" cy="9.5" r="1.7" className="atl-mark-node" />
          <circle cx="22.5" cy="20.5" r="1.7" className="atl-mark-node" style={{ animationDelay: '0.3s' }} />
        </>
      )}
    </svg>
  );
}

/** PASS / WARN / FAIL / LIVE / IDLE with the globe mark. */
export function AtlasBadge({ status = 'idle' }: { status?: HealthStatus }) {
  const label =
    status === 'healthy' ? 'PASS' : status === 'warning' ? 'WARN' : status === 'failure' ? 'FAIL' : status === 'running' ? 'LIVE' : 'IDLE';
  return (
    <span className="atl-badge" style={{ ['--atl-status' as string]: STATUS_VAR[status] }}>
      <Atlas status={status} size="xs" />
      <span>{label}</span>
    </span>
  );
}
