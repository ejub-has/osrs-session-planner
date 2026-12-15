"""Adds a per-deploy version to every script, stylesheet and module import of the assembled site.

    python -m tools.stamp_assets _site <version>

GitHub Pages serves files with a 10-minute browser cache, so right after a deploy a browser can run the new
index.html with old JavaScript modules (or old modules with a new config). Versioned URLs make each deploy load
one consistent set. Every import of a module gets the same version, so a module is never loaded twice.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

_IMPORT = re.compile(r'''((?:\bfrom|\bimport)\s*\(?\s*["'])(\./[\w./-]+\.js)(["'])''')
_HTML = re.compile(r'''((?:src|href)=")((?:js|css)/[\w./-]+\.(?:js|css))(")''')


def stamp_js(text: str, version: str) -> str:
    return _IMPORT.sub(lambda m: f"{m.group(1)}{m.group(2)}?v={version}{m.group(3)}", text)


def stamp_html(text: str, version: str) -> str:
    return _HTML.sub(lambda m: f"{m.group(1)}{m.group(2)}?v={version}{m.group(3)}", text)


def stamp_site(site: Path, version: str) -> int:
    if not re.fullmatch(r"[\w.-]{1,40}", version):
        raise ValueError(f"unsafe version string: {version!r}")
    changed = 0
    for path in [site / "index.html", *sorted((site / "js").glob("*.js"))]:
        old = path.read_text(encoding="utf-8")
        new = stamp_html(old, version) if path.suffix == ".html" else stamp_js(old, version)
        if new != old:
            path.write_text(new, encoding="utf-8")
            changed += 1
    return changed


if __name__ == "__main__":
    site_dir, ver = Path(sys.argv[1]), sys.argv[2]
    print(f"Stamped {stamp_site(site_dir, ver)} files with v={ver}.")
