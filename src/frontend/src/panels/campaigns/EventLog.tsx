// Owner: Saumya. The design's log console, fed by GET /campaigns/{id}/events (polled with ?after=).
import { useEffect, useRef } from 'react';
import { useTheme } from '../../context/ThemeContext';
import { SectionLabel } from '../../components/ui';
import { elapsed } from './events';
import type { AtlasEvent } from '../../api/types';

export function EventLog({ events, start, height = 180, live }: { events: AtlasEvent[]; start?: string; height?: number; live?: boolean }) {
  const { colors } = useTheme();
  const ref = useRef<HTMLDivElement>(null);
  const stick = useRef(true);

  useEffect(() => {
    const el = ref.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [events.length]);

  return (
    <div className="atlas-card" style={{ overflow: 'hidden' }}>
      <div style={{ padding: '10px 16px', borderBottom: `1px solid ${colors.border}`, display: 'flex', alignItems: 'center', gap: 8 }}>
        <SectionLabel style={{ fontSize: 10 }}>Log Console</SectionLabel>
        <span style={{ fontSize: 10, color: colors.textMuted, fontFamily: 'var(--font-mono)' }}>{events.length} events</span>
        <div style={{ marginLeft: 'auto', display: 'flex', gap: 6 }}>
          <div style={{ width: 8, height: 8, borderRadius: '50%', background: 'var(--atlas-bad)', opacity: 0.7 }} />
          <div style={{ width: 8, height: 8, borderRadius: '50%', background: 'var(--atlas-warn)', opacity: 0.7 }} />
          <div style={{ width: 8, height: 8, borderRadius: '50%', background: 'var(--atlas-ok)', opacity: 0.7 }} />
        </div>
      </div>
      <div
        ref={ref}
        className="log-console"
        style={{ height, overflowY: 'auto', border: 'none', borderRadius: 0 }}
        onScroll={e => {
          const el = e.currentTarget;
          stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 24;
        }}
      >
        {events.map(line => (
          <div key={line.seq} style={{ marginBottom: 2 }}>
            <span style={{ color: colors.textMuted, marginRight: 8, opacity: 0.7 }}>[{elapsed(line, start)}]</span>
            <span style={{ color: line.level === 'error' ? 'var(--atlas-bad)' : line.level === 'warning' ? 'var(--atlas-warn)' : colors.textMuted }}>
              [{line.type}] {line.message}
            </span>
          </div>
        ))}
        {live && <div style={{ color: colors.textMuted, opacity: 0.5 }}>█</div>}
      </div>
    </div>
  );
}
