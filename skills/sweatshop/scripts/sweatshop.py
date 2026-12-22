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


def agent_id(value):
    if not re.fullmatch(r"[\w-]{1,64}", value):
        raise argparse.ArgumentTypeError("ID 只能用文字、数字、下划线和连字符，最长 64 个字符")
    return value


def report(root, args):
    if (args.done is None) != (args.total is None):
        sys.exit("--done 和 --total 要一起传")
    if args.total is not None and not (args.total > 0 and 0 <= args.done <= args.total):
        sys.exit("需要满足 0 <= done <= total，且 total > 0")
    entry = {"time": time.time(), "status": args.status}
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
    agents = root / "agents"
    agents.mkdir(parents=True, exist_ok=True)
    # One file per agent, one append per report: parallel agents never rewrite each other.
    with open(agents / f"{args.id}.jsonl", "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print(f"已记录 {args.id}: {args.status}")


def load(root):
    result = []
    for path in sorted((root / "agents").glob("*.jsonl")):
        history = []
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                history.append(json.loads(line))
            except json.JSONDecodeError:
                continue  # a line still being written shows up on the next poll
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


def status(root):
    agents = load(root)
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
    add.add_argument("--status", choices=STATUSES, default="working")
    for flag in ("--name", "--task", "--note", "--snapshot"):
        add.add_argument(flag)
    add.add_argument("--done", type=int)
    add.add_argument("--total", type=int)
    commands.add_parser("status", help="文字版状态")
    run = commands.add_parser("serve", help="启动本机面板")
    run.add_argument("--port", type=int, default=8765)
    wipe = commands.add_parser("clear", help="清空记录")
    wipe.add_argument("--yes", action="store_true")
    args = parser.parse_args()
    root = args.dir.resolve()
    if args.command == "report":
        report(root, args)
    elif args.command == "status":
        status(root)
    elif args.command == "serve":
        serve(root, args.port)
    else:
        clear(root, args.yes)


if __name__ == "__main__":
    main()
