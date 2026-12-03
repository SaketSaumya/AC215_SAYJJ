// Owner: Jiaqing (Remi). The design's plan table: value, source badge, confidence, "why" drawer and inline edit.
import { useState } from 'react';
import { useTheme } from '../../context/ThemeContext';
import { ConfBar, Modal, SourceBadge } from '../../components/ui';
import { editText, parseEdit, type PlanParam } from './plan';

function WhyDrawer({ param, onClose }: { param: PlanParam; onClose: () => void }) {
  const { colors } = useTheme();
  return (
    <Modal onClose={onClose}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 16 }}>
        <div>
          <div style={{ fontSize: 13, letterSpacing: '0.02em', color: colors.textMuted, fontFamily: 'var(--font-display)', marginBottom: 4 }}>
            Agent Reasoning
          </div>
          <div style={{ fontSize: 16, color: colors.text, fontFamily: 'var(--font-display)', letterSpacing: '0.05em' }}>{param.name}</div>
        </div>
        <button onClick={onClose} aria-label="Close" style={{ all: 'unset', cursor: 'pointer', fontSize: 18, color: colors.textMuted }}>✕</button>
      </div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 16 }}>
        <SourceBadge source={param.source} />
        <ConfBar level={param.confidence} />
        <span style={{ fontSize: 11, color: colors.textMuted, fontFamily: 'var(--font-mono)' }}>{param.confidence} confidence</span>
      </div>
      <div style={{ fontSize: 22, fontFamily: 'var(--font-mono)', color: colors.text, marginBottom: 16, wordBreak: 'break-all' }}>{param.value}</div>
      <div style={{ fontSize: 13, color: colors.textMuted, lineHeight: 1.7 }}>{param.why}</div>
      {param.issue && <div style={{ marginTop: 12, fontSize: 13, color: 'var(--atlas-warn)', lineHeight: 1.6 }}>⚠ Validator: {param.issue}</div>}
      <div style={{ marginTop: 16, fontSize: 11, color: colors.textMuted, fontFamily: 'var(--font-mono)' }}>spec path: {param.path}</div>
    </Modal>
  );
}

export function PlanTable({ params, onEdit, editable = true }: {
  params: PlanParam[];
  onEdit?: (id: string, value: unknown) => void;
  editable?: boolean;
}) {
  const { colors } = useTheme();
  const [whyParam, setWhyParam] = useState<PlanParam | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const commit = (p: PlanParam, text: string) => {
    const value = parseEdit(p, text);
    if (value === undefined) {
      setError(p.kind === 'endpoint' ? 'Use the form "POST /path".' : 'Enter a number.');
      return;
    }
    setError(null);
    setEditingId(null);
    onEdit?.(p.id, value);
  };

  return (
    <>
      {whyParam && <WhyDrawer param={whyParam} onClose={() => setWhyParam(null)} />}
      <div className="atlas-card" style={{ overflow: 'hidden' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse' }}>
          <thead>
            <tr style={{ borderBottom: `1px solid ${colors.border}` }}>
              {['Parameter', 'Value', 'Source', 'Confidence', ''].map((col, i) => (
                <th key={i} style={{ padding: '10px 16px', textAlign: 'left', fontSize: 13, color: colors.textMuted, fontWeight: 400, letterSpacing: '0.02em', fontFamily: 'var(--font-display)', whiteSpace: 'nowrap' }}>
                  {col}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {params.map((p, i) => (
              <tr
                key={p.id}
                style={{
                  borderBottom: i < params.length - 1 ? `1px solid ${colors.border}` : 'none',
                  background: p.confidence === 'low' ? 'color-mix(in srgb, var(--atlas-warn) 4%, transparent)' : p.edited ? `${colors.text}06` : 'transparent',
                }}
              >
                <td style={{ padding: '11px 16px', fontSize: 12, color: colors.textMuted }}>{p.name}</td>
                <td style={{ padding: '11px 16px' }}>
                  {editingId === p.id ? (
                    <div>
                      <div style={{ display: 'flex', gap: 6 }}>
                        <input
                          autoFocus
                          onFocus={e => e.currentTarget.select()}
                          className="atlas-input"
                          defaultValue={editText(p)}
                          style={{ padding: '4px 8px', fontSize: 12, width: 170 }}
                          onKeyDown={e => {
                            if (e.key === 'Enter') commit(p, (e.target as HTMLInputElement).value);
                            if (e.key === 'Escape') setEditingId(null);
                          }}
                        />
                        <button
                          onClick={e => commit(p, (e.currentTarget.previousElementSibling as HTMLInputElement).value)}
                          style={{ all: 'unset', cursor: 'pointer', fontSize: 11, color: 'var(--atlas-ok)', padding: '0 4px' }}
                        >
                          ✓
                        </button>
                      </div>
                      {error && <div style={{ fontSize: 11, color: 'var(--atlas-bad)', marginTop: 4 }}>{error}</div>}
                    </div>
                  ) : (
                    <span style={{ fontFamily: 'var(--font-mono)', fontSize: 13, color: p.value === '—' ? colors.textMuted : colors.text, display: 'flex', alignItems: 'center', gap: 6, wordBreak: 'break-all' }}>
                      {p.value}
                      {p.confidence === 'low' && <span style={{ fontSize: 10, color: 'var(--atlas-warn)' }} title={p.issue}>⚠</span>}
                    </span>
                  )}
                </td>
                <td style={{ padding: '11px 16px' }}><SourceBadge source={p.source} /></td>
                <td style={{ padding: '11px 16px' }}><ConfBar level={p.confidence} /></td>
                <td style={{ padding: '11px 16px' }}>
                  <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
                    <button
                      onClick={() => setWhyParam(p)}
                      style={{ all: 'unset', cursor: 'pointer', fontSize: 11, color: colors.textMuted, fontFamily: 'var(--font-display)', letterSpacing: '0.06em', textDecoration: 'underline', textUnderlineOffset: 2 }}
                    >
                      why
                    </button>
                    {editable && p.kind !== 'readonly' ? (
                      <button onClick={() => { setError(null); setEditingId(p.id); }} style={{ all: 'unset', cursor: 'pointer', fontSize: 11, color: colors.textMuted }} title="Edit">
                        ✎
                      </button>
                    ) : (
                      <span style={{ fontSize: 11, color: colors.textMuted, opacity: 0.4 }} title="Not editable here">🔒</span>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
