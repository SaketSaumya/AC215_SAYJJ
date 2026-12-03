// Theme and accessibility options for pages shown before sign-in (sign-in, About). Signed-in users have Settings.
import { useState } from 'react';
import { useTheme, THEMES, type ThemeName, type AccessibilityFlags } from '../context/ThemeContext';

const TOGGLES: { key: keyof AccessibilityFlags; label: string }[] = [
  { key: 'reduceMotion', label: 'Reduce motion' },
  { key: 'largeText', label: 'Large text' },
  { key: 'enhancedBorders', label: 'Enhanced borders' },
];

export function AppearancePopover() {
  const { colors, theme, setTheme, a11y, setA11y } = useTheme();
  const [open, setOpen] = useState(false);

  return (
    <div style={{ position: 'relative' }}>
      {open && (
        <div
          className="atlas-card animate-fade-in"
          role="dialog"
          aria-label="Appearance and accessibility"
          style={{ position: 'absolute', bottom: 'calc(100% + 12px)', right: 0, width: 270, padding: '14px 16px', boxShadow: 'var(--ink-shadow)' }}
        >
          <div className="atlas-label">Paper</div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8, marginBottom: 14 }}>
            {(Object.entries(THEMES) as [ThemeName, (typeof THEMES)[ThemeName]][]).map(([key, t]) => (
              <button
                key={key}
                onClick={() => setTheme(key)}
                aria-pressed={theme === key}
                style={{
                  all: 'unset', cursor: 'pointer', borderRadius: 'var(--sketch-radius-sm)',
                  border: `${theme === key ? 2 : 1.5}px solid ${theme === key ? colors.text : colors.border}`,
                  background: t.colors.bg, padding: '7px 10px', display: 'flex', alignItems: 'center', gap: 7,
                }}
              >
                <span style={{ width: 10, height: 10, borderRadius: '50%', flexShrink: 0, background: t.colors.highlight, border: `1.5px solid ${t.colors.text}` }} />
                <span style={{ fontSize: 13, color: t.colors.text, fontFamily: 'var(--font-display)' }}>{t.label}</span>
              </button>
            ))}
          </div>
          <div className="atlas-label">Accessibility</div>
          {TOGGLES.map(item => (
            <label key={item.key} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8, fontSize: 13, color: colors.text, cursor: 'pointer' }}>
              {item.label}
              <input type="checkbox" checked={a11y[item.key]} onChange={() => setA11y({ [item.key]: !a11y[item.key] })} style={{ accentColor: colors.accent, width: 16, height: 16 }} />
            </label>
          ))}
        </div>
      )}
      <button
        onClick={() => setOpen(v => !v)}
        aria-expanded={open}
        aria-label="Appearance and accessibility"
        title="Appearance and accessibility"
        style={{
          all: 'unset', cursor: 'pointer', width: 38, height: 38, borderRadius: '50%',
          border: `2px solid ${colors.text}`, background: open ? colors.highlight : colors.surface,
          display: 'flex', alignItems: 'center', justifyContent: 'center', color: open ? colors.onHighlight : colors.text,
          boxShadow: 'var(--sketch-shadow)',
        }}
      >
        {/* a pencil */}
        <svg width="18" height="18" viewBox="0 0 18 18" fill="none" aria-hidden>
          <path d="M3 15 L4 11 L12.5 2.5 L15.5 5.5 L7 14 Z" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" />
          <path d="M11 4 L14 7 M4 11 L7 14" stroke="currentColor" strokeWidth="1.4" />
        </svg>
      </button>
    </div>
  );
}
