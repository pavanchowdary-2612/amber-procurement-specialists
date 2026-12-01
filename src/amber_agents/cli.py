from __future__ import annotations
import argparse
import json
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs, unquote
from .agents import run_suite
from .mcp_server import serve
from .document_ingestion import ingest_document, MAX_FILE_BYTES
from .vendor_discovery import public_vendor_discovery, PublicSearchUnavailable

ROOT = Path(__file__).resolve().parents[2]

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print("HTTP", fmt % args)
    def _send(self, status, body, content_type="application/json; charset=utf-8"):
        encoded = body.encode("utf-8") if isinstance(body, str) else json.dumps(body, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(status); self.send_header("Content-Type", content_type); self.send_header("Content-Length", str(len(encoded))); self.end_headers(); self.wfile.write(encoded)
    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/health": return self._send(200, {"status": "ok", "execution": "local_deterministic_python"})
        if path == "/api/sample":
            case = parse_qs(parsed.query).get("case", ["risk"])[0]
            filename = {"clean": "sample_package_clean.json", "levelled": "sample_package_levelled.json"}.get(case, "sample_package.json")
            return self._send(200, json.loads((ROOT / "data" / filename).read_text(encoding="utf-8")))
        if path == "/api/source":
            requested = unquote(parse_qs(parsed.query).get("path", [""])[0]).replace("\\", "/")
            data_root = (ROOT / "data").resolve()
            target = (ROOT / requested).resolve()
            if not requested.startswith("data/") or not target.is_relative_to(data_root) or not target.is_file():
                return self._send(404, {"error": "Source not found"})
            content_type = "application/json; charset=utf-8" if target.suffix == ".json" else "text/markdown; charset=utf-8"
            return self._send(200, target.read_text(encoding="utf-8"), content_type)
        if path in ("/", "/index.html"):
            return self._send(200, (ROOT / "web" / "index.html").read_text(encoding="utf-8"), "text/html; charset=utf-8")
        if path == "/app.js": return self._send(200, (ROOT / "web" / "app.js").read_text(encoding="utf-8"), "text/javascript; charset=utf-8")
        if path == "/style.css": return self._send(200, (ROOT / "web" / "style.css").read_text(encoding="utf-8"), "text/css; charset=utf-8")
        return self._send(404, {"error": "Not found"})
    def do_POST(self):
        path = urlparse(self.path).path
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if path == "/api/vendors/search":
                if size > 16_384: return self._send(413, {"error": "Search request exceeds 16 KB"})
                query = json.loads(self.rfile.read(size))
                return self._send(200, public_vendor_discovery(query))
            if path == "/api/ingest":
                if size > MAX_FILE_BYTES + 65536: return self._send(413, {"error": "Upload exceeds 15 MB limit"})
                content_type = self.headers.get("Content-Type", "")
                if not content_type.lower().startswith("multipart/form-data;"):
                    return self._send(415, {"error": "Upload must use multipart/form-data"})
                envelope = (f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n").encode() + self.rfile.read(size)
                message = BytesParser(policy=policy.default).parsebytes(envelope)
                files = [(part.get_filename(), part.get_payload(decode=True)) for part in message.iter_parts() if part.get_filename()]
                if len(files) != 1 or not files[0][1]: return self._send(400, {"error": "Provide exactly one non-empty file"})
                return self._send(200, ingest_document(files[0][0], files[0][1]))
            if path != "/api/analyze": return self._send(404, {"error": "Not found"})
            if size > 2_000_000: return self._send(413, {"error": "Request exceeds 2 MB"})
            package = json.loads(self.rfile.read(size))
            result = run_suite(package)
            return self._send(200, result)
        except PublicSearchUnavailable as exc: return self._send(503, {"error": str(exc)})
        except (json.JSONDecodeError, UnicodeDecodeError): return self._send(400, {"error": "Body must be valid UTF-8 JSON"})
        except Exception as exc: return self._send(422, {"error": str(exc)})

def main():
    parser = argparse.ArgumentParser(description="Amber construction procurement specialists")
    parser.add_argument("command", choices=["serve", "mcp"], nargs="?", default="serve")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if args.command == "mcp": return serve()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Amber Procurement Agents: http://{args.host}:{args.port}")
    try: server.serve_forever()
    except KeyboardInterrupt: print("Stopping server")
    finally: server.server_close()

if __name__ == "__main__": main()

