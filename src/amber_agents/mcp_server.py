"""Minimal MCP JSON-RPC server over stdio (no third-party SDK required)."""
from __future__ import annotations
import json
import base64
import binascii
import sys
from typing import Any
from .agents import bid_leveling, spec_compliance, vendor_prequalification, schedule_delivery_risk, lead_time_prediction, product_discovery, run_suite
from .document_ingestion import ingest_document
from .vendor_discovery import public_vendor_discovery

def _ingest_tool(arguments: dict[str, Any]) -> dict[str, Any]:
    try:
        content = base64.b64decode(arguments.get("content_base64", ""), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("content_base64 must contain valid base64") from exc
    return ingest_document(arguments.get("filename", ""), content)

TOOLS = [
    ("run_procurement_suite", "Run the connected procurement workflow", run_suite),
    ("bid_leveling", "Compare structured vendor bids against a common scope", bid_leveling),
    ("spec_compliance", "Check submitted product values against explicit requirements", spec_compliance),
    ("vendor_prequalification", "Summarize supplied vendor qualification evidence", vendor_prequalification),
    ("schedule_delivery_risk", "Compare stated delivery dates with the required-on-site date", schedule_delivery_risk),
    ("lead_time_prediction", "Estimate a cited historical lead-time range when comparable completed-order data is supplied", lead_time_prediction),
    ("product_discovery", "Rank source-cited product alternatives supplied in the package against explicit requirements", product_discovery),
    ("public_vendor_discovery", "Search USAspending public federal contract award history by NAICS code; returns unqualified leads", public_vendor_discovery),
    ("ingest_document", "Extract PDF page text or XLSX row values with source locations; uploads are not persisted", _ingest_tool),
]

def handle(msg: dict[str, Any]) -> dict[str, Any] | None:
    method, rid = msg.get("method"), msg.get("id")
    params = msg.get("params") or {}
    def response(result: Any) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": rid, "result": result}
    if method == "notifications/initialized":
        return None
    if method == "initialize":
        return response({"protocolVersion": params.get("protocolVersion", "2024-11-05"),
            "capabilities": {"tools": {}}, "serverInfo": {"name": "amber-procurement-agents", "version": "0.1.0"}})
    if method == "ping":
        return response({})
    if method == "tools/list":
        return response({"tools": [{"name": name, "description": desc,
            "inputSchema": ({"type": "object", "properties": {"filename": {"type": "string"}, "content_base64": {"type": "string"}}, "required": ["filename", "content_base64"]} if name == "ingest_document" else {"type": "object", "properties": {"query": {"type": "object", "properties": {"naics_code": {"type": "string"}, "state": {"type": "string"}, "limit": {"type": "integer"}}, "required": ["naics_code"]}}, "required": ["query"]} if name == "public_vendor_discovery" else {"type": "object", "properties": {"package": {"type": "object"}}, "required": ["package"]})}
            for name, desc, _ in TOOLS]})
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        package = args.get("package", args)
        target = next((fn for tool, _, fn in TOOLS if tool == name), None)
        if target is None:
            return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32602, "message": f"Unknown tool: {name}"}}
        try:
            result = target(args if name == "ingest_document" else args.get("query", {}) if name == "public_vendor_discovery" else package)
            return response({"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}], "structuredContent": result})
        except Exception as exc:
            return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32000, "message": str(exc)}}
    if rid is not None:
        return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "Method not found"}}
    return None

def serve() -> None:
    for line in sys.stdin:
        try:
            message = json.loads(line)
            result = handle(message)
            if result is not None:
                sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
                sys.stdout.flush()
        except Exception as exc:
            sys.stderr.write(f"MCP request error: {exc}\n")

