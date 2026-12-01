"""Opt-in search of public U.S. federal contract award history.

This is a lead-generation signal only. Federal award history does not verify
current capability, licensing, safety, financial standing, or availability.
"""
from __future__ import annotations

import json
import os
import re
import hashlib
from datetime import date
from urllib.error import URLError, HTTPError
from urllib.request import Request, urlopen
from typing import Any

API_URL = "https://api.usaspending.gov/api/v2/search/spending_by_award/"
SOURCE_URL = "https://www.usaspending.gov"
NAICS_PATTERN = re.compile(r"^\d{2,6}$")


class PublicSearchUnavailable(RuntimeError):
    """External search is disabled or unreachable."""


def public_vendor_discovery(query: dict[str, Any]) -> dict[str, Any]:
    """Find recipients with prior federal contract awards in a NAICS code.

    Only the explicit NAICS code and optional state filter leave this process.
    No uploaded documents or package contents are transmitted.
    """
    if os.environ.get("AMBER_OFFLINE", "").strip().lower() in {"1", "true", "yes"}:
        raise PublicSearchUnavailable("Public vendor discovery is disabled by AMBER_OFFLINE")
    naics = str(query.get("naics_code", "")).strip()
    if not NAICS_PATTERN.fullmatch(naics):
        raise ValueError("naics_code must be a 2–6 digit NAICS code")
    state = str(query.get("state", "")).strip().upper()
    if state and not re.fullmatch(r"[A-Z]{2}", state):
        raise ValueError("state must be a two-letter U.S. state code")
    limit = query.get("limit", 25)
    if not isinstance(limit, int) or isinstance(limit, bool):
        raise ValueError("limit must be an integer")
    limit = max(1, min(limit, 100))
    payload = {
        "filters": {
            "award_type_codes": ["A", "B", "C", "D"],
            "naics_codes": {"require": [naics]},
            "time_period": [{"start_date": "2007-10-01", "end_date": date.today().isoformat()}],
        },
        "fields": ["Award ID", "Recipient Name", "Award Amount", "Start Date", "End Date", "Awarding Agency", "naics_code", "generated_internal_id"],
        "page": 1,
        "limit": limit,
        "sort": "Award Amount",
        "order": "desc",
        "spending_level": "awards",
    }
    if state:
        payload["filters"]["recipient_locations"] = [{"country": "USA", "state": state}]
    request = Request(API_URL, data=json.dumps(payload).encode(), headers={
        "Content-Type": "application/json", "User-Agent": "AmberProcurementSpecialists/0.1"
    }, method="POST")
    try:
        with urlopen(request, timeout=12) as response:
            raw = json.load(response)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise PublicSearchUnavailable(f"USAspending public data search failed: {exc}") from exc
    results = raw.get("results", [])
    grouped: dict[str, dict[str, Any]] = {}
    for row in results:
        name = row.get("Recipient Name")
        if not isinstance(name, str) or not name.strip():
            continue
        entry = grouped.setdefault(name, {"company_name": name, "award_count": 0,
            "observed_award_amount_usd": 0.0, "awards": [], "evidence": []})
        amount = row.get("Award Amount")
        entry["award_count"] += 1
        if isinstance(amount, (int, float)) and not isinstance(amount, bool):
            entry["observed_award_amount_usd"] += amount
        award_id = row.get("generated_internal_id") or row.get("Award ID")
        source_url = f"{SOURCE_URL}/award/{award_id}" if award_id else SOURCE_URL
        entry["awards"].append({"award_id": row.get("Award ID"), "amount_usd": amount,
            "start_date": row.get("Start Date"), "end_date": row.get("End Date"),
            "awarding_agency": row.get("Awarding Agency"), "source": {"document": source_url, "location": str(row.get("Award ID", "award record"))}})
    vendors = sorted(grouped.values(), key=lambda v: (-v["award_count"], -v["observed_award_amount_usd"], v["company_name"].casefold()))
    for vendor in vendors:
        vendor["observed_award_amount_usd"] = round(vendor["observed_award_amount_usd"], 2)
        vendor["vendor_id"] = "DISC-" + hashlib.sha256(vendor["company_name"].casefold().encode()).hexdigest()[:12].upper()
        vendor["evidence"] = [{"claim": f"{a['award_id']}: {a['amount_usd']} USD award; {a['awarding_agency'] or 'agency not stated'}; period {a['start_date']} to {a['end_date']}", "source": a["source"]} for a in vendor["awards"]]
        vendor["confidence"] = 0.35
        vendor["confidence_type"] = "low-confidence discovery lead; not a qualification score"
        vendor["human_review_required"] = True
        vendor["qualification_status"] = "unknown"
    return {"agent": "public_vendor_discovery", "source": "USAspending.gov public API",
        "source_url": SOURCE_URL, "query": {"naics_code": naics, "state": state or None, "result_limit": limit},
        "vendors": vendors, "records_returned": len(results),
        "prequalification_handoff": {"vendors": [{"vendor_id": v["vendor_id"], "vendor_name": v["company_name"], "qualification_evidence": []} for v in vendors]},
        "records_truncated_to_limit": raw.get("page_metadata", {}).get("hasNext", False),
        "limitations": ["U.S. federal award recipients only; this is not a complete supplier directory.",
            "Past federal awards do not prove current availability, capability, licensing, safety, financial health, or suitability.",
            "Every lead requires independent identity and prequalification checks.",
            "Only explicit NAICS/state search filters are sent; no package documents are transmitted."],
        "human_review_required": True}
