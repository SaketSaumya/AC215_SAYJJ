import { createContext, useContext, useState, useEffect, type ReactNode } from 'react';

// The look comes from the ATLAS sketch: ink on notebook paper. Every theme is a different "paper"; the status colours
// (ok / warn / bad) are tuned per paper so they stay readable on it. Components read these through CSS variables
// (index.css) or, where a library needs a literal colour (charts), through useTheme().colors.
export type ThemeName = 'notebook' | 'blueprint' | 'chalkboard' | 'ink';

export interface ThemeColors {
  bg: string;           // the page (paper)
  surface: string;      // cards: a sheet laid on the page
  surface2: string;     // sidebar and side panels
  surfaceHover: string;
  text: string;         // ink
  textMuted: string;    // pencil
  border: string;
  borderStrong: string;
  inputBg: string;
  scrollbar: string;
  ok: string;
  warn: string;
  bad: string;
  accent: string;       // pen colour for links, focus and the active tab
  highlight: string;    // highlighter: active navigation, primary buttons
  onHighlight: string;  // text on the highlighter
  rule: string;         // notebook lines
  margin: string;       // the red margin line
}

export interface AccessibilityFlags {
  reduceMotion: boolean;
  largeText: boolean;
  enhancedBorders: boolean;
}

export const THEMES: Record<ThemeName, { label: string; description: string; dark: boolean; colors: ThemeColors }> = {
  notebook: {
    label: 'Notebook',
    description: 'Ink on lined paper, the way ATLAS was first sketched',
    dark: false,
    colors: {
      bg: '#FBF9F1',
      surface: '#FFFFFF',
      surface2: '#F4EFE1',
      surfaceHover: '#EFE9D8',
      text: '#23262D',
      textMuted: '#5E6370',
      border: 'rgba(35,38,45,0.18)',
      borderStrong: 'rgba(35,38,45,0.55)',
      inputBg: '#FFFFFF',
      scrollbar: '#A3ABB9',
      ok: '#1C8F52',
      warn: '#B86E00',
      bad: '#D2372C',
      accent: '#2B63C9',
      highlight: '#FFE35A',
      onHighlight: '#23262D',
      rule: 'rgba(91,140,214,0.20)',
      margin: 'rgba(229,96,96,0.45)',
    },
  },
  blueprint: {
    label: 'Blueprint',
    description: 'White pencil on drafting blue, for late nights',
    dark: true,
    colors: {
      bg: '#0E2746',
      surface: '#12325A',
      surface2: '#0B213D',
      surfaceHover: '#183D69',
      text: '#EAF2FF',
      textMuted: '#9FB6D6',
      border: 'rgba(234,242,255,0.16)',
      borderStrong: 'rgba(234,242,255,0.5)',
      inputBg: '#0B213D',
      scrollbar: '#9FB6D6',
      ok: '#53E096',
      warn: '#FFB84D',
      bad: '#FF7468',
      accent: '#8ECDFF',
      highlight: '#8ECDFF',
      onHighlight: '#0B213D',
      rule: 'rgba(142,205,255,0.08)',
      margin: 'rgba(142,205,255,0.22)',
    },
  },
  chalkboard: {
    label: 'Chalkboard',
    description: 'Chalk on slate, softer on the eyes',
    dark: true,
    colors: {
      bg: '#26332F',
      surface: '#2E3D38',
      surface2: '#202B28',
      surfaceHover: '#36473F',
      text: '#F2F0E6',
      textMuted: '#B3BCB2',
      border: 'rgba(242,240,230,0.15)',
      borderStrong: 'rgba(242,240,230,0.5)',
      inputBg: '#202B28',
      scrollbar: '#B3BCB2',
      ok: '#86E3A8',
      warn: '#FFD27A',
      bad: '#FF9488',
      accent: '#A8D8FF',
      highlight: '#FFD27A',
      onHighlight: '#202B28',
      rule: 'rgba(242,240,230,0.04)',
      margin: 'rgba(255,148,136,0.25)',
    },
  },
  ink: {
    label: 'High contrast',
    description: 'Black ink on plain white, maximum legibility',
    dark: false,
    colors: {
      bg: '#FFFFFF',
      surface: '#FFFFFF',
      surface2: '#F2F2F2',
      surfaceHover: '#E6E6E6',
      text: '#000000',
      textMuted: '#2E2E2E',
      border: 'rgba(0,0,0,0.45)',
      borderStrong: '#000000',
      inputBg: '#FFFFFF',
      scrollbar: '#2E2E2E',
      ok: '#006B35',
      warn: '#8A4B00',
      bad: '#B00020',
      accent: '#0039A6',
      highlight: '#FFE600',
      onHighlight: '#000000',
      rule: 'transparent',
      margin: 'transparent',
    },
  },
};

// Themes saved by the previous design are mapped to the closest new one.
const LEGACY: Record<string, ThemeName> = { dark: 'notebook', dim: 'notebook', bone: 'notebook', contrast: 'ink' };

function savedTheme(): ThemeName {
  try {
    const saved = localStorage.getItem('atlas-theme');
    if (saved && saved in THEMES) return saved as ThemeName;
    if (saved && saved in LEGACY) return LEGACY[saved];
  } catch {
    /* storage unavailable */
  }
  return 'notebook';
}

function savedA11y(): AccessibilityFlags {
  const fallback = { reduceMotion: false, largeText: false, enhancedBorders: false };
  try {
    const saved = localStorage.getItem('atlas-a11y');
    return saved ? { ...fallback, ...JSON.parse(saved) } : fallback;
  } catch {
    return fallback;
  }
}

interface ThemeContextValue {
  theme: ThemeName;
  colors: ThemeColors;
  dark: boolean;
  setTheme: (t: ThemeName) => void;
  a11y: AccessibilityFlags;
  setA11y: (flags: Partial<AccessibilityFlags>) => void;
  textScale: number; // CSS font-size multiplier derived from a11y.largeText
  reducedMotion: boolean; // the a11y toggle or the operating system's setting
}

const ThemeContext = createContext<ThemeContextValue>({
  theme: 'notebook',
  colors: THEMES.notebook.colors,
  dark: false,
  setTheme: () => {},
  a11y: { reduceMotion: false, largeText: false, enhancedBorders: false },
  setA11y: () => {},
  textScale: 1,
  reducedMotion: false,
});

const CSS_VARS: [keyof ThemeColors, string][] = [
  ['bg', '--atlas-bg'],
  ['surface', '--atlas-surface'],
  ['surface2', '--atlas-surface-2'],
  ['surfaceHover', '--atlas-surface-hover'],
  ['text', '--atlas-text'],
  ['textMuted', '--atlas-text-muted'],
  ['border', '--atlas-border'],
  ['borderStrong', '--atlas-border-strong'],
  ['inputBg', '--atlas-input-bg'],
  ['scrollbar', '--atlas-scrollbar'],
  ['ok', '--atlas-ok'],
  ['warn', '--atlas-warn'],
  ['bad', '--atlas-bad'],
  ['accent', '--atlas-accent'],
  ['highlight', '--atlas-highlight'],
  ['onHighlight', '--atlas-on-highlight'],
  ['rule', '--atlas-rule'],
  ['margin', '--atlas-margin'],
];

function useOsReducedMotion() {
  const query = '(prefers-reduced-motion: reduce)';
  const [reduced, setReduced] = useState(() => typeof window !== 'undefined' && !!window.matchMedia?.(query).matches);
  useEffect(() => {
    const mq = window.matchMedia?.(query);
    if (!mq) return;
    const onChange = () => setReduced(mq.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);
  return reduced;
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setThemeState] = useState<ThemeName>(savedTheme);
  const [a11y, setA11yState] = useState<AccessibilityFlags>(savedA11y);
  const osReduced = useOsReducedMotion();

  const setTheme = (t: ThemeName) => {
    setThemeState(t);
    try {
      localStorage.setItem('atlas-theme', t);
    } catch {
      /* the choice lasts for this tab */
    }
  };

  const setA11y = (flags: Partial<AccessibilityFlags>) => {
    setA11yState(prev => {
      const next = { ...prev, ...flags };
      try {
        localStorage.setItem('atlas-a11y', JSON.stringify(next));
      } catch {
        /* the choice lasts for this tab */
      }
      return next;
    });
  };

  const { colors, dark } = THEMES[theme];
  const textScale = a11y.largeText ? 1.15 : 1;
  const reducedMotion = a11y.reduceMotion || osReduced;

  // CSS variables + data-theme on <html>, so plain CSS (index.css) themes itself
  useEffect(() => {
    const root = document.documentElement;
    for (const [key, name] of CSS_VARS) root.style.setProperty(name, colors[key]);
    root.style.setProperty('--atlas-text-scale', String(textScale));
    root.dataset.theme = theme;
    root.style.colorScheme = dark ? 'dark' : 'light';
    root.classList.toggle('reduce-motion', a11y.reduceMotion);
    root.classList.toggle('enhanced-borders', a11y.enhancedBorders);
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', colors.bg);
  }, [colors, theme, dark, a11y, textScale]);

  return (
    <ThemeContext.Provider value={{ theme, colors, dark, setTheme, a11y, setA11y, textScale, reducedMotion }}>
      {children}
    </ThemeContext.Provider>
  );
}

export function useTheme() {
  return useContext(ThemeContext);
}
