// Running-endpoint origins, as the harness reads them (atlas_contracts.endpoints.endpoint_origin).

/** "HTTP://Host:8080/" -> "http://host:8080"; null unless it is an http(s) origin without a path. */
export function endpointOrigin(url: string): string | null {
  try {
    const u = new URL(url.trim());
    if (!['http:', 'https:'].includes(u.protocol) || u.username || u.password || u.search || u.hash || !['', '/'].includes(u.pathname)) return null;
    return `${u.protocol}//${u.host}`.toLowerCase();
  } catch {
    return null;
  }
}
