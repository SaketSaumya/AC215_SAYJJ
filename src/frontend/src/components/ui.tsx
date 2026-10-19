// Small shared pieces from the design (labels, badges, KPI cards, empty/error states, modal).
import type { CSSProperties, ReactNode } from 'react';
import { useTheme } from '../context/ThemeContext';
import type { ApiError } from '../api/client';
import { Skull } from './Skull';

export const MONO = 'JetBrains Mono, monospace';
export const DISPLAY = 'Playfair Display, serif';

export function SectionLabel({ children, style }: { children: ReactNode; style?: CSSProperties }) {
  const { colors } = useTheme();
  return (
    <div
      style={{
        fontSize: 11, letterSpacing: '0.12em', color: colors.textMuted, textTransform: 'uppercase',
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
    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 16, marginBottom: 32 }}>
      <div style={{ minWidth: 0 }}>
        <h1
          style={{
            fontFamily: DISPLAY, fontSize: 26, fontWeight: 600, letterSpacing: '0.2em', color: colors.text,
            margin: 0, textTransform: 'uppercase',
          }}
        >
          {title}
        </h1>
        {subtitle && <p style={{ fontSize: 13, color: colors.textMuted, marginTop: 6, marginBottom: 0 }}>{subtitle}</p>}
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
        fontSize: 9, letterSpacing: '0.1em', fontFamily: DISPLAY, textTransform: 'uppercase', padding: '2px 7px',
        borderRadius: 2, whiteSpace: 'nowrap',
        border: `1px solid ${isAmber ? 'rgba(242,169,59,0.45)' : isSolid ? colors.text : source === 'MEASURED' ? colors.borderStrong : colors.border}`,
        background: isSolid ? colors.text : 'transparent',
        color: isSolid ? colors.bg : isAmber ? '#F2A93B' : source === 'MEASURED' ? colors.text : colors.textMuted,
        fontWeight: isSolid ? 600 : 400,
      }}
    >
      {source}
    </span>
  );
}

export function ConfBar({ level }: { level: Confidence }) {
  const { colors } = useTheme();
  const fill = level === 'high' ? colors.text : level === 'medium' ? '#F2A93B' : '#E0303F';
  const filled = level === 'high' ? 3 : level === 'medium' ? 2 : 1;
  return (
    <span style={{ display: 'inline-flex', gap: 2 }} title={`${level} confidence`}>
      {[0, 1, 2].map(i => (
        <span key={i} style={{ width: 6, height: 10, borderRadius: 1, background: i < filled ? fill : `${fill}20` }} />
      ))}
    </span>
  );
}

export function MethodBadge({ method }: { method: string }) {
  const { colors } = useTheme();
  const mc: Record<string, string> = { GET: '#2FD37A', POST: '#F2A93B', DELETE: '#E0303F' };
  const c = mc[method.toUpperCase()] || colors.textMuted;
  return (
    <span
      style={{
        fontFamily: MONO, fontSize: 10, color: c, background: `${c}18`, border: `1px solid ${c}40`,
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
      <SectionLabel style={{ fontSize: 10, marginBottom: 10, display: 'flex', gap: 6, alignItems: 'center' }}>
        {label} {mock && <MockTag />}
      </SectionLabel>
      <div style={{ fontFamily: MONO, fontSize: 22, color: color || colors.text, fontWeight: 500, marginBottom: 4 }}>
        {value}
        {unit && <span style={{ fontSize: 12, color: colors.textMuted, marginLeft: 4 }}>{unit}</span>}
      </div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', minHeight: 16 }}>
        {delta ? (
          <span style={{ fontSize: 12, color: positive ? '#2FD37A' : '#E0303F', fontFamily: MONO }}>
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
        display: 'grid', gridTemplateColumns: `repeat(${items.length}, 1fr)`, gap: 1, marginBottom: 32,
        border: `1px solid ${colors.border}`, borderRadius: 4, overflow: 'hidden',
      }}
    >
      {items.map((stat, i) => (
        <div
          key={i}
          style={{ background: colors.surface, padding: '20px 24px', borderRight: i < items.length - 1 ? `1px solid ${colors.border}` : 'none' }}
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
    <div style={{ color: colors.textMuted, fontSize: 14, padding: '48px 0', textAlign: 'center' }}>
      <Skull status={status} size="md" />
      <div style={{ marginTop: 16, fontFamily: DISPLAY, fontSize: 15, color: colors.text, letterSpacing: '0.05em' }}>{title}</div>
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
      style={{ padding: '12px 16px', borderColor: 'rgba(224,48,63,0.35)', color: '#E0303F', fontSize: 12, fontFamily: MONO, marginBottom: 16 }}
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
      style={{ position: 'fixed', inset: 0, zIndex: 400, background: 'rgba(0,0,0,0.7)', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16 }}
      onClick={onClose}
    >
      <div
        role="dialog"
        className="atlas-card animate-fade-in"
        style={{
          width, maxWidth: '100%', padding: '28px 30px', background: colors.surface, maxHeight: '85vh', overflowY: 'auto',
          borderColor: tone === 'danger' ? 'rgba(224,48,63,0.4)' : undefined,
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
    contentStyle: { background: colors.surface, border: `1px solid ${colors.border}`, borderRadius: 4, fontSize: 12, fontFamily: 'JetBrains Mono' },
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
          <tr style={{ borderBottom: `1px solid ${colors.border}` }}>
            {columns.map((col, i) => (
              <th
                key={i}
                style={{
                  padding: '11px 14px', textAlign: 'left', fontSize: 10, color: colors.textMuted, fontWeight: 400,
                  letterSpacing: '0.08em', textTransform: 'uppercase', fontFamily: DISPLAY, whiteSpace: 'nowrap',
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
