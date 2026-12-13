#!/usr/bin/env python3
"""Build the real-data compact panel from the approved menubar template."""

from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MOCKUP = ROOT / "mockups" / "menubar.html"
WEB = ROOT / "src" / "rage" / "web"


def between(source: str, start: str, end: str) -> str:
    pos = source.index(start) + len(start)
    return source[pos:source.index(end, pos)].strip()


def main() -> None:
    html = MOCKUP.read_text(encoding="utf-8")
    panel = between(html, '<template id="compact-template">', '</template>')
    # Use the same comic dialog and effects as the full report. The board's
    # sample data and its controls live outside the template.
    report = (WEB / "report.html").read_text(encoding="utf-8")
    effects = between(report, '<script src="/static/report-common.js"></script>', '</style>')
    particle = report[report.index("  .rage-particle {"):report.index("  .modal-backdrop {")].rstrip()
    shake = report[report.index("  @keyframes screenShake"):report.index("  @keyframes blinkHazard")].rstrip()
    start = report.index('<dialog class="rm-dialog" id="guard"')
    guard = report[start:report.index('</dialog>', start) + len('</dialog>')]
    panel = (panel.replace('src="vendor/', 'src="/static/vendor/')
             .replace('src="../src/rage/web/', 'src="/static/')
             .replace('<!-- comic-effects -->', f'{effects}\n{shake}\n{particle}\n</style>')
             .replace('<!-- compact-body -->', '</head>\n<body class="compact">'))
    compact = f"""<!doctype html>
<html lang="zh-CN" data-compact>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AI Rage Monitor</title>
{panel}
{guard}
<script src="/static/report.js"></script>
<script src="/static/compact.js"></script>
</body>
</html>
"""
    (WEB / "vendor").mkdir(parents=True, exist_ok=True)
    (WEB / "compact.html").write_text(compact, encoding="utf-8")
    shutil.copyfile(ROOT / "mockups" / "vendor" / "tailwindcss.js", WEB / "vendor" / "tailwindcss.js")
    print(f"wrote {WEB / 'compact.html'} ({len(compact.encode()):,} bytes)")


if __name__ == "__main__":
    main()
