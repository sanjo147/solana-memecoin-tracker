"""Website for the memecoin agent's results.

    python website.py serve           # http://localhost:8765 on this PC
    python website.py serve --lan     # also reachable from your phone on the same Wi-Fi
    python website.py export DIR      # write a static copy (used by the GitHub Pages workflow)
    python website.py import-brief F  # store an AI brief sent from the PC (used by the workflow)

The page reads two kinds of data, both built from the local database:
    data/latest.json        newest market report, newest AI brief, list of recent hours
    data/run/<id>.json      one hour's market report and AI brief (id like 2026-12-13T17)
"""

from __future__ import annotations

import argparse
import json
import shutil
import socket
import sys
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import config
import storage

WEB_DIR = config.BASE_DIR / "web"
STATIC = {"/": "index.html", "/index.html": "index.html", "/app.js": "app.js", "/style.css": "style.css"}
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".json": "application/json; charset=utf-8"}


def run_id(key: str) -> str:
    return key.replace(" ", "T")[:13]


def key_from_id(rid: str) -> str:
    return rid.replace("T", " ") + ":00" if "T" in rid else rid


def latest_payload() -> dict:
    runs = storage.report_index()
    return {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "market": storage.latest_report("market"),
        "ai": storage.latest_report("ai"),
        "runs": [{"id": run_id(r["key"]), **r} for r in runs],
    }


def run_payload(key: str) -> dict:
    return {"key": key, "market": storage.report(key, "market"), "ai": storage.report(key, "ai")}


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, body: bytes, ctype: str, cache: bool = False) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=300" if cache else "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj) -> None:
        self._send(200, json.dumps(obj, default=str).encode("utf-8"), TYPES[".json"])

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        try:
            if path in STATIC:
                f = WEB_DIR / STATIC[path]
                self._send(200, f.read_bytes(), TYPES[f.suffix])
            elif path == "/data/latest.json":
                self._json(latest_payload())
            elif path.startswith("/data/run/") and path.endswith(".json"):
                rid = path[len("/data/run/"):-len(".json")]
                payload = run_payload(key_from_id(rid))
                if not payload["market"] and not payload["ai"]:
                    self._send(404, b'{"error": "no report for that hour"}', TYPES[".json"])
                else:
                    self._json(payload)
            else:
                self._send(404, b"Not found", "text/plain")
        except Exception as exc:  # keep the server up whatever happens
            self._send(500, f"Server error: {type(exc).__name__}".encode(), "text/plain")

    def log_message(self, fmt, *args) -> None:
        pass  # quiet: this runs in the background


def _lan_ip() -> str | None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))  # no packet is sent; this just picks the LAN interface
            return s.getsockname()[0]
    except OSError:
        return None


def serve(port: int, lan: bool) -> None:
    host = "0.0.0.0" if lan else "127.0.0.1"
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"Website running at http://localhost:{port}")
    if lan and (ip := _lan_ip()):
        print(f"On your phone (same Wi-Fi): http://{ip}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def export(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for name in set(STATIC.values()):
        shutil.copy2(WEB_DIR / name, out / name)
    (out / ".nojekyll").write_text("")
    data = out / "data"
    (data / "run").mkdir(parents=True, exist_ok=True)
    latest = latest_payload()
    (data / "latest.json").write_text(json.dumps(latest, default=str), encoding="utf-8")
    for r in latest["runs"]:
        (data / "run" / f"{r['id']}.json").write_text(json.dumps(run_payload(r["key"]), default=str), encoding="utf-8")
    n = len(latest["runs"])
    print(f"Exported site with {n} hour{'' if n == 1 else 's'} of reports to {out}")


def import_brief(path: Path) -> None:
    if not path.is_file() or not path.read_text(encoding="utf-8").strip():
        print("No AI brief from the PC yet.")
        return
    b = json.loads(path.read_text(encoding="utf-8"))
    storage.save_report(b["key"], "ai", {"html": b["html"]}, created_at=b.get("created_at"))
    print(f"Imported AI brief for {b['key']}")


def main() -> int:
    if sys.stdout is None:  # started with pythonw (background task): no console, so log to a file
        log_dir = config.BASE_DIR / "logs"
        log_dir.mkdir(exist_ok=True)
        sys.stdout = sys.stderr = open(log_dir / "website.log", "w", encoding="utf-8", buffering=1)
    else:
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_serve = sub.add_parser("serve", help="run the website")
    p_serve.add_argument("--port", type=int, default=config.WEB_PORT)
    p_serve.add_argument("--lan", action="store_true", help="allow phones on the same Wi-Fi to connect")
    p_export = sub.add_parser("export", help="write a static copy of the site")
    p_export.add_argument("out", type=Path)
    p_import = sub.add_parser("import-brief", help="store an AI brief sent from the PC (used by the cloud copy)")
    p_import.add_argument("file", type=Path)
    args = parser.parse_args()

    if args.cmd == "serve":
        serve(args.port, args.lan)
    elif args.cmd == "import-brief":
        import_brief(args.file)
    else:
        export(args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
