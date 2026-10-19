// MOCK workspaces (see context/WorkspaceContext.tsx). Layout and behaviour as in the design.
import { useState, useRef, useEffect } from 'react';
import { useWorkspace } from '../context/WorkspaceContext';
import { useTheme } from '../context/ThemeContext';
import { Skull } from './Skull';
import { MockTag } from './ui';

export function WorkspaceSwitcher() {
  const { workspaces, current, switchTo, add, remove } = useWorkspace();
  const { colors } = useTheme();
  const [open, setOpen] = useState(false);
  const [addMode, setAddMode] = useState(false);
  const [newName, setNewName] = useState('');
  const [confirmRemove, setConfirmRemove] = useState<string | null>(null);
  const [justSwitched, setJustSwitched] = useState<string | null>(null);
  const ref = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  // Close on outside click
  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setOpen(false);
        setAddMode(false);
        setConfirmRemove(null);
      }
    };
    document.addEventListener('mousedown', handler);
    return () => document.removeEventListener('mousedown', handler);
  }, []);

  useEffect(() => {
    if (addMode) inputRef.current?.focus();
  }, [addMode]);

  const handleSwitch = (id: string) => {
    if (id === current.id) { setOpen(false); return; }
    switchTo(id);
    setJustSwitched(id);
    setTimeout(() => { setJustSwitched(null); setOpen(false); }, 700);
  };

  const handleAdd = () => {
    if (!newName.trim()) return;
    add(newName);
    setNewName('');
    setAddMode(false);
    setTimeout(() => setOpen(false), 400);
  };

  const handleRemove = (id: string) => {
    if (confirmRemove === id) {
      remove(id);
      setConfirmRemove(null);
    } else {
      setConfirmRemove(id);
    }
  };

  return (
    <div ref={ref} style={{ position: 'relative' }}>
      {/* Trigger */}
      <button
        onClick={() => { setOpen(o => !o); setAddMode(false); setConfirmRemove(null); }}
        style={{
          all: 'unset',
          display: 'flex', alignItems: 'center', gap: 8,
          padding: '10px 20px',
          cursor: 'pointer',
          width: '100%',
          boxSizing: 'border-box',
          borderBottom: `1px solid ${colors.border}`,
          transition: 'background 0.15s',
          borderRadius: 0,
        }}
        onMouseEnter={e => (e.currentTarget.style.background = `${colors.text}08`)}
        onMouseLeave={e => (e.currentTarget.style.background = 'transparent')}
      >
        {/* Status dot */}
        <span style={{
          width: 7, height: 7, borderRadius: '50%', flexShrink: 0,
          background: current.status === 'active' ? '#2FD37A' : colors.textMuted,
          boxShadow: current.status === 'active' ? '0 0 6px #2FD37A88' : 'none',
          transition: 'background 0.3s',
        }} />
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{
            fontSize: 13, color: colors.text, fontWeight: 500,
            overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
          }}>
            {current.name}
          </div>
          <div style={{ fontSize: 10, color: colors.textMuted, letterSpacing: '0.06em', display: 'flex', gap: 6, alignItems: 'center' }}>
            {current.plan} <MockTag />
          </div>
        </div>
        {/* Chevron */}
        <span style={{
          fontSize: 10, color: colors.textMuted, flexShrink: 0,
          transform: open ? 'rotate(180deg)' : 'none',
          transition: 'transform 0.2s ease',
          display: 'inline-block',
        }}>▾</span>
      </button>

      {/* Dropdown panel */}
      {open && (
        <div style={{
          position: 'absolute', top: '100%', left: 0, right: 0, zIndex: 300,
          background: colors.surface,
          border: `1px solid ${colors.borderStrong}`,
          borderTop: 'none',
          boxShadow: '0 8px 24px rgba(0,0,0,0.4)',
          animation: 'fade-in 0.15s ease-out',
        }}>
          {/* Workspace list */}
          {workspaces.map(ws => {
            const isCurrent = ws.id === current.id;
            const isConfirming = confirmRemove === ws.id;
            const switched = justSwitched === ws.id;

            return (
              <div
                key={ws.id}
                style={{
                  display: 'flex', alignItems: 'center',
                  padding: '10px 14px', gap: 10,
                  borderBottom: `1px solid ${colors.border}`,
                  background: isCurrent ? `${colors.text}0A` : 'transparent',
                  transition: 'background 0.12s',
                  cursor: isCurrent ? 'default' : 'pointer',
                  position: 'relative',
                }}
                onMouseEnter={e => { if (!isCurrent) e.currentTarget.style.background = `${colors.text}06`; }}
                onMouseLeave={e => { if (!isCurrent) e.currentTarget.style.background = 'transparent'; }}
              >
                {/* Skull mini badge */}
                <Skull
                  status={switched ? 'healthy' : isCurrent ? 'healthy' : 'idle'}
                  size="xs"
                />

                {/* Info */}
                <div
                  style={{ flex: 1, minWidth: 0 }}
                  onClick={() => !isCurrent && handleSwitch(ws.id)}
                >
                  <div style={{
                    fontSize: 13, color: colors.text,
                    display: 'flex', alignItems: 'center', gap: 6,
                  }}>
                    {ws.name}
                    {isCurrent && (
                      <span style={{
                        fontSize: 9, letterSpacing: '0.1em', textTransform: 'uppercase',
                        color: '#2FD37A', background: 'rgba(47,211,122,0.12)',
                        padding: '1px 6px', borderRadius: 2,
                        fontFamily: 'Playfair Display, serif',
                      }}>
                        Active
                      </span>
                    )}
                  </div>
                  <div style={{ fontSize: 10, color: colors.textMuted }}>{ws.plan}</div>
                </div>

                {/* Remove action */}
                {!isCurrent && (
                  <button
                    onClick={e => { e.stopPropagation(); handleRemove(ws.id); }}
                    style={{
                      all: 'unset', cursor: 'pointer', flexShrink: 0,
                      fontSize: 11, fontFamily: 'Playfair Display, serif',
                      color: isConfirming ? '#E0303F' : colors.textMuted,
                      padding: '2px 6px', borderRadius: 2,
                      border: `1px solid ${isConfirming ? '#E0303F40' : 'transparent'}`,
                      transition: 'color 0.15s, border-color 0.15s',
                    }}
                    title={isConfirming ? 'Click again to confirm' : 'Remove workspace'}
                  >
                    {isConfirming ? 'Confirm' : '✕'}
                  </button>
                )}
              </div>
            );
          })}

          {/* Add workspace */}
          <div style={{ padding: '10px 14px' }}>
            {addMode ? (
              <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                <input
                  ref={inputRef}
                  value={newName}
                  onChange={e => setNewName(e.target.value)}
                  onKeyDown={e => {
                    if (e.key === 'Enter') handleAdd();
                    if (e.key === 'Escape') { setAddMode(false); setNewName(''); }
                  }}
                  placeholder="Workspace name"
                  style={{
                    flex: 1, background: colors.inputBg,
                    border: `1px solid ${colors.borderStrong}`,
                    borderRadius: 3, padding: '6px 10px',
                    fontSize: 13, color: colors.text,
                    outline: 'none', fontFamily: 'Inter, sans-serif',
                  }}
                />
                <button
                  onClick={handleAdd}
                  style={{
                    all: 'unset', cursor: 'pointer', padding: '5px 12px',
                    background: colors.text, color: colors.bg,
                    borderRadius: 3, fontSize: 12,
                    fontFamily: 'Playfair Display, serif',
                    letterSpacing: '0.06em', fontWeight: 600,
                    opacity: newName.trim() ? 1 : 0.4,
                  }}
                >
                  Create
                </button>
                <button
                  onClick={() => { setAddMode(false); setNewName(''); }}
                  style={{ all: 'unset', cursor: 'pointer', fontSize: 13, color: colors.textMuted, padding: '4px' }}
                >✕</button>
              </div>
            ) : (
              <button
                onClick={() => setAddMode(true)}
                style={{
                  all: 'unset', cursor: 'pointer', width: '100%',
                  display: 'flex', alignItems: 'center', gap: 8,
                  fontSize: 12, color: colors.textMuted,
                  fontFamily: 'Playfair Display, serif', letterSpacing: '0.06em',
                  padding: '2px 0',
                  transition: 'color 0.15s',
                }}
                onMouseEnter={e => (e.currentTarget.style.color = colors.text)}
                onMouseLeave={e => (e.currentTarget.style.color = colors.textMuted)}
              >
                <span style={{
                  width: 18, height: 18, borderRadius: '50%',
                  border: `1px solid ${colors.border}`,
                  display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                  fontSize: 14, lineHeight: 1,
                }}>+</span>
                New workspace
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
