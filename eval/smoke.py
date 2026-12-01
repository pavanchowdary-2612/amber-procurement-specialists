"""Runtime smoke checks for the HTTP and MCP entry points."""
import json
import sys
import threading
import os
import subprocess
import base64
import os
from unittest.mock import patch
from io import BytesIO
from pathlib import Path
from urllib.request import urlopen, Request
from http.server import ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from amber_agents.cli import Handler  # noqa: E402
from amber_agents.mcp_server import handle  # noqa: E402
from amber_agents.document_ingestion import ingest_document  # noqa: E402
from amber_agents.vendor_discovery import public_vendor_discovery  # noqa: E402

def main():
    package = json.loads((ROOT / "data" / "sample_package.json").read_text(encoding="utf-8"))
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with urlopen(base + "/api/health") as response:
            assert json.load(response)["status"] == "ok"
        with urlopen(base + "/api/sample?case=levelled") as response:
            sample = json.load(response)
            assert sample["package_id"] == "SYNTH-DC-003"
            assert next(b for b in sample["bids"] if b["vendor_id"] == "V-B")["scope_add_alternates"]
        with urlopen(base + "/") as response:
            page = response.read()
            assert b"Check a bid package" in page and b"How to use this demo" in page
        with urlopen(base + "/app.js") as response:
            assert b"View cited source" in response.read()
        with urlopen(base + "/api/source?path=data/source_docs/SYNTH-DC-001-sourcebook.md") as response:
            assert b"fictional demo records" in response.read()
        try:
            urlopen(base + "/api/source?path=data/../../.env")
            raise AssertionError("source endpoint allowed a path outside data/")
        except Exception as exc:
            from urllib.error import HTTPError
            assert isinstance(exc, HTTPError) and exc.code == 404
        req = Request(base + "/api/analyze", data=json.dumps(package).encode(), headers={"Content-Type": "application/json"}, method="POST")
        with urlopen(req) as response:
            payload = json.load(response)
            assert payload["decision"]["status"] == "human_review_required"
        with patch("amber_agents.cli.public_vendor_discovery", return_value={"vendors": [], "human_review_required": True}):
            vendor_request = Request(base + "/api/vendors/search", data=json.dumps({"naics_code": "238210"}).encode(), headers={"Content-Type": "application/json"}, method="POST")
            with urlopen(vendor_request) as response:
                assert json.load(response)["human_review_required"] is True
        initialized = handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}})
        assert initialized["result"]["serverInfo"]["name"] == "amber-procurement-agents"
        listed = handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        assert len(listed["result"]["tools"]) == 9
        called = handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "run_procurement_suite", "arguments": {"package": package}}})
        assert called["result"]["structuredContent"]["package_id"] == package["package_id"]
        levelled = json.loads((ROOT / "data" / "sample_package_levelled.json").read_text(encoding="utf-8"))
        called_lead = handle({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "lead_time_prediction", "arguments": {"package": levelled}}})
        assert called_lead["result"]["structuredContent"]["forecasts"][0]["estimate_days"] == 171.5
        called_products = handle({"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "product_discovery", "arguments": {"package": levelled}}})
        assert called_products["result"]["structuredContent"]["candidates"][0]["status"] == "potential_match"
        class FakeResponse:
            def __enter__(self): return self
            def __exit__(self, *_): return False
            def read(self): return json.dumps({"results": [{"Award ID": "TEST-1", "generated_internal_id": "CONT_AWD_TEST_1", "Recipient Name": "Example Recipient", "Award Amount": 1250, "Start Date": "2024-01-01", "End Date": "2024-12-31", "Awarding Agency": "Test Agency"}], "page_metadata": {"hasNext": False}}).encode()
        with patch("amber_agents.vendor_discovery.urlopen", return_value=FakeResponse()):
            discovered = public_vendor_discovery({"naics_code": "238210", "state": "TX"})
        assert discovered["vendors"][0]["company_name"] == "Example Recipient"
        assert discovered["vendors"][0]["human_review_required"] is True
        assert discovered["vendors"][0]["evidence"][0]["source"]["document"].startswith("https://www.usaspending.gov/award/")
        try:
            public_vendor_discovery({"naics_code": "not-a-code"})
            raise AssertionError("invalid NAICS filter was accepted")
        except ValueError:
            pass
        previous_offline = os.environ.get("AMBER_OFFLINE")
        try:
            os.environ["AMBER_OFFLINE"] = "1"
            try:
                public_vendor_discovery({"naics_code": "238210"})
                raise AssertionError("offline mode allowed outbound vendor search")
            except RuntimeError as exc:
                assert "disabled" in str(exc)
        finally:
            if previous_offline is None: os.environ.pop("AMBER_OFFLINE", None)
            else: os.environ["AMBER_OFFLINE"] = previous_offline
        vendor_tool = next(t for t in listed["result"]["tools"] if t["name"] == "public_vendor_discovery")
        assert "naics_code" in vendor_tool["inputSchema"]["properties"]["query"]["required"]
        with patch("amber_agents.vendor_discovery.urlopen", return_value=FakeResponse()):
            via_mcp = handle({"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "public_vendor_discovery", "arguments": {"query": {"naics_code": "238210"}}}})
        assert via_mcp["result"]["structuredContent"]["vendors"][0]["company_name"] == "Example Recipient"
        try:
            import pymupdf as fitz
            from openpyxl import Workbook
        except ImportError:
            print("SKIP: optional PDF/XLSX ingestion dependencies are not installed")
        else:
            pdf = fitz.open(); page = pdf.new_page(); page.insert_text((72, 72), "Quoted total: USD 842000")
            pdf_bytes = pdf.tobytes(); pdf.close()
            extracted_pdf = ingest_document("bid.pdf", pdf_bytes)
            assert extracted_pdf["pages"][0]["location"] == "Page 1" and "842000" in extracted_pdf["pages"][0]["text"]
            workbook = Workbook(); sheet = workbook.active; sheet.title = "Bid Tab"; sheet.append(["Vendor", "Total"]); sheet.append(["Sample A", 842000])
            xlsx_buffer = BytesIO(); workbook.save(xlsx_buffer); xlsx_bytes = xlsx_buffer.getvalue()
            extracted_xlsx = ingest_document("bid.xlsx", xlsx_bytes)
            assert extracted_xlsx["sheets"][0]["rows"][1]["location"] == "Sheet 'Bid Tab', row 2"
            boundary = "amber-check-boundary"
            body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"bid.xlsx\"\r\nContent-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet\r\n\r\n".encode()
                + xlsx_bytes + f"\r\n--{boundary}--\r\n".encode())
            upload = Request(base + "/api/ingest", data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}, method="POST")
            with urlopen(upload) as response:
                assert json.load(response)["persisted"] is False
            called_ingest = handle({"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "ingest_document", "arguments": {"filename": "bid.xlsx", "content_base64": base64.b64encode(xlsx_bytes).decode()}}})
            assert called_ingest["result"]["structuredContent"]["row_count"] == 2
        env = os.environ.copy(); env["PYTHONPATH"] = str(ROOT / "src")
        messages = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "run_procurement_suite", "arguments": {"package": package}}},
        ]
        proc = subprocess.run([sys.executable, "-m", "amber_agents.cli", "mcp"], input="\n".join(json.dumps(m) for m in messages) + "\n", text=True, capture_output=True, env=env, cwd=ROOT, timeout=10, check=True)
        responses = [json.loads(line) for line in proc.stdout.splitlines()]
        assert len(responses) == 3 and responses[2]["result"]["structuredContent"]["package_id"] == package["package_id"]
        from amber_agents.agents import spec_compliance as _spec_compliance
        unit_pkg = {
            "requirements": [{"id": "R-U1", "field": "voltage", "operator": "eq", "required_value": 480, "unit": "V", "source": {"document": "data/sample_package.json", "location": "req"}}],
            "submittals": [
                {"vendor_id": "V-OK", "requirement_id": "R-U1", "value": 0.48, "unit": "kV", "source": {"document": "data/sample_package.json", "location": "sub1"}},
                {"vendor_id": "V-BAD-UNIT", "requirement_id": "R-U1", "value": 480, "unit": "kg", "source": {"document": "data/sample_package.json", "location": "sub2"}},
            ],
        }
        unit_findings = {f["vendor_id"]: f["status"] for f in _spec_compliance(unit_pkg)["findings"]}
        assert unit_findings == {"V-OK": "compliant", "V-BAD-UNIT": "uncertain"}
        print("PASS: HTTP, PDF/XLSX extraction, standalone specialist tools, unit normalization, and MCP stdio initialize/list/call")
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=2)

if __name__ == "__main__": main()

