"""Serve the presentation locally with caching off, so every reload shows the latest files.

Usage: python3 docs/ms5/showcase/serve.py [port]   (default 4816), then open http://localhost:4816
"""
import functools
import http.server
import pathlib
import sys

SITE = pathlib.Path(__file__).resolve().parent / "site"


class NoCache(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 4816
    handler = functools.partial(NoCache, directory=str(SITE))
    http.server.ThreadingHTTPServer(("127.0.0.1", port), handler).serve_forever()
