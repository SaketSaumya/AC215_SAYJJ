import { useId } from 'react';

type SkullStatus = 'idle' | 'healthy' | 'warning' | 'failure' | 'running';
type SkullSize = 'xs' | 'sm' | 'md' | 'lg' | 'xl';

interface SkullProps {
  status?: SkullStatus;
  size?: SkullSize;
  pulse?: boolean;
  className?: string;
  beams?: boolean;
  eyeOffset?: { x: number; y: number };
  eyeIntensity?: number;  // 0–1: proximity glow & iris scale
  lineColor?: string;     // stroke / line-art color (default ivory)
  bgColor?: string;       // socket fill color (default near-black)
  eyesClosed?: boolean;   // render × marks instead of glow
}

const STATUS_COLOR: Record<SkullStatus, string> = {
  idle: '#B9B2A3',
  healthy: '#2FD37A',
  warning: '#F2A93B',
  failure: '#E0303F',
  running: '#2FD37A',
};

const SIZE_PX: Record<SkullSize, number> = {
  xs: 16,
  sm: 24,
  md: 48,
  lg: 96,
  xl: 160,
};

export function Skull({
  status = 'idle',
  size = 'md',
  pulse = false,
  className = '',
  beams = false,
  eyeOffset,
  eyeIntensity = 0,
  lineColor = '#F4EFE3',
  bgColor = '#0B0B0B',
  eyesClosed = false,
}: SkullProps) {
  const uid = useId().replace(/:/g, '');
  const px = SIZE_PX[size];
  const eyeColor = STATUS_COLOR[status];
  const isActive = pulse || status === 'running';

  // Proximity-driven glow/iris values
  const t = eyeIntensity;
  const blurOuter = (size === 'xl' ? 6 : 4) + t * 10;
  const blurCore  = (size === 'xl' ? 3 : 2) + t * 5;
  const haloRx = 10 + t * 8;
  const haloRy = 9  + t * 7;
  const coreRx = 6  + t * 4;
  const coreRy = 5.5 + t * 3.5;
  const coreOpacity = status === 'idle' ? 0.15 + t * 0.5 : 0.9 + t * 0.1;

  // Stroke width scales with size
  const sw      = size === 'xs' || size === 'sm' ? '2' : '1.2';
  const swThin  = size === 'xs' || size === 'sm' ? '2' : '1';
  const swFine  = size === 'xs' || size === 'sm' ? '1.5' : '0.9';

  // X mark half-span inside the socket (socket rx≈14, keep within ±9)
  const xSpan = size === 'xs' || size === 'sm' ? 5 : 9;
  const xStroke = size === 'xs' || size === 'sm' ? '2' : '1.8';

  const offset = eyeOffset
    ? `translate(${eyeOffset.x.toFixed(2)}, ${eyeOffset.y.toFixed(2)})`
    : undefined;
  const transitionStyle = eyeOffset !== undefined
    ? { transition: 'transform 0.08s ease-out' }
    : undefined;

  return (
    <svg
      width={px}
      height={px * 1.1}
      viewBox="0 0 100 110"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={`${isActive && !eyesClosed ? 'animate-skull-breathe' : ''} ${className}`}
      style={{ flexShrink: 0 }}
    >
      <defs>
        <filter id={`${uid}-glow`} x="-100%" y="-100%" width="300%" height="300%">
          <feGaussianBlur stdDeviation={blurCore.toFixed(2)} result="blur" />
          <feMerge>
            <feMergeNode in="blur" />
            <feMergeNode in="SourceGraphic" />
          </feMerge>
        </filter>
        <filter id={`${uid}-glow-outer`} x="-200%" y="-200%" width="500%" height="500%">
          <feGaussianBlur stdDeviation={blurOuter.toFixed(2)} result="blur" />
          <feMerge>
            <feMergeNode in="blur" />
            <feMergeNode in="SourceGraphic" />
          </feMerge>
        </filter>
        <radialGradient id={`${uid}-eye-left`} cx="50%" cy="50%" r="50%">
          <stop offset="0%"   stopColor={eyeColor} stopOpacity="1" />
          <stop offset="60%"  stopColor={eyeColor} stopOpacity="0.6" />
          <stop offset="100%" stopColor={eyeColor} stopOpacity="0" />
        </radialGradient>
        <radialGradient id={`${uid}-eye-right`} cx="50%" cy="50%" r="50%">
          <stop offset="0%"   stopColor={eyeColor} stopOpacity="1" />
          <stop offset="60%"  stopColor={eyeColor} stopOpacity="0.6" />
          <stop offset="100%" stopColor={eyeColor} stopOpacity="0" />
        </radialGradient>
      </defs>

      {/* Light beams from eyes */}
      {beams && isActive && !eyesClosed && (
        <g className="animate-beam-sweep">
          <line x1="35" y1="42" x2="10"  y2="110" stroke={eyeColor} strokeWidth="0.5" strokeOpacity="0.3" />
          <line x1="35" y1="42" x2="20"  y2="110" stroke={eyeColor} strokeWidth="0.5" strokeOpacity="0.2" />
          <line x1="65" y1="42" x2="90"  y2="110" stroke={eyeColor} strokeWidth="0.5" strokeOpacity="0.3" />
          <line x1="65" y1="42" x2="80"  y2="110" stroke={eyeColor} strokeWidth="0.5" strokeOpacity="0.2" />
          <line x1="50" y1="50" x2="50"  y2="110" stroke={eyeColor} strokeWidth="0.3" strokeOpacity="0.1" />
        </g>
      )}

      {/* Cranium outline */}
      <path
        d="M50 6 C28 6 12 20 12 42 C12 56 17 66 26 74 L27 78 L29 92 L71 92 L73 78 L74 74 C83 66 88 56 88 42 C88 20 72 6 50 6 Z"
        stroke={lineColor}
        strokeWidth={sw}
        strokeLinecap="round"
        strokeLinejoin="round"
        fill="none"
      />

      {/* Engraving lines — only on large sizes */}
      {(size === 'lg' || size === 'xl') && (
        <>
          <path d="M30 18 Q50 10 70 18" stroke={lineColor} strokeWidth="0.4" strokeOpacity="0.4" fill="none" />
          <path d="M22 30 Q50 22 78 30" stroke={lineColor} strokeWidth="0.3" strokeOpacity="0.3" fill="none" />
          <path d="M18 42 Q50 36 82 42" stroke={lineColor} strokeWidth="0.25" strokeOpacity="0.2" fill="none" />
          <path d="M16 54 L22 60"       stroke={lineColor} strokeWidth="0.3" strokeOpacity="0.25" />
          <path d="M14 60 L20 66"       stroke={lineColor} strokeWidth="0.3" strokeOpacity="0.25" />
          <path d="M16 66 L20 70"       stroke={lineColor} strokeWidth="0.3" strokeOpacity="0.2" />
          <path d="M84 54 L78 60"       stroke={lineColor} strokeWidth="0.3" strokeOpacity="0.25" />
          <path d="M86 60 L80 66"       stroke={lineColor} strokeWidth="0.3" strokeOpacity="0.25" />
          <path d="M84 66 L80 70"       stroke={lineColor} strokeWidth="0.3" strokeOpacity="0.2" />
          <path d="M28 14 C24 18 20 24 18 30" stroke={lineColor} strokeWidth="0.35" strokeOpacity="0.3" fill="none" />
          <path d="M72 14 C76 18 80 24 82 30" stroke={lineColor} strokeWidth="0.35" strokeOpacity="0.3" fill="none" />
        </>
      )}

      {/* Zygomatic arches */}
      <path d="M14 58 C12 62 14 68 20 72" stroke={lineColor} strokeWidth={swThin} fill="none" strokeOpacity="0.7" />
      <path d="M86 58 C88 62 86 68 80 72" stroke={lineColor} strokeWidth={swThin} fill="none" strokeOpacity="0.7" />

      {/* Eye sockets */}
      <ellipse cx="35" cy="44" rx="14" ry="13" fill={bgColor} stroke={lineColor} strokeWidth={swThin} />
      <ellipse cx="65" cy="44" rx="14" ry="13" fill={bgColor} stroke={lineColor} strokeWidth={swThin} />

      {/* ── EYES OPEN: glow ─────────────────────────────────────────────── */}
      {!eyesClosed && (
        <>
          {status !== 'idle' && (
            <>
              <ellipse cx="35" cy="44" rx={haloRx} ry={haloRy}
                fill={`url(#${uid}-eye-left)`}
                className={isActive ? 'animate-eye-pulse' : ''}
                filter={`url(#${uid}-glow-outer)`}
                transform={offset} style={transitionStyle}
              />
              <ellipse cx="65" cy="44" rx={haloRx} ry={haloRy}
                fill={`url(#${uid}-eye-right)`}
                className={isActive ? 'animate-eye-pulse' : ''}
                filter={`url(#${uid}-glow-outer)`}
                transform={offset} style={transitionStyle}
              />
            </>
          )}
          <ellipse cx="35" cy="44" rx={coreRx} ry={coreRy}
            fill={eyeColor} fillOpacity={coreOpacity}
            filter={`url(#${uid}-glow)`}
            className={isActive ? 'animate-eye-pulse' : ''}
            transform={offset} style={transitionStyle}
          />
          <ellipse cx="65" cy="44" rx={coreRx} ry={coreRy}
            fill={eyeColor} fillOpacity={coreOpacity}
            filter={`url(#${uid}-glow)`}
            className={isActive ? 'animate-eye-pulse' : ''}
            transform={offset} style={transitionStyle}
          />
        </>
      )}

      {/* ── EYES CLOSED: × marks ────────────────────────────────────────── */}
      {eyesClosed && (
        <g strokeLinecap="round">
          {/* Left × */}
          <line
            x1={35 - xSpan} y1={44 - xSpan} x2={35 + xSpan} y2={44 + xSpan}
            stroke={lineColor} strokeWidth={xStroke} strokeOpacity="0.85"
          />
          <line
            x1={35 + xSpan} y1={44 - xSpan} x2={35 - xSpan} y2={44 + xSpan}
            stroke={lineColor} strokeWidth={xStroke} strokeOpacity="0.85"
          />
          {/* Right × */}
          <line
            x1={65 - xSpan} y1={44 - xSpan} x2={65 + xSpan} y2={44 + xSpan}
            stroke={lineColor} strokeWidth={xStroke} strokeOpacity="0.85"
          />
          <line
            x1={65 + xSpan} y1={44 - xSpan} x2={65 - xSpan} y2={44 + xSpan}
            stroke={lineColor} strokeWidth={xStroke} strokeOpacity="0.85"
          />
        </g>
      )}

      {/* Nose cavity */}
      <path
        d="M50 60 L45 70 Q50 73 55 70 Z"
        stroke={lineColor}
        strokeWidth={swFine}
        fill={bgColor}
        strokeLinejoin="round"
      />

      {/* Jaw separator */}
      <line x1="29" y1="88" x2="71" y2="88" stroke={lineColor} strokeWidth={swFine} />

      {/* Teeth */}
      {[31, 40, 49, 58].map((x, i) => (
        <rect
          key={i}
          x={x} y={88}
          width={7} height={size === 'xs' ? 4 : 8}
          rx="1"
          stroke={lineColor} strokeWidth={swFine}
          fill="none"
        />
      ))}

      {/* Symmetry guide — very faint */}
      <line x1="50" y1="20" x2="50" y2="58" stroke={lineColor} strokeWidth="0.3" strokeOpacity="0.18" strokeDasharray="2 3" />
    </svg>
  );
}

/* ── Compact status badge ─────────────────────────────────────────────────── */
export function SkullBadge({ status = 'idle' }: { status?: SkullStatus }) {
  const color = STATUS_COLOR[status];
  const label =
    status === 'healthy' ? 'PASS' : status === 'warning' ? 'WARN' : status === 'failure' ? 'FAIL' : status === 'running' ? 'LIVE' : 'IDLE';

  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
      <Skull status={status} size="xs" />
      <span style={{
        fontFamily: 'JetBrains Mono, monospace',
        fontSize: 11, color,
        letterSpacing: '0.08em', fontWeight: 500,
      }}>{label}</span>
    </span>
  );
}
