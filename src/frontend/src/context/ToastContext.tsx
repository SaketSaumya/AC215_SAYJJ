import { createContext, useCallback, useContext, useState, type ReactNode } from 'react';
import { useTheme } from './ThemeContext';

type Toast = { id: number; msg: string; color: string };
const Ctx = createContext<(msg: string, color?: string) => void>(() => {});

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<Toast | null>(null);
  const { colors } = useTheme();

  const show = useCallback((msg: string, color = 'var(--atlas-text-muted)') => {
    const id = Date.now();
    setToast({ id, msg, color });
    setTimeout(() => setToast(t => (t?.id === id ? null : t)), 3200);
  }, []);

  return (
    <Ctx.Provider value={show}>
      {children}
      {toast && (
        <div
          role="status"
          className="animate-toast"
          style={{
            position: 'fixed', bottom: 28, right: 28, zIndex: 1000,
            background: colors.surface, border: `1.5px solid ${colors.borderStrong}`, borderLeft: `6px solid ${toast.color}`,
            borderRadius: 'var(--sketch-radius-sm)', boxShadow: 'var(--ink-shadow)', padding: '12px 20px', display: 'flex', alignItems: 'center', gap: 10,
            fontSize: 14, fontFamily: 'var(--font-display)', color: colors.text, maxWidth: 420,
          }}
        >
          <span style={{ width: 8, height: 8, borderRadius: '50%', background: toast.color, flexShrink: 0 }} />
          {toast.msg}
        </div>
      )}
    </Ctx.Provider>
  );
}

export const useToast = () => useContext(Ctx);
