import { createContext, useContext, useState, useEffect, type ReactNode } from 'react';

export type ThemeName = 'dark' | 'dim' | 'bone' | 'contrast';

export interface ThemeColors {
  bg: string;
  surface: string;
  surface2: string;
  surfaceHover: string;
  text: string;
  textMuted: string;
  border: string;
  borderStrong: string;
  inputBg: string;
  scrollbar: string;
}

export interface AccessibilityFlags {
  reduceMotion: boolean;
  largeText: boolean;
  enhancedBorders: boolean;
}

export const THEMES: Record<ThemeName, { label: string; description: string; colors: ThemeColors }> = {
  dark: {
    label: 'Obsidian',
    description: 'Default dark — gothic instrument aesthetic',
    colors: {
      bg: '#0B0B0B',
      surface: '#161514',
      surface2: '#0E0D0C',
      surfaceHover: '#1a1918',
      text: '#F4EFE3',
      textMuted: '#B9B2A3',
      border: 'rgba(185,178,163,0.15)',
      borderStrong: 'rgba(185,178,163,0.35)',
      inputBg: '#0B0B0B',
      scrollbar: '#B9B2A3',
    },
  },
  dim: {
    label: 'Ash',
    description: 'Softer dark — easier on the eyes',
    colors: {
      bg: '#181614',
      surface: '#231F1C',
      surface2: '#1C1917',
      surfaceHover: '#2A2520',
      text: '#EDE7D9',
      textMuted: '#9E9485',
      border: 'rgba(185,178,163,0.12)',
      borderStrong: 'rgba(185,178,163,0.28)',
      inputBg: '#181614',
      scrollbar: '#9E9485',
    },
  },
  bone: {
    label: 'Bone',
    description: 'Light — aged parchment, dark ink',
    colors: {
      bg: '#EDE8DC',
      surface: '#E2DDD0',
      surface2: '#D9D4C7',
      surfaceHover: '#D4CFC3',
      text: '#1A1714',
      textMuted: '#5A534A',
      border: 'rgba(26,23,20,0.15)',
      borderStrong: 'rgba(26,23,20,0.35)',
      inputBg: '#E8E3D7',
      scrollbar: '#5A534A',
    },
  },
  contrast: {
    label: 'Void',
    description: 'High contrast — maximum legibility',
    colors: {
      bg: '#000000',
      surface: '#0D0D0D',
      surface2: '#060606',
      surfaceHover: '#1A1A1A',
      text: '#FFFFFF',
      textMuted: '#CCCCCC',
      border: 'rgba(255,255,255,0.25)',
      borderStrong: 'rgba(255,255,255,0.6)',
      inputBg: '#000000',
      scrollbar: '#CCCCCC',
    },
  },
};

interface ThemeContextValue {
  theme: ThemeName;
  colors: ThemeColors;
  setTheme: (t: ThemeName) => void;
  a11y: AccessibilityFlags;
  setA11y: (flags: Partial<AccessibilityFlags>) => void;
  textScale: number; // CSS font-size multiplier derived from a11y.largeText
}

const ThemeContext = createContext<ThemeContextValue>({
  theme: 'dark',
  colors: THEMES.dark.colors,
  setTheme: () => {},
  a11y: { reduceMotion: false, largeText: false, enhancedBorders: false },
  setA11y: () => {},
  textScale: 1,
});

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setThemeState] = useState<ThemeName>(() => {
    const saved = localStorage.getItem('atlas-theme');
    return (saved as ThemeName) ?? 'dark';
  });

  const [a11y, setA11yState] = useState<AccessibilityFlags>(() => {
    const saved = localStorage.getItem('atlas-a11y');
    return saved ? JSON.parse(saved) : { reduceMotion: false, largeText: false, enhancedBorders: false };
  });

  const setTheme = (t: ThemeName) => {
    setThemeState(t);
    localStorage.setItem('atlas-theme', t);
  };

  const setA11y = (flags: Partial<AccessibilityFlags>) => {
    setA11yState(prev => {
      const next = { ...prev, ...flags };
      localStorage.setItem('atlas-a11y', JSON.stringify(next));
      return next;
    });
  };

  const colors = THEMES[theme].colors;
  const textScale = a11y.largeText ? 1.15 : 1;

  // Apply CSS variables + data-theme to <html> so CSS classes (body, scrollbar, etc.) react
  useEffect(() => {
    const root = document.documentElement;
    const c = colors;
    root.style.setProperty('--atlas-bg', c.bg);
    root.style.setProperty('--atlas-surface', c.surface);
    root.style.setProperty('--atlas-surface-2', c.surface2);
    root.style.setProperty('--atlas-surface-hover', c.surfaceHover);
    root.style.setProperty('--atlas-text', c.text);
    root.style.setProperty('--atlas-text-muted', c.textMuted);
    root.style.setProperty('--atlas-border', c.border);
    root.style.setProperty('--atlas-border-strong', c.borderStrong);
    root.style.setProperty('--atlas-input-bg', c.inputBg);
    root.style.setProperty('--atlas-scrollbar', c.scrollbar);
    root.style.setProperty('--atlas-text-scale', String(textScale));
    root.dataset.theme = theme;
    // Reduce motion
    if (a11y.reduceMotion) root.classList.add('reduce-motion');
    else root.classList.remove('reduce-motion');
    if (a11y.enhancedBorders) root.classList.add('enhanced-borders');
    else root.classList.remove('enhanced-borders');
  }, [colors, theme, a11y, textScale]);

  return (
    <ThemeContext.Provider value={{ theme, colors, setTheme, a11y, setA11y, textScale }}>
      {children}
    </ThemeContext.Provider>
  );
}

export function useTheme() {
  return useContext(ThemeContext);
}
