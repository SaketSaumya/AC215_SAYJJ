import { describe, expect, it, vi } from 'vitest';
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ToastProvider, useToast } from '../../src/context/ToastContext';
import { ThemeProvider, useTheme } from '../../src/context/ThemeContext';
import { ApiStatusProvider, useApiStatus } from '../../src/context/ApiStatusContext';
import { mockFetch, reply } from '../helpers';

function ToastButton() {
  const toast = useToast();
  return <button onClick={() => toast('Campaign approved')}>go</button>;
}

function ThemeProbe() {
  const { theme, setTheme, a11y, setA11y } = useTheme();
  return (
    <>
      <span data-testid="theme">{theme}</span>
      <span data-testid="large">{String(a11y.largeText)}</span>
      <button onClick={() => setTheme('blueprint')}>blueprint</button>
      <button onClick={() => setA11y({ largeText: true, reduceMotion: true })}>a11y</button>
    </>
  );
}

function StatusProbe() {
  const { online } = useApiStatus();
  return <span data-testid="online">{String(online)}</span>;
}

describe('ToastProvider', () => {
  it('shows a toast and hides it after a few seconds', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    render(<ToastProvider><ToastButton /></ToastProvider>);
    await userEvent.click(screen.getByRole('button', { name: 'go' }));
    expect(screen.getByRole('status')).toHaveTextContent('Campaign approved');
    act(() => vi.advanceTimersByTime(3300));
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
  });
});

describe('ThemeProvider', () => {
  it('defaults to notebook and remembers the chosen theme and accessibility flags', async () => {
    render(<ThemeProvider><ThemeProbe /></ThemeProvider>);
    expect(screen.getByTestId('theme')).toHaveTextContent('notebook');
    await userEvent.click(screen.getByRole('button', { name: 'blueprint' }));
    await userEvent.click(screen.getByRole('button', { name: 'a11y' }));
    expect(screen.getByTestId('theme')).toHaveTextContent('blueprint');
    expect(screen.getByTestId('large')).toHaveTextContent('true');
    expect(localStorage.getItem('atlas-theme')).toBe('blueprint');
    expect(JSON.parse(localStorage.getItem('atlas-a11y')!)).toMatchObject({ largeText: true, reduceMotion: true });
    expect(document.documentElement.dataset.theme).toBe('blueprint');
    expect(document.documentElement.classList.contains('reduce-motion')).toBe(true);
  });

  it('restores a saved theme', () => {
    localStorage.setItem('atlas-theme', 'chalkboard');
    render(<ThemeProvider><ThemeProbe /></ThemeProvider>);
    expect(screen.getByTestId('theme')).toHaveTextContent('chalkboard');
  });

  it('migrates a theme saved before the redesign', () => {
    localStorage.setItem('atlas-theme', 'contrast');
    const { unmount } = render(<ThemeProvider><ThemeProbe /></ThemeProvider>);
    expect(screen.getByTestId('theme')).toHaveTextContent('ink');
    unmount();
    localStorage.setItem('atlas-theme', 'dark');
    render(<ThemeProvider><ThemeProbe /></ThemeProvider>);
    expect(screen.getByTestId('theme')).toHaveTextContent('notebook');
  });
});

describe('ApiStatusProvider', () => {
  it('is unknown until /readyz answers, then online', async () => {
    mockFetch({ '/readyz': () => reply(200, { status: 'ready' }) });
    render(<ApiStatusProvider><StatusProbe /></ApiStatusProvider>);
    expect(screen.getByTestId('online')).toHaveTextContent('null');
    await waitFor(() => expect(screen.getByTestId('online')).toHaveTextContent('true'));
  });

  it('is offline when /readyz fails', async () => {
    mockFetch({ '/readyz': () => reply(503, { error: { code: 'NOT_READY', message: 'db down' } }) });
    render(<ApiStatusProvider><StatusProbe /></ApiStatusProvider>);
    await waitFor(() => expect(screen.getByTestId('online')).toHaveTextContent('false'));
  });
});
