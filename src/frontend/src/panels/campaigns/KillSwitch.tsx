// Owner: Saumya. Per-campaign kill switch: POST /campaigns/{id}/stop. The runner cancels the k6 run, removes the
// deployment and still writes a (partial) report. The admin kill switch for all campaigns lives in Settings.
import { useState } from 'react';
import { useTheme } from '../../context/ThemeContext';
import { useToast } from '../../context/ToastContext';
import { Skull } from '../../components/Skull';
import { Modal } from '../../components/ui';
import { campaignsApi } from '../../api/campaigns';
import { ApiError } from '../../api/client';

export function KillSwitch({ campaignId, disabled, onStopped }: { campaignId: string; disabled?: boolean; onStopped?: () => void }) {
  const { colors } = useTheme();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);

  const stop = async () => {
    setBusy(true);
    try {
      await campaignsApi.stop(campaignId, 'kill switch (frontend)');
      toast('Stop requested: cancelling the run and removing the sandbox', '#E0303F');
      setOpen(false);
      onStopped?.();
    } catch (e) {
      toast(e instanceof ApiError ? e.message : 'Stop failed', '#E0303F');
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <button
        className="btn-danger kill-switch"
        disabled={disabled}
        style={{ position: 'fixed', top: 24, right: 312, zIndex: 100, display: 'flex', alignItems: 'center', gap: 8, padding: '10px 20px' }}
        onClick={() => setOpen(true)}
      >
        ■ Kill Switch
      </button>
      {open && (
        <Modal onClose={() => setOpen(false)} width={420} tone="danger">
          <div style={{ textAlign: 'center' }}>
            <Skull status="failure" size="md" />
            <h2 style={{ fontFamily: 'Playfair Display, serif', fontSize: 20, letterSpacing: '0.15em', color: colors.text, margin: '16px 0 8px', textTransform: 'uppercase' }}>
              Stop All Load?
            </h2>
            <p style={{ fontSize: 14, color: colors.textMuted, marginBottom: 24, lineHeight: 1.6 }}>
              This cancels the running k6 test and removes the sandbox. ATLAS still writes a report from the evidence so far.
            </p>
            <div style={{ display: 'flex', gap: 12, justifyContent: 'center' }}>
              <button className="btn-ghost" onClick={() => setOpen(false)}>Cancel</button>
              <button className="btn-danger" onClick={stop} disabled={busy}>
                {busy ? 'Stopping…' : 'Stop Immediately'}
              </button>
            </div>
          </div>
        </Modal>
      )}
    </>
  );
}
