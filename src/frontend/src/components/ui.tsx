// Small shared pieces from the design (labels, badges, KPI cards, empty/error states, modal).
import type { CSSProperties, ReactNode } from 'react';
import { useTheme } from '../context/ThemeContext';
import type { ApiError } from '../api/client';
import { Atlas } from './Atlas';

export const MONO = 'var(--font-mono)';
export const DISPLAY = 'var(--font-display)';
export const HAND = 'var(--font-hand)';

export function SectionLabel({ children, style }: { children: ReactNode; style?: CSSProperties }) {
  const { colors } = useTheme();
  return (
    <div
      style={{
        fontSize: 14, letterSpacing: '0.02em', color: colors.textMuted,
        fontFamily: DISPLAY, ...style,
      }}
    >
      {children}
    </div>
  );
}

export function PageHeader({ title, subtitle, right }: { title: string; subtitle?: ReactNode; right?: ReactNode }) {
  const { colors } = useTheme();
  return (
    <div className="page-header" style={{ marginBottom: 32 }}>
      <div style={{ minWidth: 0 }}>
        <h1 style={{ fontFamily: DISPLAY, fontSize: 34, fontWeight: 700, lineHeight: 1.15, color: colors.text, margin: 0 }}>
          <span className="squiggle">{title}</span>
        </h1>
        {subtitle && <p style={{ fontSize: 14, color: colors.textMuted, marginTop: 14, marginBottom: 0 }}>{subtitle}</p>}
      </div>
      {right}
    </div>
  );
}

/** Marks data that does not come from the backend yet. */
export function MockTag({ label = 'mock', title }: { label?: string; title?: string }) {
  return (
    <span className="mock-tag" title={title ?? 'Demo data: the backend does not serve this yet'}>
      {label}
    </span>
  );
}

export type Source = 'YOU' | 'AGENT' | 'DETECTED' | 'MEASURED' | 'DEFAULT';
export type Confidence = 'high' | 'medium' | 'low';

export function SourceBadge({ source }: { source: Source }) {
  const { colors } = useTheme();
  const isAmber = source === 'DEFAULT';
  const isSolid = source === 'YOU';
  return (
    <span
      style={{
        fontSize: 10, letterSpacing: '0.08em', fontFamily: MONO, textTransform: 'uppercase', padding: '2px 7px',
        borderRadius: 'var(--sketch-radius-sm)', whiteSpace: 'nowrap',
        border: `1px solid ${isAmber ? 'color-mix(in srgb, var(--atlas-warn) 45%, transparent)' : isSolid ? colors.text : source === 'MEASURED' ? colors.borderStrong : colors.border}`,
        background: isSolid ? colors.text : 'transparent',
        color: isSolid ? colors.bg : isAmber ? 'var(--atlas-warn)' : source === 'MEASURED' ? colors.text : colors.textMuted,
        fontWeight: isSolid ? 600 : 400,
      }}
    >
      {source}
    </span>
  );
}

export function ConfBar({ level }: { level: Confidence }) {
  const { colors } = useTheme();
  const fill = level === 'high' ? colors.text : level === 'medium' ? 'var(--atlas-warn)' : 'var(--atlas-bad)';
  const filled = level === 'high' ? 3 : level === 'medium' ? 2 : 1;
  return (
    <span style={{ display: 'inline-flex', gap: 2 }} title={`${level} confidence`}>
      {[0, 1, 2].map(i => (
        <span key={i} style={{ width: 6, height: 10, borderRadius: 1, background: i < filled ? fill : `color-mix(in srgb, ${fill} 15%, transparent)` }} />
      ))}
    </span>
  );
}

export function MethodBadge({ method }: { method: string }) {
  const { colors } = useTheme();
  const mc: Record<string, string> = { GET: 'var(--atlas-ok)', POST: 'var(--atlas-warn)', DELETE: 'var(--atlas-bad)' };
  const c = mc[method.toUpperCase()] || colors.textMuted;
  return (
    <span
      style={{
        fontFamily: MONO, fontSize: 10, color: c, background: `color-mix(in srgb, ${c} 10%, transparent)`, border: `1px solid color-mix(in srgb, ${c} 40%, transparent)`,
        padding: '2px 7px', borderRadius: 2, letterSpacing: '0.06em', fontWeight: 600,
      }}
    >
      {method.toUpperCase()}
    </span>
  );
}

export function KpiCard({
  label, value, unit, delta, color, source, mock,
}: {
  label: string;
  value: string;
  unit?: string;
  delta?: string | null;
  color?: string;
  source?: string;
  mock?: boolean;
}) {
  const { colors } = useTheme();
  const positive = delta?.startsWith('+');
  return (
    <div className="atlas-card" style={{ padding: '18px 20px' }}>
      <SectionLabel style={{ fontSize: 13, marginBottom: 8, display: 'flex', gap: 6, alignItems: 'center' }}>
        {label} {mock && <MockTag />}
      </SectionLabel>
      <div style={{ fontFamily: MONO, fontSize: 22, color: color || colors.text, fontWeight: 500, marginBottom: 4 }}>
        {value}
        {unit && <span style={{ fontSize: 12, color: colors.textMuted, marginLeft: 4 }}>{unit}</span>}
      </div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', minHeight: 16 }}>
        {delta ? (
          <span style={{ fontSize: 12, color: positive ? 'var(--atlas-ok)' : 'var(--atlas-bad)', fontFamily: MONO }}>
            {positive ? '▲' : '▼'} {delta.replace(/^[+-]/, '')}
          </span>
        ) : (
          <span />
        )}
        {source && <span style={{ fontSize: 10, color: colors.textMuted }}>{source}</span>}
      </div>
    </div>
  );
}

export function StatStrip({ items }: { items: { label: string; value: ReactNode; sub?: ReactNode; color?: string }[] }) {
  const { colors } = useTheme();
  return (
    <div
      style={{
        display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 1, marginBottom: 32,
        background: colors.border,
        border: `1.5px solid ${colors.borderStrong}`, borderRadius: 'var(--sketch-radius)', overflow: 'hidden', boxShadow: 'var(--sketch-shadow)',
      }}
    >
      {items.map((stat, i) => (
        <div
          key={i}
          style={{ background: colors.surface, padding: '18px 22px', minWidth: 0 }}
        >
          <SectionLabel style={{ marginBottom: 8 }}>{stat.label}</SectionLabel>
          <div style={{ fontFamily: MONO, fontSize: 22, color: stat.color || colors.text, fontWeight: 500 }}>{stat.value}</div>
          {stat.sub && <div style={{ fontSize: 11, color: colors.textMuted, marginTop: 4 }}>{stat.sub}</div>}
        </div>
      ))}
    </div>
  );
}

export function EmptyState({ title, body, action, status = 'idle' }: {
  title: string;
  body?: ReactNode;
  action?: ReactNode;
  status?: 'idle' | 'warning' | 'failure' | 'healthy';
}) {
  const { colors } = useTheme();
  return (
    <div style={{ color: colors.textMuted, fontSize: 14, padding: '40px 0', textAlign: 'center' }}>
      <Atlas status={status} size="lg" />
      <div style={{ marginTop: 14, fontFamily: DISPLAY, fontSize: 22, fontWeight: 700, color: colors.text }}>{title}</div>
      {body && <div style={{ marginTop: 8, fontSize: 13, lineHeight: 1.6, maxWidth: 520, marginInline: 'auto' }}>{body}</div>}
      {action && <div style={{ marginTop: 20 }}>{action}</div>}
    </div>
  );
}

/** Feature that exists in the design but not in the backend yet. */
export function Placeholder({ title, body }: { title: string; body: ReactNode }) {
  return <EmptyState title={title} body={<>{body} <MockTag label="placeholder" /></>} />;
}

export function ErrorNote({ error, prefix }: { error?: ApiError | null; prefix?: string }) {
  if (!error) return null;
  const text = error.offline ? 'The coordinator is not reachable.' : `${error.code}: ${error.message}`;
  return (
    <div
      className="atlas-card"
      style={{ padding: '12px 16px', borderColor: 'color-mix(in srgb, var(--atlas-bad) 35%, transparent)', color: 'var(--atlas-bad)', fontSize: 12, fontFamily: MONO, marginBottom: 16 }}
    >
      {prefix ? `${prefix}: ` : ''}
      {text}
    </div>
  );
}

export function Modal({ children, onClose, width = 480, tone }: {
  children: ReactNode;
  onClose: () => void;
  width?: number;
  tone?: 'danger';
}) {
  const { colors } = useTheme();
  return (
    <div
      style={{ position: 'fixed', inset: 0, zIndex: 400, background: 'color-mix(in srgb, var(--atlas-text) 35%, transparent)', backdropFilter: 'blur(2px)', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16 }}
      onClick={onClose}
    >
      <div
        role="dialog"
        className="atlas-card animate-fade-in"
        style={{
          width, maxWidth: '100%', padding: '28px 30px', background: colors.surface, maxHeight: '85vh', overflowY: 'auto', boxShadow: 'var(--ink-shadow)',
          borderColor: tone === 'danger' ? 'color-mix(in srgb, var(--atlas-bad) 40%, transparent)' : undefined,
        }}
        onClick={e => e.stopPropagation()}
      >
        {children}
      </div>
    </div>
  );
}

export function chartAxis(colors: { textMuted: string }) {
  return { tick: { fontFamily: 'JetBrains Mono', fontSize: 10, fill: colors.textMuted }, tickLine: false, axisLine: false };
}

export function chartTooltip(colors: { surface: string; border: string; text: string; textMuted: string }) {
  return {
    contentStyle: { background: colors.surface, border: `1.5px solid ${colors.border}`, borderRadius: 8, fontSize: 12, fontFamily: 'JetBrains Mono' },
    itemStyle: { color: colors.text },
    labelStyle: { color: colors.textMuted },
  };
}

export function Table({ columns, children }: { columns: string[]; children: ReactNode }) {
  const { colors } = useTheme();
  return (
    <div className="atlas-card" style={{ overflowX: 'auto' }}>
      <table style={{ width: '100%', borderCollapse: 'collapse' }}>
        <thead>
          <tr style={{ borderBottom: `1.5px solid ${colors.borderStrong}` }}>
            {columns.map((col, i) => (
              <th
                key={i}
                style={{
                  padding: '11px 14px', textAlign: 'left', fontSize: 14, color: colors.textMuted, fontWeight: 700,
                  fontFamily: DISPLAY, whiteSpace: 'nowrap',
                }}
              >
                {col}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export const td: CSSProperties = { padding: '11px 14px', fontSize: 12, verticalAlign: 'top' };
