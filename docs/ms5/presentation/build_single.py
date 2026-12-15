"""Bundle the deck into one self-contained HTML file (CSS, scripts and images inlined).

The result opens with a double-click and can be served as-is, for example by GitHub Pages.
Only the Google Fonts stylesheet stays external.

Usage: python3 docs/ms5/presentation/build_single.py [output]   (default docs/ms5/presentation/dist/index.html)
"""
import base64
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
SITE = HERE / 'site'
MIME = {'.png': 'image/png', '.webp': 'image/webp', '.jpg': 'image/jpeg', '.svg': 'image/svg+xml'}


def data_uri(rel):
    path = SITE / rel
    return f'data:{MIME[path.suffix]};base64,' + base64.b64encode(path.read_bytes()).decode()


def build():
    html = (SITE / 'index.html').read_text()

    def style(m):
        return '<style>\n' + (SITE / m.group(1)).read_text() + '\n</style>'

    def script(m):
        code = (SITE / m.group(1)).read_text()
        if '</script' in code:
            raise SystemExit(f'{m.group(1)} contains a closing script tag')
        return '<script>\n' + code + '\n</script>'

    html, n_css = re.subn(r'<link rel="stylesheet" href="([^"]+\.css)">', style, html)
    html, n_js = re.subn(r'<script src="([^"]+\.js)"></script>', script, html)
    html, n_img = re.subn(r'src="(assets/[^"]+)"', lambda m: f'src="{data_uri(m.group(1))}"', html)
    left = re.findall(r'(?:src|href)="(?!https?:|data:|#)[^"]+"', html)
    if left:
        raise SystemExit(f'unbundled references remain: {left}')
    return html, n_css, n_js, n_img


if __name__ == '__main__':
    out = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / 'dist' / 'index.html'
    html, n_css, n_js, n_img = build()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html)
    print(f'{out}: {len(html) / 1024:.0f} KB ({n_css} stylesheet, {n_js} scripts, {n_img} images inlined)')
