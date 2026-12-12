#!/usr/bin/env python3
"""Generate the daemon's compact panel from the approved menubar mockup.

The mockup is the visual source of truth. This script extracts its stylesheet,
bean sprites and panel markup so the real-data panel cannot drift from it.
Run after editing mockups/menubar.html.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MOCKUP = ROOT / "mockups" / "menubar.html"
WEB = ROOT / "src" / "rage" / "web"


def main() -> None:
    html = MOCKUP.read_text(encoding="utf-8")
    style = re.search(r"<style>(.*?)</style>", html, re.DOTALL)
    sprite = re.search(r'<svg class="sprite".*?</svg>', html, re.DOTALL)
    if not style or not sprite:
        raise SystemExit("menubar mockup changed shape; update build_web.py")
    start = html.index('<div class="rage-panel" id="ragePanel"')
    captions = html.index('<div class="captions"', start)
    # The panel sits inside <section class="stage">; the last </section>
    # before the captions closes the stage, not a nested panel section.
    end = html.rindex("</section>", start, captions)
    panel = html[start:end]

    WEB.mkdir(parents=True, exist_ok=True)
    (WEB / "vendor").mkdir(exist_ok=True)

    compact = f"""<!doctype html>
<html lang="zh-CN" data-style="fun">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AI Rage Monitor</title>
<style>
{style.group(1)}
/* embed mode: the native popover is the only frame */
html, body.embed {{ background: transparent; }}
body.embed {{ margin: 0; padding: 0; }}
body.embed .rage-panel {{
  position: static; top: auto; right: auto; left: auto;
  width: 100%; max-width: 100%; margin: 0;
  border: 0; border-radius: 0; box-shadow: none;
}}
body.embed .panel-clip {{ border-radius: 0; }}
body.embed .popover-arrow {{ display: none; }}
body.embed .latest-case blockquote {{ overflow-wrap: anywhere; word-break: break-word; }}
body.embed .mini-row {{ grid-template-columns: 19px minmax(0, 1fr) 34px minmax(0, 74px); }}
body.embed .simple-only, body.embed .fun-only {{ transition: none; }}
</style>
</head>
<body class="embed">
{sprite.group(0)}
{panel}
<script src="/static/compact.js"></script>
</body>
</html>
"""
    (WEB / "compact.html").write_text(compact, encoding="utf-8")
    shutil.copyfile(ROOT / "mockups" / "vendor" / "tailwindcss.js", WEB / "vendor" / "tailwindcss.js")
    print(f"wrote {WEB / 'compact.html'} ({len(compact):,} bytes)")


if __name__ == "__main__":
    main()
