"""Local HTTP daemon for the menu bar / tray shells.

Binds 127.0.0.1 on a random port, writes runtime.json (0600) with the port and
token, and serves the compact panel, the full report and a small JSON API.
No external network access.
"""

from __future__ import annotations

import json
import os
import secrets
import signal
import sys
import threading
import time
import webbrowser
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import feedback, pipeline, query, semantic, store
from .aggregate import summary as build_summary
from .lexicon import (
    Lexicon,
    add_user_terms,
    effective_lexicon_payload,
    remove_user_terms,
    reset_user_lexicon,
    save_effective_lexicon,
)
from .text import redact, shorten

WEB_DIR = Path(__file__).resolve().parent / "web"
RUNTIME_NAME = "runtime.json"
VERSION = "0.1.0"
STATIC_FILES = {
    "/static/report.css": ("report.css", "text/css; charset=utf-8"),
    "/static/report-common.js": ("report-common.js", "text/javascript; charset=utf-8"),
    "/static/report.js": ("report.js", "text/javascript; charset=utf-8"),
    "/static/report-simple.js": ("report-simple.js", "text/javascript; charset=utf-8"),
    "/static/compact.js": ("compact.js", "text/javascript; charset=utf-8"),
    "/static/vendor/tailwindcss.js": (
        "vendor/tailwindcss.js",
        "text/javascript; charset=utf-8",
    ),
}


def runtime_path_for(db_path: str | Path) -> Path:
    return Path(db_path).expanduser().parent / RUNTIME_NAME


def read_runtime(db_path: str | Path) -> dict[str, Any] | None:
    path = runtime_path_for(db_path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict) or "port" not in data or "token" not in data:
        return None
    return data


def runtime_alive(data: dict[str, Any] | None) -> bool:
    if not data:
        return False
    pid = data.get("pid")
    if not isinstance(pid, int):
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _write_runtime(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(temp, 0o600)
    os.replace(temp, path)


def _local_midnight_utc() -> datetime:
    local = datetime.now().astimezone()
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return start.astimezone(timezone.utc)


def _count_events_since(
    conn,
    cutoff: datetime,
    sources: list[str] | None = None,
) -> int:
    sql = """
        SELECT COUNT(*) AS n
        FROM scores s JOIN messages m ON m.id = s.message_id
        WHERE s.is_event = 1 AND m.ts >= ?
    """
    args: list[Any] = [cutoff.isoformat()]
    if sources:
        placeholders = ",".join("?" for _ in sources)
        sql += f" AND m.source IN ({placeholders})"
        args.extend(sources)
    row = conn.execute(sql, tuple(args)).fetchone()
    return int(row["n"] or 0) if row else 0


def _sparkline(conn, sources: list[str] | None = None) -> list[int]:
    today = _local_midnight_utc()
    values: list[int] = []
    source_clause = ""
    source_args: list[Any] = []
    if sources:
        placeholders = ",".join("?" for _ in sources)
        source_clause = f" AND m.source IN ({placeholders})"
        source_args = list(sources)
    for offset in range(6, -1, -1):
        start = today - timedelta(days=offset)
        end = start + timedelta(days=1)
        row = conn.execute(
            f"""
            SELECT COUNT(*) AS n
            FROM scores s JOIN messages m ON m.id = s.message_id
            WHERE s.is_event = 1 AND m.ts >= ? AND m.ts < ?{source_clause}
            """,
            (start.isoformat(), end.isoformat(), *source_args),
        ).fetchone()
        values.append(int(row["n"] or 0) if row else 0)
    return values


def _latest_case(conn) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT m.id
        FROM scores s JOIN messages m ON m.id = s.message_id
        WHERE s.is_event = 1
        ORDER BY COALESCE(m.ts, '') DESC
        LIMIT 1
        """
    ).fetchone()
    if not row:
        return None
    case = query.get_case(conn, str(row["id"]), context=0)
    if case:
        case["excerpt"] = shorten(case.get("text") or "", 200)
    return case


def _previous_week_rate(weeks: list[dict[str, Any]], latest_week: str | None) -> float | None:
    ordered = [week for week in weeks if week.get("week_start")]
    current = next((i for i, week in enumerate(ordered) if week["week_start"] == latest_week), None)
    if current is None or current == 0:
        return None
    return float(ordered[current - 1].get("rate") or 0.0)


def _parse_sources_param(params: dict[str, str]) -> list[str] | None:
    raw = params.get("sources") or params.get("source") or ""
    items: list[str] = []
    for part in raw.split(","):
        clean = part.strip().lower().replace("-", "_")
        if clean and clean != "all" and clean not in items:
            items.append(clean)
    return items or None


def _parse_summary_scope(params: dict[str, str], db_path: Path) -> dict[str, Any]:
    date_from = (params.get("from") or params.get("date_from") or "").strip() or None
    date_to = (params.get("to") or params.get("date_to") or "").strip() or None
    sources = _parse_sources_param(params)
    if params.get("badge") in {"1", "true", "yes"}:
        prefs = store.load_prefs(store.default_prefs_path(db_path))
        range_key = store.resolve_badge_range(prefs)
        return {
            "range_key": range_key,
            "date_from": None,
            "date_to": None,
            "sources": sources,
            "badge_range": range_key,
        }
    range_param = (params.get("range") or params.get("period") or "").strip()
    if date_from or date_to:
        return {
            "range_key": "custom",
            "date_from": date_from,
            "date_to": date_to,
            "sources": sources,
            "badge_range": None,
        }
    default_range = "7d" if params.get("compact") == "1" else "90d"
    return {
        "range_key": range_param or default_range,
        "date_from": None,
        "date_to": None,
        "sources": sources,
        "badge_range": None,
    }


def compact_summary(
    conn,
    *,
    range_key: str = "7d",
    date_from: str | None = None,
    date_to: str | None = None,
    sources: list[str] | None = None,
    top_n: int = 5,
    redact_text: bool = False,
) -> dict[str, Any]:
    labels = Lexicon.load_default().labels
    data = build_summary(
        conn,
        range_key=range_key,
        date_from=date_from,
        date_to=date_to,
        sources=sources,
        labels=labels,
        top_n=top_n,
    )
    now = datetime.now(timezone.utc)
    data["today_events"] = _count_events_since(conn, _local_midnight_utc(), sources=sources)
    data["last_hour_events"] = _count_events_since(conn, now - timedelta(hours=1), sources=sources)
    series = data.get("series") or []
    data["sparkline"] = (
        [int(pt.get("events") or 0) for pt in series]
        if series
        else _sparkline(conn, sources=sources)
    )
    previous = _previous_week_rate(data.get("weekly") or [], data.get("latest_week"))
    data["previous_week_rate"] = previous
    prev_obj = data.get("previous")
    if prev_obj and prev_obj.get("human_messages"):
        data["delta_rate"] = round(float(data.get("rate") or 0.0) - float(prev_obj.get("rate") or 0.0), 2)
    elif previous is not None:
        data["delta_rate"] = round(float(data.get("latest_week_rate") or 0.0) - previous, 2)
    else:
        data["delta_rate"] = None
    if redact_text:
        _redact_summary(data)
    return data


def report_summary(
    conn,
    *,
    days: int | None = None,
    range_key: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    sources: list[str] | None = None,
    top_n: int = 12,
    redact_text: bool = False,
) -> dict[str, Any]:
    labels = Lexicon.load_default().labels
    data = build_summary(
        conn,
        days=days,
        range_key=range_key,
        date_from=date_from,
        date_to=date_to,
        sources=sources,
        labels=labels,
        top_n=top_n,
    )
    if redact_text:
        _redact_summary(data)
    return data


def _redact_summary(data: dict[str, Any]) -> None:
    for case in data.get("top_cases") or []:
        case["text"] = redact(case.get("text") or "")
        case["excerpt"] = redact(case.get("excerpt") or "")
        case["prev_assistant_text"] = redact(case.get("prev_assistant_text") or "")
    latest = data.get("latest_case")
    if latest:
        latest["text"] = redact(latest.get("text") or "")
        latest["excerpt"] = redact(latest.get("excerpt") or "")
        latest["prev_assistant_text"] = redact(latest.get("prev_assistant_text") or "")


class RageHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, handler, *, db_path: Path, token: str):
        super().__init__(address, handler)
        self.db_path = db_path
        self.token = token


class Handler(BaseHTTPRequestHandler):
    server: RageHTTPServer
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[rage-serve] {self.address_string()} {fmt % args}", file=sys.stderr)

    # ---------- helpers ----------

    def _query(self) -> dict[str, str]:
        return {key: values[0] for key, values in parse_qs(urlparse(self.path).query).items()}

    def _authorized(self) -> bool:
        token = self._query().get("token")
        if not token:
            token = self.headers.get("X-Rage-Token")
        if not token:
            auth = self.headers.get("Authorization", "")
            if auth.startswith("Bearer "):
                token = auth[7:].strip()
        return bool(token) and secrets.compare_digest(token, self.server.token)

    def _send(self, body: bytes, content_type: str, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        self._send(body, "application/json; charset=utf-8", status)

    def _error(self, status: int, message: str) -> None:
        self._json({"error": message}, status)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}
        return payload if isinstance(payload, dict) else {}

    def _connect(self):
        return store.connect(self.server.db_path)

    # ---------- routes ----------

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path == "/health":
            self._json({"ok": True, "version": VERSION})
            return
        if path in {"/", "/report"}:
            style = self._query().get("style")
            filename = "report-simple.html" if style == "simple" else "report.html"
            self._serve_file(filename, "text/html; charset=utf-8")
            return
        if path in {"/report/simple", "/simple"}:
            self._serve_file("report-simple.html", "text/html; charset=utf-8")
            return
        if path == "/compact":
            self._serve_file("compact.html", "text/html; charset=utf-8")
            return
        if path in STATIC_FILES:
            filename, content_type = STATIC_FILES[path]
            self._serve_file(filename, content_type)
            return
        if path == "/events":
            if not self._authorized():
                self._error(401, "unauthorized")
                return
            self._serve_events()
            return
        if path.startswith("/api/"):
            if not self._authorized():
                self._error(401, "unauthorized")
                return
            self._serve_api(path)
            return
        self._error(404, "not found")

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path == "/api/score":
            if not self._authorized():
                self.close_connection = True
                self._error(401, "unauthorized")
                # WinSock can reset the connection before the 401 arrives if the
                # request body is left unread. Discard one small score request.
                length = self.headers.get("Content-Length", "0")
                if length.isdecimal() and len(length) <= 4:
                    self.rfile.read(int(length))
                return
            # The test bench never ingests text or opens the report database.
            text = self._read_json().get("text")
            if not isinstance(text, str) or not text.strip() or len(text) > 500:
                self._error(400, "请输入 1–500 个字符。")
                return
            result = Lexicon.load_default().score(text)
            self._json({
                "score": result.score,
                "is_event": result.is_event,
                "matches": result.matches,
            })
            return
        if path == "/api/prefs":
            if not self._authorized():
                self._error(401, "unauthorized")
                return
            payload = self._read_json()
            try:
                saved = store.save_prefs(payload, store.default_prefs_path(self.server.db_path))
            except (OSError, ValueError) as exc:
                self._error(400, str(exc))
                return
            self._json({
                "ok": True,
                **saved,
                "resolved_badge_range": store.resolve_badge_range(saved),
            })
            return
        if path == "/api/lexicon":
            if not self._authorized():
                self._error(401, "unauthorized")
                return
            payload = self._read_json()
            try:
                target = store.default_lexicon_path()
                action = payload.get("action", "save")
                if action == "save":
                    result = save_effective_lexicon(target, payload.get("lexicon"))
                elif action in ("add", "remove"):
                    category, term = payload.get("category"), payload.get("term")
                    if not isinstance(category, str) or not isinstance(term, str) or not term.strip():
                        raise ValueError("请指定分类和词条。")
                    # Edit only this literal, preserving regexes and changes made by other clients.
                    edit = add_user_terms if action == "add" else remove_user_terms
                    change = edit(target, [term], category)
                    result = effective_lexicon_payload(target)
                    if change["skipped"]:
                        result["notice"] = change["skipped"][0]["reason"]
                else:
                    raise ValueError("未知词库操作")
            except (OSError, ValueError) as exc:
                self._error(400, str(exc))
                return
            self._json({"ok": True, **result})
            return
        if path == "/api/lexicon/reset":
            if not self._authorized():
                self._error(401, "unauthorized")
                return
            self._read_json()
            try:
                result = reset_user_lexicon(store.default_lexicon_path())
            except OSError as exc:
                self._error(400, str(exc))
                return
            self._json({"ok": True, **result})
            return
        if path == "/api/rescore":
            if not self._authorized():
                self._error(401, "unauthorized")
                return
            payload = self._read_json()
            try:
                result = pipeline.rescore(
                    self.server.db_path,
                    lexicon_path=payload.get("lexicon") or None,
                )
            except Exception as exc:
                print(f"[rage-serve] rescore error: {exc}", file=sys.stderr)
                self._error(400, str(exc))
                return
            self._json(result)
            return
        if path == "/api/scan":
            if not self._authorized():
                self._error(401, "unauthorized")
                return
            self._scan()
            return
        if path == "/api/ingest":
            if not self._authorized():
                self._error(401, "unauthorized")
                return
            payload = self._read_json()
            try:
                result = pipeline.ingest_turn(self.server.db_path, payload)
            except Exception as exc:
                print(f"[rage-serve] ingest error: {exc}", file=sys.stderr)
                self._error(400, str(exc))
                return
            if result is None:
                self._error(400, "user_text is required")
                return
            self._json(result)
            return
        if path == "/api/index":
            if not self._authorized():
                self._error(401, "unauthorized")
                return
            payload = self._read_json()
            conn = self._connect()
            try:
                result = semantic.build_index(
                    conn,
                    limit=payload.get("limit"),
                    batch=int(payload.get("batch") or 16),
                )
            except Exception as exc:
                self._error(400, str(exc))
                return
            finally:
                conn.close()
            self._json(result)
            return
        self._error(404, "not found")

    def _serve_file(self, filename: str, content_type: str) -> None:
        target = (WEB_DIR / filename).resolve()
        if not str(target).startswith(str(WEB_DIR.resolve())) or not target.exists():
            self._error(404, "not found")
            return
        body = target.read_bytes()
        # Windows 10's Segoe UI Emoji lacks the peeking and saluting faces.
        if sys.platform == "win32" and sys.getwindowsversion().build < 22000:
            if filename in {"report.html", "compact.html", "report.js", "report-common.js"}:
                body = body.replace("🫣".encode(), "🙈".encode()).replace("🫡".encode(), "🙋".encode())
        self._send(body, content_type)

    def _serve_api(self, path: str) -> None:
        params = self._query()
        redact_text = params.get("redact") in {"1", "true", "yes"}
        try:
            if path == "/api/prefs":
                prefs = store.load_prefs(store.default_prefs_path(self.server.db_path))
                self._json({
                    **prefs,
                    "resolved_badge_range": store.resolve_badge_range(prefs),
                })
                return
            if path == "/api/lexicon":
                self._json(effective_lexicon_payload(store.default_lexicon_path()))
                return
            if path == "/api/summary":
                scope = _parse_summary_scope(params, self.server.db_path)
                top_n = min(int(params.get("top_cases", 12)), 50)
                conn = self._connect()
                try:
                    if params.get("compact") == "1":
                        data = compact_summary(
                            conn,
                            range_key=scope["range_key"],
                            date_from=scope["date_from"],
                            date_to=scope["date_to"],
                            sources=scope["sources"],
                            top_n=min(int(params.get("top_cases", 5)), 50),
                            redact_text=redact_text,
                        )
                    else:
                        data = report_summary(
                            conn,
                            range_key=scope["range_key"],
                            date_from=scope["date_from"],
                            date_to=scope["date_to"],
                            sources=scope["sources"],
                            top_n=top_n,
                            redact_text=redact_text,
                        )
                finally:
                    conn.close()
                if scope["badge_range"] is not None:
                    data["badge_range"] = scope["badge_range"]
                self._json(data)
                return
            if path == "/api/status":
                conn = self._connect()
                try:
                    run = conn.execute(
                        "SELECT id, started_at, finished_at, counts FROM scan_runs ORDER BY id DESC LIMIT 1"
                    ).fetchone()
                    counts = store.db_counts(conn)
                    embeddings = semantic.index_status(conn)
                finally:
                    conn.close()
                self._json(
                    {
                        "db": str(self.server.db_path),
                        "version": VERSION,
                        "last_scan": dict(run) if run else None,
                        "counts": counts,
                        "embeddings": embeddings,
                    }
                )
                return
            if path == "/api/search":
                text = params.get("q", "").strip()
                if not text:
                    self._error(400, "q is required")
                    return
                days = None if params.get("period") == "all" else int(
                    str(params.get("period", "30d")).rstrip("d") or 30
                )
                conn = self._connect()
                try:
                    if params.get("semantic") in {"1", "true"}:
                        payload = semantic.search(
                            conn,
                            text,
                            source=params.get("source") or None,
                            days=days,
                            events_only=params.get("events_only") in {"1", "true"},
                            limit=min(int(params.get("limit", 20)), 100),
                        )
                    else:
                        results = query.search(
                            conn,
                            text,
                            source=params.get("source") or None,
                            days=days,
                            events_only=params.get("events_only") in {"1", "true"},
                            limit=min(int(params.get("limit", 20)), 100),
                        )
                        payload = {"query": text, "mode": "keyword", "results": results}
                finally:
                    conn.close()
                if redact_text:
                    for item in payload["results"]:
                        item["excerpt"] = redact(item.get("excerpt") or "")
                payload["count"] = len(payload["results"])
                self._json(payload)
                return
            if path == "/api/case":
                message_id = params.get("id", "").strip()
                if not message_id:
                    self._error(400, "id is required")
                    return
                conn = self._connect()
                try:
                    case = query.get_case(
                        conn,
                        message_id,
                        context=min(int(params.get("context", 3)), 8),
                        redact_text=redact_text,
                    )
                finally:
                    conn.close()
                if case is None:
                    self._error(404, "case not found")
                    return
                self._json(case)
                return
            if path == "/api/explain":
                message_id = params.get("id", "").strip()
                if not message_id:
                    self._error(400, "id is required")
                    return
                conn = self._connect()
                try:
                    data = query.explain(conn, message_id, labels=Lexicon.load_default().labels)
                finally:
                    conn.close()
                if data is None:
                    self._error(404, "message not found")
                    return
                if redact_text:
                    data["text_excerpt"] = redact(data.get("text_excerpt") or "")
                self._json(data)
                return
            self._error(404, "not found")
        except ValueError as exc:
            self._error(400, str(exc))
        except Exception as exc:  # keep the daemon alive
            print(f"[rage-serve] api error: {exc}", file=sys.stderr)
            self._error(500, str(exc))

    def _scan(self) -> None:
        payload = self._read_json()
        sources = str(payload.get("sources") or "claude_code,codex,antigravity")
        sources_list = [item.strip() for item in sources.split(",") if item.strip()]
        paths: dict[str, Any] = {}
        defaults = {
            "claude_code": Path.home() / ".claude" / "projects",
            "codex": Path.home() / ".codex",
            "antigravity": pipeline.default_antigravity_roots(),
        }
        for source in sources_list:
            value = payload.get(source) or payload.get(f"{source}_path")
            if source == "antigravity" and payload.get("antigravity_root"):
                value = payload.get("antigravity_root")
            if value:
                paths[source] = Path(str(value)).expanduser()
            elif source in defaults:
                paths[source] = defaults[source]
        try:
            result = pipeline.scan(
                self.server.db_path,
                sources=sources_list,
                paths=paths,
                reset=bool(payload.get("reset")),
                max_files=payload.get("max_files"),
            )
        except Exception as exc:
            self._error(500, str(exc))
            return
        self._json(result)

    def _serve_events(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()

        def chunk(data: bytes) -> None:
            self.wfile.write(f"{len(data):X}\r\n".encode("ascii") + data + b"\r\n")
            self.wfile.flush()

        last_mtime = 0.0
        next_ping = time.time() + 15
        try:
            chunk(b"retry: 5000\n\n")
            while True:
                try:
                    mtime = self.server.db_path.stat().st_mtime
                except OSError:
                    mtime = 0.0
                if mtime != last_mtime:
                    last_mtime = mtime
                    payload = json.dumps(
                        {"changed": True, "ts": datetime.now(timezone.utc).isoformat()},
                        ensure_ascii=False,
                    )
                    chunk(f"event: summary\ndata: {payload}\n\n".encode("utf-8"))
                if time.time() >= next_ping:
                    chunk(b": ping\n\n")
                    next_ping = time.time() + 15
                time.sleep(3)
        except (BrokenPipeError, ConnectionResetError):
            return


def _resolve_token(token: str | None = None) -> str:
    """Use an explicit token (Docker / sidecar) or RAGE_TOKEN, else generate one."""
    return (token or os.environ.get("RAGE_TOKEN") or "").strip() or secrets.token_urlsafe(24)


def _display_host(host: str) -> str:
    """A browser-usable host for the startup URL when binding to all interfaces."""
    return "127.0.0.1" if host in {"0.0.0.0", "::"} else host


def serve(
    db_path: str | Path | None = None,
    *,
    host: str = "127.0.0.1",
    port: int = 0,
    token: str | None = None,
    open_browser: bool = False,
) -> None:
    db_path = Path(db_path).expanduser() if db_path else store.default_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    # Create the schema before accepting requests: two first requests racing on a
    # fresh database would otherwise hit "database is locked".
    bootstrap = store.connect(db_path)
    calibrated = feedback.cached_reviewer(bootstrap) is not None
    bootstrap.close()
    bind_host = (host or "127.0.0.1").strip()
    token = _resolve_token(token)
    httpd = RageHTTPServer((bind_host, port), Handler, db_path=db_path, token=token)
    actual_port = httpd.server_address[1]
    runtime = {
        "host": bind_host,
        "port": actual_port,
        "token": token,
        "pid": os.getpid(),
        "db": str(db_path),
        "version": VERSION,
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    runtime_path = runtime_path_for(db_path)
    _write_runtime(runtime_path, runtime)
    url = f"http://{_display_host(bind_host)}:{actual_port}/?token={token}"
    print(json.dumps({**runtime, "url": url, "runtime": str(runtime_path)}, ensure_ascii=False))
    sys.stdout.flush()
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()

    def shutdown(_signum, _frame):
        threading.Thread(target=httpd.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, shutdown)
    try:
        signal.signal(signal.SIGINT, shutdown)
    except ValueError:
        pass
    stop_reviews = threading.Event()
    if calibrated:
        threading.Thread(
            target=feedback.review_loop,
            args=(db_path, store.app_data_dir() / "feedback-v04", stop_reviews),
            daemon=True,
        ).start()
    try:
        httpd.serve_forever(poll_interval=0.5)
    finally:
        stop_reviews.set()
        httpd.server_close()
        try:
            current = read_runtime(db_path)
            if current and current.get("pid") == os.getpid():
                runtime_path.unlink(missing_ok=True)
        except OSError:
            pass
