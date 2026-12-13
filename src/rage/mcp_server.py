"""Minimal stdio MCP server for AI Rage Monitor.

Protocol: JSON-RPC 2.0 over newline-delimited stdio (MCP 2024-11-05 style).
No third-party dependencies. Read-only except for the explicit rage_scan tool.
"""

from __future__ import annotations

import json
import os
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from . import pipeline, query, semantic, store
from .aggregate import SOURCE_LABELS, summary as build_summary
from .lexicon import (
    Lexicon,
    add_user_terms,
    effective_lexicon_payload,
    remove_user_terms,
    user_lexicon_summary,
)

SERVER_NAME = "rage-mcp"
SERVER_VERSION = "0.1.0"
DEFAULT_PROTOCOL = "2024-11-05"


def _default_db_path() -> Path:
    override = os.environ.get("RAGE_DB")
    return Path(override).expanduser() if override else store.default_db_path()


def _period_days(period: str | None) -> int | None:
    value = (period or "7d").strip().lower()
    if value in {"all", "0"}:
        return None
    if value == "today":
        return 1
    if value.endswith("d") and value[:-1].isdigit():
        return int(value[:-1])
    if value.isdigit():
        return int(value)
    raise ValueError(f"无法识别的周期：{period}（用 today / 7d / 30d / 90d / all）")


def _labels() -> dict[str, str]:
    return Lexicon.load_default().labels


def _connect() -> Any:
    return store.connect(_default_db_path())


def tool_summary(args: dict[str, Any]) -> dict[str, Any]:
    raw_sources = args.get("sources")
    if isinstance(raw_sources, str):
        sources = [s.strip() for s in raw_sources.split(",") if s.strip()]
    elif isinstance(raw_sources, list):
        sources = [str(s).strip() for s in raw_sources if str(s).strip()]
    else:
        sources = None
    date_from = str(args.get("date_from") or "").strip() or None
    date_to = str(args.get("date_to") or "").strip() or None
    period = str(args.get("period") or "").strip() or None
    conn = _connect()
    try:
        if date_from or date_to or (period and period.lower() == "today"):
            data = build_summary(
                conn,
                range_key="custom" if (date_from or date_to) else "today",
                date_from=date_from,
                date_to=date_to,
                source=args.get("source") or None,
                sources=sources,
                labels=_labels(),
                min_model_n=int(args.get("min_model_n") or 50),
                top_n=int(args.get("top_cases") or 5),
            )
        else:
            data = build_summary(
                conn,
                days=_period_days(period),
                source=args.get("source") or None,
                sources=sources,
                labels=_labels(),
                min_model_n=int(args.get("min_model_n") or 50),
                top_n=int(args.get("top_cases") or 5),
            )
    finally:
        conn.close()
    return data


def tool_leaderboard(args: dict[str, Any]) -> dict[str, Any]:
    conn = _connect()
    try:
        return query.leaderboard(
            conn,
            days=_period_days(args.get("period") or "30d"),
            source=args.get("source") or None,
            min_model_n=int(args.get("min_model_n") or 50),
            labels=_labels(),
        )
    finally:
        conn.close()


def tool_search(args: dict[str, Any]) -> dict[str, Any]:
    text = str(args.get("query") or "").strip()
    if not text:
        raise ValueError("query 不能为空")
    conn = _connect()
    try:
        if args.get("semantic"):
            payload = semantic.search(
                conn,
                text,
                source=args.get("source") or None,
                days=_period_days(args.get("period") or "all"),
                events_only=bool(args.get("events_only")),
                limit=min(int(args.get("limit") or 10), 30),
            )
            payload["count"] = len(payload["results"])
            return payload
        results = query.search(
            conn,
            text,
            source=args.get("source") or None,
            days=_period_days(args.get("period") or "all"),
            events_only=bool(args.get("events_only")),
            limit=min(int(args.get("limit") or 10), 30),
        )
    finally:
        conn.close()
    return {"query": text, "mode": "keyword", "count": len(results), "results": results}


def tool_case(args: dict[str, Any]) -> dict[str, Any]:
    message_id = str(args.get("id") or "").strip()
    if not message_id:
        raise ValueError("id 不能为空")
    conn = _connect()
    try:
        case = query.get_case(
            conn,
            message_id,
            context=min(int(args.get("context") or 2), 6),
            redact_text=not bool(args.get("raw")),
        )
    finally:
        conn.close()
    if case is None:
        raise ValueError(f"没有找到这条消息：{message_id}")
    return case


def tool_explain(args: dict[str, Any]) -> dict[str, Any]:
    message_id = str(args.get("id") or "").strip()
    if not message_id:
        raise ValueError("id 不能为空")
    conn = _connect()
    try:
        data = query.explain(conn, message_id, labels=_labels())
    finally:
        conn.close()
    if data is None:
        raise ValueError(f"没有找到这条消息：{message_id}")
    return data


def tool_status(args: dict[str, Any]) -> dict[str, Any]:
    conn = _connect()
    try:
        run = conn.execute(
            "SELECT id, started_at, finished_at, counts FROM scan_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        counts = store.db_counts(conn)
    finally:
        conn.close()
    return {
        "db": str(_default_db_path()),
        "last_scan": dict(run) if run else None,
        "counts": counts,
    }


def tool_scan(args: dict[str, Any]) -> dict[str, Any]:
    sources = [
        source.strip()
        for source in str(args.get("sources") or ",".join(pipeline.DEFAULT_LOCAL_SOURCES)).split(",")
        if source.strip()
    ]
    paths = pipeline.default_local_paths()
    mapping = {
        "claude_code": args.get("claude_root"),
        "codex": args.get("codex_home"),
        "antigravity": args.get("antigravity_root"),
        "qoder": args.get("qoder_db"),
        "deepseek_harness": args.get("dsh_root"),
        "pi": args.get("pi_root"),
        "gemini_cli": args.get("gemini_root"),
        "opencode": args.get("opencode_db"),
        "claude_ai": args.get("claude_ai"),
        "chatgpt": args.get("chatgpt"),
    }
    for source, value in mapping.items():
        if value:
            paths[source] = Path(str(value)).expanduser()
    return pipeline.scan(
        _default_db_path(),
        sources=sources,
        paths=paths,
        max_files=args.get("max_files"),
        reset=bool(args.get("reset")),
    )


def tool_lexicon(args: dict[str, Any]) -> dict[str, Any]:
    path = store.default_lexicon_path()
    action = str(args.get("action") or "list").strip().lower()
    if action == "list":
        summary = user_lexicon_summary(path)
        effective = effective_lexicon_payload(path)
        return {
            "path": str(path),
            "source": effective["source"],
            "version": effective["version"],
            "custom": {
                "terms": summary["terms"],
                "patterns": summary["patterns"],
                "safe_patterns": summary["safe_patterns"],
            },
        }
    terms = args.get("terms") or []
    if isinstance(terms, str):
        terms = [terms]
    if not isinstance(terms, list):
        raise ValueError("terms 必须是字符串数组")
    category = str(args.get("category") or "profanity")
    regex = bool(args.get("regex"))
    if action == "add":
        return add_user_terms(path, terms, category, regex=regex)
    if action == "remove":
        return remove_user_terms(path, terms, category, regex=regex)
    raise ValueError(f"未知 action：{action}")


TOOLS: dict[str, dict[str, Any]] = {
    "rage_summary": {
        "description": (
            "读取本机 AI Rage Monitor 的周期摘要：破防指数、事件数、破防率、模型榜、来源和转移率。"
            "用户问『我最近为什么老骂 AI』『这周气了几次』『哪个模型最气人』时先调用。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "period": {"type": "string", "description": "today / 7d / 30d / 90d / all，默认 7d"},
                "date_from": {"type": "string", "description": "自定义开始日期（YYYY-MM-DD）"},
                "date_to": {"type": "string", "description": "自定义结束日期（YYYY-MM-DD）"},
                "source": {
                    "type": "string",
                    "enum": list(SOURCE_LABELS),
                },
                "sources": {
                    "type": "array",
                    "items": {
                        "type": "string",
                        "enum": list(SOURCE_LABELS),
                    },
                    "description": "多选数据来源数组，留空表示全部来源",
                },
                "min_model_n": {"type": "integer", "minimum": 1, "default": 50},
                "top_cases": {"type": "integer", "minimum": 0, "maximum": 20, "default": 5},
            },
            "additionalProperties": False,
        },
        "handler": tool_summary,
    },
    "rage_search": {
        "description": (
            "按关键词搜索本机用户消息和案发，返回片段、模型、时间、分数和消息 id。"
            "用户提到某次对话、某句原话或某个主题（如『导出按钮』）时使用；"
            "多个关键词用空格分隔表示同时包含。semantic=true 时按本地相似度排序，"
            "适合记不清原话、只记得大概意思的提问。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "minLength": 1},
                "period": {"type": "string", "description": "默认 all"},
                "source": {
                    "type": "string",
                    "enum": list(SOURCE_LABELS),
                },
                "events_only": {"type": "boolean", "default": False},
                "semantic": {
                    "type": "boolean",
                    "default": False,
                    "description": "按本地相似度排序；有 embedding 索引时用向量，否则用 bigram",
                },
                "limit": {"type": "integer", "minimum": 1, "maximum": 30, "default": 10},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        "handler": tool_search,
    },
    "rage_case": {
        "description": (
            "按消息 id 取一次案发的上下文（前后各几条）。默认遮蔽邮箱、电话、链接和本地路径；"
            "只有用户明确要原文时才传 raw=true。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string", "minLength": 1},
                "context": {"type": "integer", "minimum": 0, "maximum": 6, "default": 2},
                "raw": {"type": "boolean", "default": False},
            },
            "required": ["id"],
            "additionalProperties": False,
        },
        "handler": tool_case,
    },
    "rage_leaderboard": {
        "description": (
            "模型/来源破防率榜单，带样本量和 95% 区间。样本不足的模型会标 min_met=false；"
            "不要只看排名，要同时看样本量。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "period": {"type": "string", "default": "30d"},
                "source": {
                    "type": "string",
                    "enum": list(SOURCE_LABELS),
                },
                "min_model_n": {"type": "integer", "minimum": 1, "default": 50},
            },
            "additionalProperties": False,
        },
        "handler": tool_leaderboard,
    },
    "rage_explain": {
        "description": (
            "解释某条消息为什么被计为破防：命中的类别、权重、具体词和词库版本。"
            "适合回答『为什么算我生气』『是不是误报』。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "string", "minLength": 1}},
            "required": ["id"],
            "additionalProperties": False,
        },
        "handler": tool_explain,
    },
    "rage_status": {
        "description": "数据库位置、最近一次扫描时间、各来源计数和破防事件数。",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "handler": tool_status,
    },
    "rage_scan": {
        "description": (
            "显式触发一次本地扫描/增量扫描。只在用户要求刷新数据时调用；"
            "默认扫描已适配的本地会话，可附加 Claude.ai/ChatGPT 导出路径。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "sources": {
                    "type": "string",
                    "description": "逗号分隔，默认 " + ",".join(pipeline.DEFAULT_LOCAL_SOURCES),
                },
                "claude_root": {"type": "string"},
                "codex_home": {"type": "string"},
                "antigravity_root": {"type": "string", "description": "Antigravity 数据目录；默认自动找 IDE / CLI / Orca"},
                "qoder_db": {"type": "string", "description": "Qoder 桌面客户端的 main.sqlite"},
                "dsh_root": {"type": "string", "description": "DeepSeek Harness 会话目录"},
                "pi_root": {"type": "string", "description": "Pi 会话目录"},
                "gemini_root": {"type": "string", "description": "Gemini CLI tmp 会话目录或单个会话文件"},
                "opencode_db": {"type": "string", "description": "OpenCode 的 opencode.db"},
                "claude_ai": {"type": "string", "description": "Claude.ai conversations.json"},
                "chatgpt": {"type": "string", "description": "ChatGPT conversations.json"},
                "reset": {
                    "type": "boolean", "default": False,
                    "description": "重建本次扫描的文件来源，保留 Magpie 实时历史",
                },
                "max_files": {"type": "integer", "minimum": 1},
            },
            "additionalProperties": False,
        },
        "handler": tool_scan,
    },
    "rage_lexicon": {
        "description": (
            "管理用户自定义词库：查看当前自定义词条，或添加/删除本地词条或正则。"
            "写入只在本机；新词条在下次 scan/ingest 生效。内置词条不能删除。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "add", "remove"], "default": "list"},
                "terms": {
                    "type": "array",
                    "items": {"type": "string", "minLength": 1},
                    "description": "add/remove 时的词条或正则",
                },
                "category": {
                    "type": "string",
                    "enum": ["profanity", "rework", "despair", "doubt", "repeat", "punctuation"],
                    "default": "profanity",
                },
                "regex": {"type": "boolean", "default": False},
            },
            "additionalProperties": False,
        },
        "handler": tool_lexicon,
    },
}


class RageMCPServer:
    def __init__(self, protocol_version: str = DEFAULT_PROTOCOL):
        self.protocol_version = protocol_version

    def tool_catalog(self) -> list[dict[str, Any]]:
        return [
            {
                "name": name,
                "description": spec["description"],
                "inputSchema": spec["inputSchema"],
            }
            for name, spec in TOOLS.items()
        ]

    def handle(self, message: dict[str, Any]) -> dict[str, Any] | None:
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return self._error(None, -32600, "Invalid Request")
        method = message.get("method")
        request_id = message.get("id")
        if method is None:
            return None
        if request_id is None:
            # Notification: initialized / cancelled / progress — nothing to do.
            return None
        try:
            if method == "initialize":
                return self._result(
                    request_id,
                    {
                        "protocolVersion": self.protocol_version,
                        "capabilities": {"tools": {"listChanged": False}},
                        "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                    },
                )
            if method == "ping":
                return self._result(request_id, {})
            if method == "tools/list":
                return self._result(request_id, {"tools": self.tool_catalog()})
            if method == "tools/call":
                return self._call_tool(request_id, message.get("params") or {})
            return self._error(request_id, -32601, f"Method not found: {method}")
        except Exception as exc:  # never kill the server on one bad request
            print(f"[rage-mcp] {exc}", file=sys.stderr)
            traceback.print_exc(file=sys.stderr)
            return self._error(request_id, -32603, str(exc))

    def _call_tool(self, request_id: Any, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        spec = TOOLS.get(name) if isinstance(name, str) else None
        if spec is None:
            return self._error(request_id, -32602, f"Unknown tool: {name}")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            return self._error(request_id, -32602, "arguments must be an object")
        try:
            payload = spec["handler"](arguments)
            text = json.dumps(payload, ensure_ascii=False, default=str)
            return self._result(
                request_id,
                {"content": [{"type": "text", "text": text}], "isError": False},
            )
        except Exception as exc:
            print(f"[rage-mcp] tool {name} failed: {exc}", file=sys.stderr)
            traceback.print_exc(file=sys.stderr)
            return self._result(
                request_id,
                {
                    "content": [{"type": "text", "text": f"{name} 失败：{exc}"}],
                    "isError": True,
                },
            )

    @staticmethod
    def _result(request_id: Any, result: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    @staticmethod
    def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def serve(stdin=None, stdout=None) -> None:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    server = RageMCPServer()
    print(
        f"[rage-mcp] ready · db={_default_db_path()} · {datetime.now(timezone.utc).isoformat()}",
        file=sys.stderr,
    )
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            response = RageMCPServer._error(None, -32700, "Parse error")
        else:
            response = server.handle(message)
        if response is not None:
            stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            stdout.flush()


def main() -> int:
    if sys.platform == "win32":
        sys.stdin.reconfigure(encoding="utf-8")
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        serve()
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
