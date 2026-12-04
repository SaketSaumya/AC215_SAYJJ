import { afterEach, describe, expect, it, vi } from 'vitest';
import { clock, dateTime, duration, num, pct, relTime, shortId, usd } from '../../src/lib/format';

describe('format helpers', () => {
  afterEach(() => vi.useRealTimers());

  it('shows a dash for missing values', () => {
    for (const f of [relTime, dateTime, num, usd, pct, duration, shortId]) expect(f(null as never)).toBe('—');
    expect(num(Number.NaN)).toBe('—');
  });

  it('formats relative times', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-12-03T12:00:00Z'));
    expect(relTime('2026-12-03T11:59:30Z')).toBe('just now');
    expect(relTime('2026-12-03T11:50:00Z')).toBe('10m ago');
    expect(relTime('2026-12-03T09:00:00Z')).toBe('3h ago');
    expect(relTime('2026-12-01T12:00:00Z')).toBe('2d ago');
    expect(relTime('2026-11-12T12:00:00Z')).toBe('3w ago');
    expect(relTime('2026-12-04T12:00:00Z')).toBe('just now'); // clock skew never goes negative
  });

  it('formats money, percentages and durations', () => {
    expect(usd(1.5)).toBe('$1.50');
    expect(pct(0.0123)).toBe('1.2%');
    expect(pct(0.5, 0)).toBe('50%');
    expect(duration(42)).toBe('42 sec');
    expect(duration(125)).toBe('2 min 5 sec');
    expect(duration(3 * 3600 + 120)).toBe('3 h 2 min');
    expect(clock(75)).toBe('01:15');
    expect(shortId('abcdef0123456789')).toBe('abcdef01');
  });

  it('formats a local date and time', () => {
    expect(dateTime(new Date(2026, 0, 5, 9, 7).toISOString())).toBe('2026-01-05 09:07');
  });
});
