// Tiny hash router: #/, #/new, #/new/<id>, #/campaigns/<id>, #/campaigns/<id>/live, #/history, #/secrets, #/settings.
// Hash URLs keep deep links working behind any static file server (nginx, vite preview) without rewrite rules.
import { useEffect, useMemo, useState } from 'react';

export type RouteName = 'home' | 'new' | 'group' | 'live' | 'results' | 'history' | 'secrets' | 'settings' | 'notfound';

export interface Route {
  name: RouteName;
  id?: string;
  query: URLSearchParams;
}

export function parseHash(hash: string): Route {
  const raw = hash.replace(/^#/, '') || '/';
  const [path, qs = ''] = raw.split('?');
  const parts = path.split('/').filter(Boolean).map(decodeURIComponent);
  const query = new URLSearchParams(qs);
  if (parts.length === 0) return { name: 'home', query };
  switch (parts[0]) {
    case 'new':
      return { name: 'new', id: parts[1], query };
    case 'requests':
      return { name: 'group', id: parts[1], query };
    case 'campaigns':
      if (!parts[1]) return { name: 'history', query };
      return { name: parts[2] === 'live' ? 'live' : 'results', id: parts[1], query };
    case 'history':
    case 'secrets':
    case 'settings':
      return { name: parts[0], query };
    default:
      return { name: 'notfound', query };
  }
}

export function navigate(path: string, replace = false) {
  const hash = '#' + path;
  if (replace) window.history.replaceState(null, '', hash);
  else window.location.hash = path;
  if (replace) window.dispatchEvent(new HashChangeEvent('hashchange'));
}

export const paths = {
  home: '/',
  newTest: (target?: string) => (target ? `/new?target=${encodeURIComponent(target)}` : '/new'),
  draft: (id: string) => `/new/${id}`,
  group: (id: string) => `/requests/${id}`,
  live: (id: string) => `/campaigns/${id}/live`,
  results: (id: string) => `/campaigns/${id}`,
  history: '/history',
  secrets: '/secrets',
  settings: '/settings',
};

export function useRoute(): Route {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const onChange = () => setHash(window.location.hash);
    window.addEventListener('hashchange', onChange);
    return () => window.removeEventListener('hashchange', onChange);
  }, []);
  return useMemo(() => parseHash(hash), [hash]);
}
