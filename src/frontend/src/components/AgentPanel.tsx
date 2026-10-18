// Right-hand "ATLAS Agent" panel from the design. Shows what the agents are doing (from campaign events) and, when the
// Request Understanding Agent needs input, its questions with a free-text answer box (and optional quick chips).
import { useEffect, useState, type ReactNode } from 'react';
import { Skull } from './Skull';
import { useTheme } from '../context/ThemeContext';

export type AgentState = 'idle' | 'reading' | 'calibrating' | 'ready' | 'needs-input' | 'error';

export interface AgentDecision {
  time: string;
  text: string;
  evidence?: string;
  tone?: 'warn' | 'error';
}

export interface AgentQuestion {
  text: string;
  chips?: string[];
  freeText?: boolean;
  placeholder?: string;
  busy?: boolean;
  onAnswer: (answer: string) => void;
}

const STATE_LABEL: Record<AgentState, string> = {
  idle: 'Waiting',
  reading: 'Reading your request',
  calibrating: 'Working',
  ready: 'Plan ready',
  'needs-input': 'Needs your input',
  error: 'Something went wrong',
};

const STATE_SKULL: Record<AgentState, 'idle' | 'healthy' | 'warning' | 'failure' | 'running'> = {
  idle: 'idle',
  reading: 'idle',
  calibrating: 'running',
  ready: 'healthy',
  'needs-input': 'warning',
  error: 'failure',
};

export function AgentPanel({ state, label, detail, decisions, question, footer }: {
  state: AgentState;
  label?: string;
  detail?: ReactNode;
  decisions: AgentDecision[];
  question?: AgentQuestion;
  footer?: ReactNode;
}) {
  const { colors } = useTheme();
  const [scan, setScan] = useState({ x: 0, y: 0 });
  const [answer, setAnswer] = useState('');

  useEffect(() => {
    if (state !== 'reading') {
      setScan({ x: 0, y: 0 });
      return;
    }
    let t = 0;
    const id = setInterval(() => {
      t += 0.04;
      setScan({ x: Math.sin(t) * 4.5, y: Math.sin(t * 0.4) * 1.5 });
    }, 50);
    return () => clearInterval(id);
  }, [state]);

  const statusColor =
    state === 'ready' ? '#2FD37A' : state === 'needs-input' ? '#F2A93B' : state === 'error' ? '#E0303F' : colors.textMuted;

  const send = (text: string) => {
    if (!text.trim() || !question) return;
    question.onAnswer(text.trim());
    setAnswer('');
  };

  return (
    <aside
      style={{
        width: 280, flexShrink: 0, borderLeft: `1px solid ${colors.border}`, background: colors.surface2,
        position: 'sticky', top: 0, height: '100vh', overflowY: 'auto', display: 'flex', flexDirection: 'column',
      }}
    >
      <div style={{ padding: '20px 18px 14px', borderBottom: `1px solid ${colors.border}` }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 9, marginBottom: 8 }}>
          <Skull
            status={STATE_SKULL[state]}
            size="sm"
            pulse={state === 'calibrating'}
            eyeOffset={state === 'reading' ? scan : undefined}
            eyeIntensity={state === 'needs-input' ? 0.65 : state === 'reading' ? 0.2 : 0}
          />
          <span style={{ fontSize: 11, fontFamily: 'Playfair Display, serif', letterSpacing: '0.18em', color: colors.text, textTransform: 'uppercase' }}>
            ATLAS Agent
          </span>
        </div>
        <div style={{ fontSize: 11, color: statusColor, fontFamily: 'JetBrains Mono, monospace', letterSpacing: '0.04em', display: 'flex', alignItems: 'center', gap: 5 }}>
          {(state === 'calibrating' || state === 'reading') && <span>···</span>}
          {label ?? STATE_LABEL[state]}
        </div>
        {detail && <div style={{ margin: '8px 0 0', fontSize: 11, color: colors.textMuted, lineHeight: 1.5 }}>{detail}</div>}
      </div>

      {question && (
        <div style={{ padding: '14px 16px', borderBottom: `1px solid ${colors.border}`, background: 'rgba(242,169,59,0.04)' }}>
          <p style={{ margin: '0 0 10px', fontSize: 12, color: colors.text, lineHeight: 1.55, whiteSpace: 'pre-wrap' }}>{question.text}</p>
          {question.chips && question.chips.length > 0 && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 5, marginBottom: question.freeText ? 10 : 0 }}>
              {question.chips.map(chip => (
                <button
                  key={chip}
                  disabled={question.busy}
                  onClick={() => send(chip)}
                  style={{
                    all: 'unset', cursor: 'pointer', padding: '6px 12px', borderRadius: 3,
                    border: `1px solid ${colors.borderStrong}`, fontSize: 12, color: colors.text, background: colors.surface,
                    fontFamily: 'Inter, sans-serif',
                  }}
                  onMouseEnter={e => (e.currentTarget.style.borderColor = colors.text)}
                  onMouseLeave={e => (e.currentTarget.style.borderColor = colors.borderStrong)}
                >
                  {chip}
                </button>
              ))}
            </div>
          )}
          {question.freeText && (
            <form
              onSubmit={e => {
                e.preventDefault();
                send(answer);
              }}
              style={{ display: 'flex', flexDirection: 'column', gap: 6 }}
            >
              <textarea
                className="atlas-input"
                value={answer}
                onChange={e => setAnswer(e.target.value)}
                onKeyDown={e => {
                  // Enter sends (as in a chat), Shift+Enter adds a line; never mid-composition (IME)
                  if (e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing) return;
                  e.preventDefault();
                  if (!question.busy && answer.trim()) send(answer);
                }}
                placeholder={question.placeholder ?? 'Type your answer… (Enter to send, Shift+Enter for a new line)'}
                style={{ minHeight: 64, fontSize: 12, padding: '8px 10px', resize: 'vertical' }}
              />
              <button className="btn-primary" type="submit" disabled={question.busy || !answer.trim()} style={{ padding: '7px 14px', fontSize: 11 }}>
                {question.busy ? 'Sending…' : 'Answer'}
              </button>
            </form>
          )}
        </div>
      )}

      <div style={{ flex: 1, padding: '14px 16px' }}>
        <div style={{ fontSize: 10, letterSpacing: '0.12em', color: colors.textMuted, textTransform: 'uppercase', fontFamily: 'Playfair Display, serif', marginBottom: 10 }}>
          Decisions
        </div>
        {decisions.length === 0 ? (
          <p style={{ margin: 0, fontSize: 12, color: colors.textMuted, fontStyle: 'italic' }}>
            {state === 'idle' ? 'Nothing yet.' : 'Analyzing…'}
          </p>
        ) : (
          decisions.map((d, i) => (
            <div key={i} style={{ marginBottom: 12, paddingBottom: 12, borderBottom: i < decisions.length - 1 ? `1px solid ${colors.border}` : 'none' }}>
              <div style={{ fontSize: 10, color: colors.textMuted, fontFamily: 'JetBrains Mono, monospace', marginBottom: 3 }}>{d.time}</div>
              <div style={{ fontSize: 12, color: d.tone === 'error' ? '#E0303F' : d.tone === 'warn' ? '#F2A93B' : colors.text, lineHeight: 1.5 }}>{d.text}</div>
              {d.evidence && (
                <span style={{ display: 'inline-block', marginTop: 4, fontSize: 10, color: colors.textMuted, background: colors.surface, padding: '2px 7px', borderRadius: 2, fontFamily: 'JetBrains Mono, monospace', wordBreak: 'break-all' }}>
                  ↳ {d.evidence}
                </span>
              )}
            </div>
          ))
        )}
      </div>
      {footer && <div style={{ padding: '14px 16px', borderTop: `1px solid ${colors.border}` }}>{footer}</div>}
    </aside>
  );
}
