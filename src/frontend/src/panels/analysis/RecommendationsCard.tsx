// Owner: Yuanke. Recommendations from the latest analysis feedback.
import { useTheme } from '../../context/ThemeContext';
import { MockTag, SectionLabel } from '../../components/ui';
import { useToast } from '../../context/ToastContext';
import type { FeedbackItem } from '../../api/types';

export function RecommendationsCard({ feedback, onRetest }: { feedback: FeedbackItem[]; onRetest: () => void }) {
  const { colors } = useTheme();
  const toast = useToast();
  const recs = Array.from(new Set(feedback.flatMap(f => f.feedback?.recommendations ?? []))).slice(-3);
  return (
    <div className="atlas-card" style={{ padding: '20px 22px' }}>
      <SectionLabel style={{ marginBottom: 16, display: 'flex', gap: 8, alignItems: 'center' }}>
        Recommendations
        <MockTag label="no diff / gain yet" title="The analysis contract has recommendation text only; config diffs and expected gains are not produced yet" />
      </SectionLabel>
      {recs.length === 0 && <div style={{ fontSize: 12, color: colors.textMuted }}>No recommendations.</div>}
      {recs.map((rec, i) => (
        <div key={i} style={{ marginBottom: 16, paddingBottom: 16, borderBottom: i < recs.length - 1 ? `1px solid ${colors.border}` : 'none' }}>
          <div style={{ fontSize: 13, color: colors.text, fontFamily: 'Playfair Display, serif', letterSpacing: '0.03em', marginBottom: 10, lineHeight: 1.5 }}>{rec}</div>
          <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
            <button
              onClick={() => navigator.clipboard?.writeText(rec).then(() => toast('Copied', '#2FD37A'))}
              style={{ background: 'none', border: `1px solid ${colors.border}`, borderRadius: 3, padding: '3px 10px', color: colors.textMuted, fontSize: 11, cursor: 'pointer', fontFamily: 'Playfair Display, serif', letterSpacing: '0.06em' }}
            >
              Copy
            </button>
            <button
              onClick={onRetest}
              style={{ background: 'none', border: `1px solid ${colors.borderStrong}`, borderRadius: 3, padding: '3px 10px', color: colors.text, fontSize: 11, cursor: 'pointer', fontFamily: 'Playfair Display, serif', letterSpacing: '0.06em' }}
            >
              Re-test
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}
