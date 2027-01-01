#!/usr/bin/env python3
"""Sweatshop: a local office dashboard for parallel agents. Standard library only."""
import argparse
import json
import re
import shutil
import sys
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

STATUSES = ("working", "blocked", "done", "failed")
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
               ".webp": "image/webp", ".gif": "image/gif"}
PAGE = Path(__file__).resolve().parent.parent / "assets" / "office.html"
STALE_SECONDS = 300
HISTORY_LIMIT = 50  # keep polling cheap when an agent reports often


def agent_id(value):
    if not re.fullmatch(r"[\w-]{1,64}", value):
        raise argparse.ArgumentTypeError("ID 只能用文字、数字、下划线和连字符，最长 64 个字符")
    return value


def last_status(root, ident):
    path = root / "agents" / f"{ident}.jsonl"
    if not path.is_file():
        return None
    history = read_history(path)
    return history[-1]["status"] if history else None


def append(root, ident, entry):
    agents = root / "agents"
    agents.mkdir(parents=True, exist_ok=True)
    # One file per agent, one append per report: parallel agents never rewrite each other.
    with open(agents / f"{ident}.jsonl", "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


def report(root, args):
    if (args.done is None) != (args.total is None):
        sys.exit("--done 和 --total 要一起传")
    if args.total is not None and not (args.total > 0 and 0 <= args.done <= args.total):
        sys.exit("需要满足 0 <= done <= total，且 total > 0")
    entry = {"time": time.time(), "status": args.status or last_status(root, args.id) or "working"}
    for key in ("name", "task", "note", "done", "total"):
        if getattr(args, key) is not None:
            entry[key] = getattr(args, key)
    if args.snapshot:
        source = Path(args.snapshot)
        if source.suffix.lower() not in IMAGE_TYPES or not source.is_file():
            sys.exit(f"截图不存在或格式不支持: {source}")
        shots = root / "snapshots"
        shots.mkdir(parents=True, exist_ok=True)
        filename = uuid.uuid4().hex + source.suffix.lower()
        shutil.copyfile(source, shots / filename)
        entry["snapshot"] = filename
    append(root, args.id, entry)
    print(f"已记录 {args.id}: {entry['status']}")


def own_command(root):
    return f'"{sys.executable}" "{Path(__file__).resolve()}" --dir "{root}"'


def hook(root):
    """Handle a SubagentStart or SubagentStop event from Claude Code or Codex (JSON on stdin)."""
    event = json.load(sys.stdin)
    ident = re.sub(r"[^\w-]", "-", str(event["agent_id"]))[:64]
    kind = event.get("agent_type") or "agent"
    if event.get("hook_event_name") == "SubagentStart":
        append(root, ident, {"time": time.time(), "status": "working",
                             "name": f"{kind} {ident[-4:]}", "note": "已开工（自动登记）"})
        context = (
            f"A local progress dashboard is watching this run. Your desk ID is {ident}. "
            "At your first step, after each finished step, and when blocked, run:\n"
            f'{own_command(root)} report {ident} --name "<short task name>" --note "<what you just finished, what is next>"\n'
            "Add --done N --total M only if the steps are countable, --status blocked or failed when true, "
            "and --snapshot <image path> when there is something to see. Never invent progress. "
            "If the command fails, carry on with your task.")
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "SubagentStart",
                                                 "additionalContext": context}}, ensure_ascii=False))
    elif event.get("hook_event_name") == "SubagentStop":
        # Stopping is not succeeding: keep a failure or block the agent reported itself.
        previous = last_status(root, ident)
        message = " ".join((event.get("last_assistant_message") or "").split())
        append(root, ident, {"time": time.time(),
                             "status": previous if previous in ("blocked", "failed") else "done",
                             "note": "已结束（自动登记）" + (f"：{message[:200]}" if message else "")})


def hooks_config(root):
    handler = [{"hooks": [{"type": "command", "command": own_command(root) + " hook", "timeout": 10}]}]
    print(json.dumps({"hooks": {"SubagentStart": handler, "SubagentStop": handler}}, ensure_ascii=False, indent=2))


def read_history(path):
    history = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            history.append(json.loads(line))
        except json.JSONDecodeError:
            continue  # a line still being written shows up on the next poll
    return history


def load(root):
    result = []
    for path in sorted((root / "agents").glob("*.jsonl")):
        history = read_history(path)[-HISTORY_LIMIT:]
        if not history:
            continue
        agent = {"id": path.stem, "name": path.stem, "task": ""}
        for entry in history:
            for key in ("name", "task", "done", "total"):
                if key in entry:
                    agent[key] = entry[key]
        agent.update(status=history[-1]["status"], started=history[0]["time"],
                     updated=history[-1]["time"], history=history)
        agent["stale"] = (agent["status"] == "working"
                          and time.time() - agent["updated"] > STALE_SECONDS)
        result.append(agent)
    return sorted(result, key=lambda item: item["started"])


def status(root, limit=None):
    """Print every agent, or only the most recently updated ones."""
    agents = load(root)
    if limit:
        agents = agents[:limit]
    if not agents:
        print("办公室还没有人")
    for agent in agents:
        progress = f" {agent['done']}/{agent['total']}" if "total" in agent else ""
        quiet = "（没动静）" if agent["stale"] else ""
        note = agent["history"][-1].get("note", "")
        print(f"[{agent['status']}{quiet}]{progress} {agent['name']}: {note or agent['task']}")


def make_handler(root):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, code, kind, body):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            # Refuse other host names so a website cannot reach this through DNS rebinding.
            if self.headers.get("Host", "").rsplit(":", 1)[0] not in ("127.0.0.1", "localhost"):
                return self.reply(403, "text/plain", b"forbidden")
            path = unquote(urlsplit(self.path).path)
            if path == "/":
                return self.reply(200, "text/html; charset=utf-8", PAGE.read_bytes())
            if path == "/api/agents":
                body = json.dumps({"now": time.time(), "agents": load(root)}, ensure_ascii=False)
                return self.reply(200, "application/json; charset=utf-8", body.encode())
            match = re.fullmatch(r"/snapshots/([0-9a-f]{32}(\.\w+))", path)
            if match and match[2] in IMAGE_TYPES:
                image = root / "snapshots" / match[1]
                if image.is_file():
                    return self.reply(200, IMAGE_TYPES[match[2]], image.read_bytes())
            self.reply(404, "text/plain", b"not found")

        def log_message(self, *args):
            pass

    return Handler


def serve(root, port):
    for candidate in range(port, port + 20):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", candidate), make_handler(root))
            break
        except OSError:
            continue
    else:
        sys.exit("附近 20 个端口都被占用了，用 --port 换一个")
    print(f"办公室已开门: http://127.0.0.1:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def remove(root, ident):
    """Delete one agent's reports."""
    path = root / "agents" / f"{ident}.jsonl"
    if not path.is_file():
        sys.exit(f"没有这个工位: {ident}")
    path.unlink()
    print(f"已移除 {ident}")


def clear(root, confirmed):
    if not confirmed:
        sys.exit("这会删除所有汇报记录和截图副本。确认请加 --yes")
    for name in ("agents", "snapshots"):
        shutil.rmtree(root / name, ignore_errors=True)
    print("已清空")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, default=Path(".sweatshop"), help="数据目录")
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("report", help="登记工位或汇报进度")
    add.add_argument("id", type=agent_id)
    add.add_argument("--status", choices=STATUSES, help="不传就沿用上一次的状态")
    for flag in ("--name", "--task", "--note", "--snapshot"):
        add.add_argument(flag)
    add.add_argument("--done", type=int)
    add.add_argument("--total", type=int)
    show = commands.add_parser("status", help="文字版状态")
    show.add_argument("--limit", type=int, help="只显示最近更新的 N 个工位")
    drop = commands.add_parser("remove", help="移除一个工位的记录")
    drop.add_argument("id")
    commands.add_parser("hook", help="供子 agent 钩子调用，从标准输入读事件")
    commands.add_parser("hooks-config", help="打印自动登记用的钩子配置")
    run = commands.add_parser("serve", help="启动本机面板")
    run.add_argument("--port", type=int, default=8765)
    wipe = commands.add_parser("clear", help="清空记录")
    wipe.add_argument("--yes", action="store_true")
    args = parser.parse_args()
    root = args.dir.resolve()
    if args.command == "report":
        report(root, args)
    elif args.command == "status":
        status(root, args.limit)
    elif args.command == "remove":
        remove(root, args.id)
    elif args.command == "hook":
        try:
            hook(root)
        except Exception as error:  # a dashboard problem must never disturb the agent
            print(f"sweatshop hook: {error}", file=sys.stderr)
    elif args.command == "hooks-config":
        hooks_config(root)
    elif args.command == "serve":
        serve(root, args.port)
    else:
        clear(root, args.yes)


if __name__ == "__main__":
    main()
