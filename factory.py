#!/usr/bin/env python3
"""Run public samples or serve the local dashboard with an optional model client."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

from client import APIError, Client, evaluate
from samples import CASES, DEFAULT, FLOORS, Exercise, validate
from scenario import HOSTS, LINKS, PEAKS, STORES, scenario, summarize

ROOT = Path(__file__).resolve().parent


def run(case, config, client=None, turns=10):
    if not __debug__:
        raise RuntimeError("Accounting checks require Python without -O")
    desk = Exercise(case, config)
    if client:
        return dict(evaluate(desk, client, turns), mode="api", config=desk.config)
    started = time.monotonic()
    candidates = {"sizing": HOSTS, "control": (0, *FLOORS), "audit": (0,)}[case]
    for value in candidates:
        desk.call("inspect", value)
    desk.call("submit", desk.reference())
    return dict(desk.result, mode="reference", config=desk.config,
                wall_s=round(time.monotonic() - started, 3))


def verify():
    lines = (ROOT / "SHA256SUMS").read_text().splitlines()
    for line in lines:
        digest, path = line.split("  ", 1)
        if hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != digest:
            raise SystemExit("Checksum failed for " + path)
    print("Checked", len(lines), "files")


def serve(port, client, turns, initial, case):
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import webbrowser

    assets = {"/": ("index.html", "text/html"), "/index.html": ("index.html", "text/html"),
              "/grid.json": ("grid.json", "application/json"), "/app.js": ("app.js", "text/javascript"),
              "/style.css": ("style.css", "text/css"), "/icon.svg": ("icon.svg", "image/svg+xml")}
    assets.update({f"/site-{n}.webp": (f"site-{n}.webp", "image/webp") for n in HOSTS})
    assets["/leaderboard.json"] = ("leaderboard.json", "application/json")
    for lang in ("en", "zh", "ja", "es", "fr"):
        for page in ("/", "/index.html"):
            assets[page + "?lang=" + lang] = assets[page]
    assets["/i18n.js"] = ("i18n.js", "text/javascript")
    assets["/instruments.js"] = ("instruments.js", "text/javascript")
    for path in ("/app.js", "/instruments.js", "/i18n.js", "/style.css", "/icon.svg", "/leaderboard.json"):
        assets[path + "?v=1.4.1"] = assets[path]
    address = "127.0.0.1:" + str(port)
    origin = "http://" + address

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, status, obj, mime="application/json"):
            body = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; "
                             "style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.headers.get("Host") != address:
                return self.send(403, {})
            if self.path == "/status":
                return self.send(200, dict(api=bool(client), turns=turns, config=initial, case=case))
            if self.path not in assets:
                return self.send(404, {})
            name, mime = assets[self.path]
            self.send(200, (ROOT / "docs" / name).read_bytes(), mime)

        def do_POST(self):
            if (self.headers.get("Host") != address or self.headers.get("Origin") != origin
                    or self.headers.get("Content-Type") != "application/json"
                    or self.headers.get("X-Factory") != "sample" or self.path != "/evaluate"):
                return self.send(403, {})
            try:
                length = int(self.headers["Content-Length"])
                if not 0 < length < 1024:
                    raise ValueError
                obj = json.loads(self.rfile.read(length))
                if (set(obj) != {"case", "config", "mode"} or obj["case"] not in CASES
                        or obj["mode"] not in ("reference", "api") or type(obj["config"]) is not dict):
                    raise ValueError
                validate(obj["config"])
            except (TypeError, KeyError, ValueError, RecursionError):
                return self.send(400, dict(error="Invalid sample or simulation settings"))
            if obj["mode"] == "api" and not client:
                return self.send(409, dict(error="Restart with --api to enable a model"))
            try:
                result = run(obj["case"], obj["config"], client if obj["mode"] == "api" else None, turns)
            except APIError as exc:
                return self.send(502, dict(error=str(exc)))
            except Exception:
                return self.send(500, dict(error="Sample replay failed. No score recorded."))
            self.send(200, result)

    with HTTPServer(("127.0.0.1", port), Handler) as httpd:
        print(origin, "·", "API enabled" if client else "offline", flush=True)
        if sys.stdout.isatty():
            webbrowser.open(origin + ("#evaluate" if client else ""))
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


def main():
    p = argparse.ArgumentParser(description=__doc__)
    action = p.add_mutually_exclusive_group()
    action.add_argument("--serve", action="store_true", help="Local dashboard at 127.0.0.1")
    action.add_argument("--verify", action="store_true", help="Verify release checksums")
    action.add_argument("--simulate", action="store_true", help="Print one full replay as JSON")
    p.add_argument("--api", action="store_true", help="Opt in to provider requests using host environment")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--turns", type=int, default=10, help="Maximum paid requests per public sample")
    p.add_argument("--case", choices=(*CASES, "all"), default="sizing")
    for name, choices in zip(DEFAULT, (HOSTS, PEAKS, LINKS, STORES)):
        p.add_argument("--" + name, type=type(DEFAULT[name]), default=DEFAULT[name], choices=choices)
    args = p.parse_args()
    if not __debug__ or args.turns < 1 or not 1 <= args.port <= 65535:
        p.error("Run without -O and use a valid port and positive turn allowance")
    if args.verify:
        return verify()
    cfg = {k: getattr(args, k) for k in DEFAULT}
    if args.simulate:
        print(json.dumps(summarize(scenario(**cfg))))
        return
    if args.api and sys.stdin.isatty() and sys.stdout.isatty():
        import os
        import getpass
        if not os.getenv("OPENAI_MODEL"):
            if not os.getenv("OPENAI_BASE_URL"):
                url = input("Chat Completions base URL [https://api.openai.com/v1] ").strip()
                if url:
                    os.environ["OPENAI_BASE_URL"] = url
            os.environ["OPENAI_MODEL"] = input("Model ID: ").strip()
        if not os.getenv("OPENAI_API_KEY"):
            from urllib.parse import urlsplit
            host = urlsplit(os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")).hostname
            if host not in ("127.0.0.1", "localhost", "::1"):
                os.environ["OPENAI_API_KEY"] = getpass.getpass("API key for %s (hidden): " % host)
    client = Client() if args.api else None
    if args.api:
        import os
        os.environ.pop("OPENAI_API_KEY", None)
    if args.serve:
        return serve(args.port, client, args.turns, cfg, "sizing" if args.case == "all" else args.case)
    for case in CASES if args.case == "all" else (args.case,):
        print(json.dumps(run(case, cfg, client, args.turns)), flush=True)


if __name__ == "__main__":
    try:
        main()
    except APIError as exc:
        sys.exit(str(exc))
