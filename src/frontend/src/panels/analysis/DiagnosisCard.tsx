// Owner: Yuanke. Result Analysis Agent output: hypotheses (never confirmed), findings and uncertainties,
// shown in the design's "Bottleneck Diagnosis" card.
import { useTheme } from '../../context/ThemeContext';
import { MONO, SectionLabel } from '../../components/ui';
import type { FeedbackItem } from '../../api/types';

export function DiagnosisCard({ feedback, hypotheses, uncertainty }: { feedback: FeedbackItem[]; hypotheses: string[]; uncertainty: string[] }) {
  const { colors } = useTheme();
  const latest = feedback[feedback.length - 1];
  const evidence = feedback.flatMap(f => (f.feedback?.findings ?? []).map(text => ({ src: `exp #${f.iteration}`, text }))).slice(-4);
  return (
    <div className="atlas-card" style={{ padding: '20px 22px', borderColor: 'color-mix(in srgb, var(--atlas-warn) 25%, transparent)' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 16 }}>
        <SectionLabel>Bottleneck Diagnosis</SectionLabel>
        <span style={{ marginLeft: 'auto', fontSize: 11, color: 'var(--atlas-warn)', fontFamily: MONO, background: 'color-mix(in srgb, var(--atlas-warn) 12%, transparent)', padding: '2px 8px', borderRadius: 2 }}>
          hypothesis · unverified
        </span>
      </div>
      <div style={{ fontSize: 15, color: colors.text, fontFamily: 'var(--font-display)', marginBottom: 14, letterSpacing: '0.04em', lineHeight: 1.5 }}>
        {hypotheses[0] ?? latest?.feedback?.hypotheses?.[0] ?? 'No hypothesis yet'}
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        {evidence.map((e, i) => (
          <div key={i} style={{ display: 'flex', gap: 10, paddingTop: i > 0 ? 10 : 0, borderTop: i > 0 ? `1px solid ${colors.border}` : 'none' }}>
            <span style={{ fontFamily: MONO, fontSize: 10, color: 'var(--atlas-warn)', background: 'color-mix(in srgb, var(--atlas-warn) 8%, transparent)', padding: '2px 6px', borderRadius: 2, flexShrink: 0, alignSelf: 'flex-start', marginTop: 1 }}>
              {e.src}
            </span>
            <span style={{ fontSize: 12, color: colors.textMuted, lineHeight: 1.5 }}>{e.text}</span>
          </div>
        ))}
        {uncertainty.length > 0 && (
          <div style={{ paddingTop: 10, borderTop: `1px solid ${colors.border}` }}>
            <SectionLabel style={{ fontSize: 10, marginBottom: 6 }}>Uncertainty</SectionLabel>
            {uncertainty.map((u, i) => (
              <div key={i} style={{ fontSize: 12, color: colors.textMuted, lineHeight: 1.5 }}>· {u}</div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
