from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from . import pipeline, query, semantic, store
from .aggregate import SOURCE_LABELS, summary
from .lexicon import (
    Lexicon,
    add_user_terms,
    remove_user_terms,
    reset_user_lexicon,
    user_lexicon_summary,
)
from .text import shorten

VALID_SOURCES = pipeline.SOURCE_ORDER
LEXICON_CATEGORIES = ("profanity", "rework", "despair", "doubt", "repeat", "punctuation")


def _normalize_source(value: str) -> str:
    return value.strip().lower().replace("-", "_")


def _local_ts(value: str | None) -> str:
    if not value:
        return "-"
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.astimezone().strftime("%m-%d %H:%M")
    except ValueError:
        return value


def _lexicon_for(path: Path | None) -> Lexicon:
    """Explicit --lexicon replaces the built-in file; otherwise add the user overlay."""
    return Lexicon.load(path) if path else Lexicon.load_default()


def _cmd_scan(args: argparse.Namespace) -> int:
    if args.sources:
        sources = [_normalize_source(item) for item in args.sources.split(",") if item.strip()]
    else:
        sources = list(pipeline.DEFAULT_LOCAL_SOURCES)
        if args.claude_ai:
            sources.append("claude_ai")
        if args.chatgpt:
            sources.append("chatgpt")
    invalid = [source for source in sources if source not in VALID_SOURCES]
    if invalid:
        print(f"未知数据源: {', '.join(invalid)}", file=sys.stderr)
        return 2

    paths = pipeline.default_local_paths()
    overrides = {
        "claude_code": args.claude_root,
        "codex": args.codex_home,
        "antigravity": args.antigravity_root,
        "qoder": args.qoder_db,
        "deepseek_harness": args.dsh_root,
        "pi": args.pi_root,
        "gemini_cli": args.gemini_root,
        "opencode": args.opencode_db,
        "claude_ai": args.claude_ai,
        "chatgpt": args.chatgpt,
    }
    paths.update((source, path) for source, path in overrides.items() if path is not None)
    db_path = Path(args.db).expanduser() if args.db else store.default_db_path()
    result = pipeline.scan(
        db_path,
        sources=sources,
        paths=paths,
        max_files=args.max_files,
        reset=args.reset,
        lexicon_path=args.lexicon,
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    print(f"扫描完成 · {result['db']}")
    for source in sources:
        counts = result["sources"].get(source, {})
        if not counts and source not in result["sources"]:
            continue
        label = SOURCE_LABELS.get(source, source)
        print(
            f"{label:<12} {counts.get('conversations', 0):>4} 个会话 · "
            f"{counts.get('human_messages', 0):>6} 条用户消息 · "
            f"{counts.get('events', 0):>5} 次破防"
            + (f" · {counts.get('errors', 0)} 个错误" if counts.get("errors") else "")
        )
    total = result["total"]
    print(
        f"总计         {total['conversations']:>4} 个会话 · "
        f"{total['human_messages']:>6} 条用户消息 · {total['events']:>5} 次破防"
    )
    return 0


def _print_stats(data: dict) -> None:
    print(f"AI 破防报告 · {data['period_label']}")
    print(
        f"用户消息 {data['human_messages']:,} · 破防事件 {data['events']:,} · "
        f"破防率 {data['rate']:.1f}/100"
    )
    if data["latest_week"]:
        if data["index_mode"] == "percentile":
            index_note = f"历史百分位，高于 {data['index']:.0f}% 的周"
        else:
            index_note = "绝对映射（历史周不足 4 个）"
        print(
            f"本周 {data['latest_week']} · {data['latest_week_rate']:.1f}/100 · "
            f"破防指数 {data['index']:.0f}/100（{index_note}）· 基线 {data['baseline']:.1f}/100"
        )
        print(f"已有 {data['weeks_available']} 个样本周（每周至少 5 条用户消息）")
    else:
        print("还没有足够数据；先跑一次 rage scan。")

    if data["models"]:
        print("\n谁最气人")
        for index, item in enumerate(data["models"], 1):
            model = (item["model"] or "未记录")[:30]
            trigger = item["trigger"] or "-"
            sample = "" if item["min_met"] else "  [样本不足]"
            print(
                f"{index:02d}  {model:<30}  n={item['messages']:<6} "
                f"{item['rate']:>5.1f}/100  95% {item['ci_low']:.1f}-{item['ci_high']:.1f}  "
                f"触发:{trigger}{sample}"
            )

    if data["categories"]:
        print("\n气从哪儿来")
        for item in data["categories"]:
            print(f"{item['label']:<12} {item['percent']:>5.1f}%  ({item['events']} 次命中)")

    transition = data["transition"]
    if transition["n"]:
        lift = transition.get("lift_pct")
        lift_text = f" · {lift:+.0f}%" if lift is not None else ""
        print(
            f"\nAI 防御/认错后的下一轮：破防 {transition['rate']:.1f}/100 "
            f"vs 基线 {transition['baseline']:.1f}/100{lift_text} "
            f"(n={transition['n']}{'' if transition['reliable'] else '，样本不足'})"
        )

    if data["top_cases"]:
        print("\n案发现场")
        for index, item in enumerate(data["top_cases"], 1):
            tags = " / ".join(item["categories"]) or "-"
            print(
                f"{index}. {_local_ts(item['ts'])} · {item['model'] or '未记录'} · "
                f"{item['score']:.2f} · {tags}"
            )
            print(f"   {item.get('excerpt') or shorten(item['text'], 220)}")
            if item["prev_assistant_text"]:
                print(f"   上一轮 AI：{shorten(item['prev_assistant_text'], 180)}")

    if data["sources"]:
        print("\n来源")
        for item in data["sources"]:
            print(f"{item['label']:<12} {item['messages']:>6} 条 · {item['rate']:>5.1f}/100")


def _cmd_stats(args: argparse.Namespace) -> int:
    db_path = Path(args.db).expanduser() if args.db else store.default_db_path()
    if not db_path.exists():
        print(f"数据库不存在：{db_path}\n先跑 rage scan。", file=sys.stderr)
        return 2
    conn = store.connect(db_path)
    lex = _lexicon_for(args.lexicon)
    sources = (
        [_normalize_source(item) for item in args.source.split(",") if item.strip()]
        if args.source
        else None
    )
    range_key = None
    days = None if args.all else args.days
    if args.date_from or args.date_to:
        range_key = "custom"
        days = None
    elif args.today:
        range_key = "today"
        days = None
    try:
        data = summary(
            conn,
            days=days,
            sources=sources,
            range_key=range_key,
            date_from=args.date_from,
            date_to=args.date_to,
            labels=lex.labels,
            min_model_n=args.min_model_n,
            top_n=args.top,
        )
    except ValueError as exc:
        conn.close()
        print(f"参数错误：{exc}", file=sys.stderr)
        return 2
    conn.close()
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        _print_stats(data)
    return 0


def _open_for_read(path: Path):
    if not path.exists():
        print(f"数据库不存在：{path}\n先跑 rage scan。", file=sys.stderr)
        return None
    return store.connect(path)


def _cmd_search(args: argparse.Namespace) -> int:
    db_path = Path(args.db).expanduser() if args.db else store.default_db_path()
    conn = _open_for_read(db_path)
    if conn is None:
        return 2
    lex = _lexicon_for(args.lexicon)
    source = _normalize_source(args.source) if args.source else None
    days = None if args.all else args.days
    mode = "keyword"
    if args.semantic:
        payload = semantic.search(
            conn,
            args.query,
            source=source,
            days=days,
            events_only=args.events_only,
            limit=args.limit,
        )
        results = payload["results"]
        mode = payload["mode"]
    else:
        results = query.search(
            conn,
            args.query,
            source=source,
            days=days,
            events_only=args.events_only,
            limit=args.limit,
        )
    conn.close()
    if args.json:
        print(
            json.dumps(
                {"query": args.query, "mode": mode, "results": results},
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    print(f"搜索「{args.query}」· {len(results)} 条 · {mode}")
    for index, item in enumerate(results, 1):
        tags = " / ".join(lex.labels.get(key, key) for key in item["categories"])
        score = item.get("score")
        score_text = f"{score:.2f}" if score is not None else "-"
        event = " · 破防" if item.get("is_event") else ""
        similar = item.get("similarity")
        similar_text = f" · 相似 {similar:.2f}" if similar is not None else ""
        print(
            f"{index}. {_local_ts(item.get('ts'))} · {item['source_label']} · "
            f"{item.get('model') or '未记录'} · {score_text}{event}{similar_text} · {tags or '-'}"
        )
        print(f"   {item['excerpt']}")
        print(f"   id: {item['id']}")
    return 0


def _format_flags(flags: list[str]) -> str:
    labels = {
        "creative_writing": "创意写作",
        "quoted_profanity": "引用词表",
        "venting": "第三方吐槽",
    }
    return " / ".join(labels.get(flag, flag) for flag in flags)


def _cmd_case(args: argparse.Namespace) -> int:
    db_path = Path(args.db).expanduser() if args.db else store.default_db_path()
    conn = _open_for_read(db_path)
    if conn is None:
        return 2
    lex = _lexicon_for(args.lexicon)
    case = query.get_case(
        conn,
        args.id,
        context=args.context,
        redact_text=args.redact,
    )
    conn.close()
    if case is None:
        print(f"没有找到这条消息：{args.id}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(case, ensure_ascii=False, indent=2))
        return 0
    tags = " / ".join(lex.labels.get(key, key) for key in case["categories"]) or "-"
    score = case.get("score")
    score_text = f"{score:.2f}" if score is not None else "-"
    print(f"{case.get('conversation_title') or '（无标题）'}")
    print(
        f"{_local_ts(case.get('ts'))} · {case['source_label']} · "
        f"{case.get('model') or '未记录'} · {score_text} · {tags}"
    )
    if case.get("flags"):
        print(f"标记：{_format_flags(case['flags'])}")
    print(f"id: {case['id']}\n")
    for item in case["context"]:
        who = "你" if item["role"] == "user" else "AI"
        mark = "▶ " if item["is_focus"] else "  "
        print(f"{mark}[{who}] {item['text']}" + ("\n" if item["role"] == "assistant" else ""))
    return 0


def _cmd_explain(args: argparse.Namespace) -> int:
    db_path = Path(args.db).expanduser() if args.db else store.default_db_path()
    conn = _open_for_read(db_path)
    if conn is None:
        return 2
    lex = _lexicon_for(args.lexicon)
    data = query.explain(conn, args.id, labels=lex.labels)
    conn.close()
    if data is None:
        print(f"没有找到这条消息：{args.id}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    score = data.get("score")
    score_text = f"{score:.2f}" if score is not None else "-"
    print(f"{data['id']}")
    print(
        f"{_local_ts(data.get('ts'))} · {data['source_label']} · "
        f"{data.get('model') or '未记录'} · 分数 {score_text} · "
        f"{'破防事件' if data.get('is_event') else '非破防事件'}"
    )
    if data.get("flags"):
        print(f"标记：{_format_flags(data['flags'])}")
    print(f"词库 {data.get('lexicon_version') or '-'} · 评分 {data.get('score_version') or '-'}")
    print("\n命中：")
    for category in data["categories"]:
        terms = "、".join(category["matches"]) or "-"
        print(f"{category['label']:<12} +{category['weight']:.0f}  {terms}")
    print(f"\n原文：{data['text_excerpt']}")
    return 0


def _cmd_index(args: argparse.Namespace) -> int:
    db_path = Path(args.db).expanduser() if args.db else store.default_db_path()
    conn = _open_for_read(db_path)
    if conn is None:
        return 2
    try:
        result = semantic.build_index(conn, limit=args.limit, batch=args.batch)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    finally:
        conn.close()
    print(
        f"已索引 {result['indexed']}/{result['total']} 条 · "
        f"模型 {result['model']} · 数据库 {db_path}"
    )
    return 0


def _cmd_rescore(args: argparse.Namespace) -> int:
    db_path = Path(args.db).expanduser() if args.db else store.default_db_path()
    if not db_path.exists():
        print(f"数据库不存在：{db_path}\n先跑 rage scan。", file=sys.stderr)
        return 2
    result = pipeline.rescore(db_path, lexicon_path=args.lexicon)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(
            f"重算完成 · {result['conversations']} 会话 / "
            f"{result['human_messages']} 用户消息 / {result['events']} 次破防 · "
            f"词库 {result['lexicon_version']}"
        )
    return 0


def _cmd_lexicon(args: argparse.Namespace) -> int:
    path = args.path.expanduser() if getattr(args, "path", None) else store.default_lexicon_path()
    action = args.lexicon_action

    if action == "path":
        print(path)
        return 0

    if action == "reset":
        try:
            result = reset_user_lexicon(path)
        except OSError as exc:
            print(f"用户词库重置失败：{exc}", file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        print(f"已恢复默认词库：{path}")
        return 0

    if action == "list":
        try:
            data = user_lexicon_summary(path)
        except (OSError, ValueError) as exc:
            print(f"用户词库读取失败：{exc}", file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
            return 0
        print(f"自定义词库：{path}")
        if not data["exists"]:
            print("尚未创建。用 rage lexicon add <词> --category profanity 添加。")
            return 0
        if not any(data["terms"].values()) and not any(data["patterns"].values()) and not data[
            "safe_patterns"
        ]:
            print("没有自定义词条。用 rage lexicon add <词> --category profanity 添加。")
            return 0
        for section, title in (("terms", "词条"), ("patterns", "正则")):
            entries = data.get(section) or {}
            if not entries:
                continue
            print(f"\n{title}：")
            for category, values in entries.items():
                if values:
                    print(f"  {category}: {'、'.join(values)}")
        if data.get("safe_patterns"):
            print("\n排除正则：")
            for value in data["safe_patterns"]:
                print(f"  {value}")
        return 0

    if action in {"add", "remove"}:
        operation = add_user_terms if action == "add" else remove_user_terms
        try:
            result = operation(path, args.terms, args.category, regex=args.regex)
        except (OSError, ValueError) as exc:
            print(f"用户词库操作失败：{exc}", file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        print(f"自定义词库：{path}")
        if action == "add":
            if result["added"]:
                print(f"已添加（{result['category']}）：{'、'.join(result['added'])}")
            for item in result["skipped"]:
                print(f"跳过：{item['term']}（{item['reason']}）")
            if result["added"]:
                print("下次 rage scan / Magpie ingest 生效；已有数据可再跑一次 rage scan 重算。")
        else:
            if result["removed"]:
                print(f"已删除（{result['category']}）：{'、'.join(result['removed'])}")
            for item in result["skipped"]:
                print(f"跳过：{item['term']}（{item['reason']}）")
        return 0

    print(f"未知操作：{action}", file=sys.stderr)
    return 2


def _cmd_serve(args: argparse.Namespace) -> int:
    from . import server

    db_path = Path(args.db).expanduser() if args.db else store.default_db_path()
    existing = server.read_runtime(db_path)
    if existing and server.runtime_alive(existing) and not args.replace:
        port = existing["port"]
        token = existing["token"]
        print(f"已在运行 · http://127.0.0.1:{port}/?token={token}")
        print(f"紧凑面板 · http://127.0.0.1:{port}/compact?token={token}")
        return 0
    server.serve(db_path, host=args.host, port=args.port, open_browser=args.open)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rage",
        description="AI Rage Monitor：本地优先的中文 AI 对话破防分析",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    scan = sub.add_parser("scan", help="扫描本地对话日志")
    scan.add_argument("--db", type=Path, help="SQLite 路径")
    scan.add_argument("--claude-root", type=Path, help="Claude Code projects 目录")
    scan.add_argument("--codex-home", type=Path, help="Codex home（默认 ~/.codex）")
    scan.add_argument("--antigravity-root", type=Path, help="Antigravity 数据目录（默认自动找 IDE / CLI / Orca）")
    scan.add_argument("--qoder-db", type=Path, help="Qoder 桌面客户端的 main.sqlite")
    scan.add_argument("--dsh-root", type=Path, help="DeepSeek Harness 会话目录（默认 ~/.dsh/sessions）")
    scan.add_argument("--pi-root", type=Path, help="Pi 会话目录（默认 ~/.pi/agent/sessions）")
    scan.add_argument("--gemini-root", type=Path, help="Gemini CLI tmp 会话目录或单个会话文件")
    scan.add_argument("--opencode-db", type=Path, help="OpenCode 的 opencode.db")
    scan.add_argument("--claude-ai", type=Path, help="Claude.ai 导出的 conversations.json")
    scan.add_argument("--chatgpt", type=Path, help="ChatGPT 导出的 conversations.json")
    scan.add_argument("--sources", help="逗号分隔：" + ",".join(VALID_SOURCES))
    scan.add_argument("--max-files", type=int, default=None, help="每个来源最多读取多少个文件/会话（调试用）")
    scan.add_argument("--reset", action="store_true", help="重建本次扫描的文件来源，保留 Magpie 实时历史")
    scan.add_argument("--lexicon", type=Path, help="整份替换内置词库 JSON（默认自动叠加用户词库）")
    scan.add_argument("--json", action="store_true")
    scan.set_defaults(func=_cmd_scan)

    stats = sub.add_parser("stats", help="查看破防报告")
    stats.add_argument("--db", type=Path, help="SQLite 路径")
    stats.add_argument("--days", type=int, default=30, help="统计最近多少天（默认 30）")
    stats.add_argument("--today", action="store_true", help="只统计今天（本地自然日）")
    stats.add_argument("--from", dest="date_from", help="自定义开始日期（YYYY-MM-DD）")
    stats.add_argument("--to", dest="date_to", help="自定义结束日期（YYYY-MM-DD）")
    stats.add_argument("--all", action="store_true", help="统计全部历史")
    stats.add_argument("--source", help="只看某些来源（逗号分隔）：" + ",".join(SOURCE_LABELS))
    stats.add_argument("--min-model-n", type=int, default=50, help="模型上榜最少消息数")
    stats.add_argument("--top", type=int, default=5, help="案发现场条数")
    stats.add_argument("--lexicon", type=Path, help="整份替换内置词库 JSON（用于类别标签；默认自动叠加用户词库）")
    stats.add_argument("--json", action="store_true")
    stats.set_defaults(func=_cmd_stats)

    search = sub.add_parser("search", help="搜索对话和案发")
    search.add_argument("query", help="关键词，空格分隔表示同时包含")
    search.add_argument("--db", type=Path, help="SQLite 路径")
    search.add_argument("--days", type=int, default=30, help="搜索最近多少天（默认 30）")
    search.add_argument("--all", action="store_true", help="搜索全部历史")
    search.add_argument("--source", help="只看某个来源：" + ",".join(SOURCE_LABELS))
    search.add_argument("--events-only", action="store_true", help="只搜索破防事件")
    search.add_argument("--semantic", action="store_true", help="按本地相似度搜索（有 embedding 索引时用向量）")
    search.add_argument("--limit", type=int, default=20, help="最多返回多少条")
    search.add_argument("--lexicon", type=Path, help="整份替换内置词库 JSON（用于类别标签；默认自动叠加用户词库）")
    search.add_argument("--json", action="store_true")
    search.set_defaults(func=_cmd_search)

    case = sub.add_parser("case", help="查看一次案发的上下文")
    case.add_argument("id", help="消息 id 或 id 后缀")
    case.add_argument("--db", type=Path, help="SQLite 路径")
    case.add_argument("--context", type=int, default=3, help="前后各显示多少条")
    case.add_argument("--redact", action="store_true", help="遮蔽邮箱、电话、链接和本地路径")
    case.add_argument("--lexicon", type=Path, help="整份替换内置词库 JSON（用于类别标签；默认自动叠加用户词库）")
    case.add_argument("--json", action="store_true")
    case.set_defaults(func=_cmd_case)

    explain = sub.add_parser("explain", help="解释一条消息为什么被计为破防")
    explain.add_argument("id", help="消息 id 或 id 后缀")
    explain.add_argument("--db", type=Path, help="SQLite 路径")
    explain.add_argument("--lexicon", type=Path, help="整份替换内置词库 JSON（用于类别标签；默认自动叠加用户词库）")
    explain.add_argument("--json", action="store_true")
    explain.set_defaults(func=_cmd_explain)

    rescore = sub.add_parser("rescore", help="按现有消息重新打分（不读源、不清库）")
    rescore.add_argument("--db", type=Path, help="SQLite 路径")
    rescore.add_argument("--lexicon", type=Path, help="整份替换内置词库 JSON（默认自动叠加用户词库）")
    rescore.add_argument("--json", action="store_true")
    rescore.set_defaults(func=_cmd_rescore)

    lexicon = sub.add_parser("lexicon", help="管理用户自定义词库（叠加在内置词库上）")
    lexicon_sub = lexicon.add_subparsers(dest="lexicon_action", required=True)

    lexicon_list = lexicon_sub.add_parser("list", help="列出用户自定义词条")
    lexicon_list.add_argument("--path", type=Path, help="用户词库 JSON 路径（默认数据库同目录）")
    lexicon_list.add_argument("--json", action="store_true")
    lexicon_list.set_defaults(func=_cmd_lexicon)

    lexicon_path = lexicon_sub.add_parser("path", help="显示用户词库文件路径")
    lexicon_path.add_argument("--path", type=Path, help="用户词库 JSON 路径（默认数据库同目录）")
    lexicon_path.set_defaults(func=_cmd_lexicon)

    lexicon_reset = lexicon_sub.add_parser("reset", help="删除用户词库，恢复默认")
    lexicon_reset.add_argument("--path", type=Path, help="用户词库 JSON 路径（默认数据库同目录）")
    lexicon_reset.add_argument("--json", action="store_true")
    lexicon_reset.set_defaults(func=_cmd_lexicon)

    lexicon_add = lexicon_sub.add_parser("add", help="添加自定义词条或正则")
    lexicon_add.add_argument("terms", nargs="+", help="词条；含空格时请加引号")
    lexicon_add.add_argument("--category", choices=LEXICON_CATEGORIES, default="profanity")
    lexicon_add.add_argument("--regex", action="store_true", help="把词条当作正则表达式")
    lexicon_add.add_argument("--path", type=Path, help="用户词库 JSON 路径（默认数据库同目录）")
    lexicon_add.add_argument("--json", action="store_true")
    lexicon_add.set_defaults(func=_cmd_lexicon)

    lexicon_remove = lexicon_sub.add_parser("remove", help="删除自定义词条或正则")
    lexicon_remove.add_argument("terms", nargs="+", help="词条；含空格时请加引号")
    lexicon_remove.add_argument("--category", choices=LEXICON_CATEGORIES, default="profanity")
    lexicon_remove.add_argument("--regex", action="store_true", help="把词条当作正则表达式")
    lexicon_remove.add_argument("--path", type=Path, help="用户词库 JSON 路径（默认数据库同目录）")
    lexicon_remove.add_argument("--json", action="store_true")
    lexicon_remove.set_defaults(func=_cmd_lexicon)

    serve = sub.add_parser("serve", help="启动本地面板服务（默认 127.0.0.1）")
    serve.add_argument("--db", type=Path, help="SQLite 路径")
    serve.add_argument(
        "--host",
        default="127.0.0.1",
        help="绑定地址，默认 127.0.0.1；Docker 容器内用 0.0.0.0，并配合 RAGE_TOKEN",
    )
    serve.add_argument("--port", type=int, default=0, help="端口，0 表示随机")
    serve.add_argument("--open", action="store_true", help="在浏览器打开完整报告")
    serve.add_argument("--replace", action="store_true", help="忽略已有运行实例，强制启动")
    serve.set_defaults(func=_cmd_serve)

    index = sub.add_parser("index", help="建立本地 embedding 索引（需要 RAGE_EMBED_URL 和模型）")
    index.add_argument("--db", type=Path, help="SQLite 路径")
    index.add_argument("--limit", type=int, default=None, help="只索引最近多少条")
    index.add_argument("--batch", type=int, default=16, help="每次请求多少条")
    index.set_defaults(func=_cmd_index)
    return parser


def main(argv: list[str] | None = None) -> int:
    # Windows pipes can default to a legacy code page that loses conversation text.
    if sys.platform == "win32" and sys.stdout is sys.__stdout__:
        sys.stdout.reconfigure(encoding="utf-8")
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
