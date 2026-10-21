// Owner: Akul. Every round's deployment of the service under test, with the authorized Compose file.
import { FailureNotice } from '../../components/FailureNotice';
import { explainFailure } from '../../lib/readable';
import { Fragment, useState } from 'react';
import { useTheme } from '../../context/ThemeContext';
import { MONO, Table, td } from '../../components/ui';
import { shortId } from '../../lib/format';
import type { Deployment } from '../../api/types';

export function DeploymentsTable({ deployments }: { deployments: Deployment[] }) {
  const { colors } = useTheme();
  const [open, setOpen] = useState<string | null>(null);
  return (
    <Table columns={['Round', 'Deployment', 'Status', 'Worker', 'Resources', 'Endpoint', 'Cleaned', '']}>
      {deployments.map((d, i) => {
        const key = `${d.deployment_id}-${i}`;
        const workerStatus = d.worker?.status ?? '—';
        const color = d.status === 'READY' ? '#2FD37A' : d.status === 'FAILED' ? '#E0303F' : colors.text;
        return (
          <Fragment key={key}>
            <tr style={{ borderBottom: `1px solid ${colors.border}` }}>
              <td style={{ ...td, fontFamily: MONO, color: colors.text }}>#{d.iteration}{d.attempt > 1 ? `.${d.attempt}` : ''}</td>
              <td style={{ ...td, fontFamily: MONO, color: colors.textMuted }} title={d.deployment_id}>{shortId(d.deployment_id)}</td>
              <td style={{ ...td, fontFamily: MONO, color }}>{d.status}{d.status === 'FAILED' && <FailureNotice compact problems={[explainFailure(d.reason || d.worker?.reason || d.proposal?.reason, 'Service setup')]} />}</td>
              <td style={{ ...td, fontFamily: MONO, color: workerStatus === 'DELETED' ? colors.textMuted : colors.text }}>{workerStatus}</td>
              <td style={{ ...td, fontFamily: MONO, color: colors.textMuted }}>{d.service?.cpu ?? '—'} vCPU · {d.service?.memory_mb ?? '—'} MB</td>
              <td style={{ ...td, fontFamily: MONO, color: colors.text, wordBreak: 'break-all' }}>
                {d.service_endpoint ?? '—'}
                {d.host_endpoint && <div style={{ color: colors.textMuted, fontSize: 11 }}>host {d.host_endpoint}</div>}
              </td>
              <td style={{ ...td, color: d.cleaned ? '#2FD37A' : colors.textMuted }}>{d.cleaned ? '✓' : '—'}</td>
              <td style={td}>
                {d.proposal?.compose_yaml && (
                  <button className="btn-ghost" style={{ padding: '3px 10px', fontSize: 10 }} onClick={() => setOpen(open === key ? null : key)}>
                    {open === key ? 'Hide' : 'Compose'}
                  </button>
                )}
              </td>
            </tr>
            {open === key && (
              <tr style={{ borderBottom: `1px solid ${colors.border}` }}>
                <td colSpan={8} style={{ padding: '12px 16px' }}>
                  <pre className="atlas-code">{d.proposal?.compose_yaml}</pre>
                  {d.worker?.reason && <div style={{ marginTop: 8, fontSize: 12, color: '#E0303F' }}>{d.worker.reason}</div>}
                </td>
              </tr>
            )}
          </Fragment>
        );
      })}
    </Table>
  );
}
