"""Deterministic procurement specialists.

Agents operate on normalized records, never invent source facts, and preserve
evidence references supplied with each record. Low-evidence conclusions are
explicitly escalated for human review.
"""
from __future__ import annotations

from datetime import date
import math
from typing import Any


def _ref(record: dict[str, Any], field: str | None = None) -> dict[str, str]:
    refs = record.get("sources", {})
    value = refs.get(field) if field else None
    value = value or record.get("source") or record.get("document_source")
    if isinstance(value, dict):
        return {str(k): str(v) for k, v in value.items()}
    if isinstance(value, str):
        return {"document": value}
    return {"document": "unavailable", "location": "unavailable"}


def _input_ref(package: dict[str, Any], location: str) -> dict[str, str]:
    """Reference an absent record to the submitted package, not a built-in sample."""
    manifest = package.get("source_manifest", {}).get("package_record", {})
    document = manifest.get("document") or f"package:{package.get('package_id') or 'submitted_input'}"
    root_location = manifest.get("location", "input record")
    return {"document": document, "location": f"{root_location}; {location}"}


_UNIT_FACTORS: dict[str, tuple[str, float]] = {
    "v": ("voltage", 1.0), "kv": ("voltage", 1000.0),
    "a": ("current", 1.0), "ka": ("current", 1000.0),
    "hz": ("frequency", 1.0), "khz": ("frequency", 1000.0),
    "mm": ("length", .001), "cm": ("length", .01), "m": ("length", 1.0),
    "c": ("temperature", 1.0), "°c": ("temperature", 1.0),
    "kg": ("mass", 1.0), "lb": ("mass", .45359237),
}


def _normalize_unit(value: Any, unit: Any) -> tuple[float, str] | None:
    """Convert a numeric value with a known unit into its canonical SI dimension."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    key = str(unit or "").strip().casefold()
    if key not in _UNIT_FACTORS:
        return None
    dimension, factor = _UNIT_FACTORS[key]
    return float(value) * factor, dimension


def _finding(code: str, text: str, status: str, confidence: float,
             evidence: list[dict[str, Any]], recommendation: str = "") -> dict[str, Any]:
    return {"code": code, "finding": text, "status": status,
            "confidence": round(max(0.0, min(1.0, confidence)), 2),
            "evidence": evidence, "recommendation": recommendation,
            "human_review_required": status in {"uncertain", "needs_review", "deviation", "missing", "unknown", "flag", "at_risk"}}


def spec_compliance(package: dict[str, Any]) -> dict[str, Any]:
    """Check submitted values against explicit requirements using transparent rules."""
    requirements = package.get("requirements", [])
    submittals = package.get("submittals", [])
    findings: list[dict[str, Any]] = []
    known_vendor_ids = {v.get("vendor_id") for v in package.get("vendors", []) if v.get("vendor_id")}
    known_vendor_ids |= {b.get("vendor_id") for b in package.get("bids", []) if b.get("vendor_id")}
    known_vendor_ids |= {s.get("vendor_id") for s in submittals if s.get("vendor_id")}
    vendor_ids: list[str | None] = sorted(known_vendor_ids) or [None]
    for req in requirements:
        req_id = req.get("id", "unknown")
        field = req.get("field")
        expected = req.get("required_value")
        for vendor_id in vendor_ids:
            matches = [s for s in submittals if s.get("requirement_id") == req_id and s.get("vendor_id") == vendor_id]
            if not matches:
                label = f"vendor {vendor_id}" if vendor_id else "the package"
                finding = _finding("SUBMITTAL_MISSING", f"No submittal evidence provided by {label} for {req_id}.",
                    "missing", 0.99, [{"claim": "No matching submittal record in supplied package", "source": _input_ref(package, f"submittals[]; no record for vendor {vendor_id or 'unassigned'}, requirement {req_id}")}],
                    "Request the missing product data before approval.")
                finding["vendor_id"] = vendor_id
                findings.append(finding)
            for sub in matches:
                actual = sub.get("value")
                evidence = [{"claim": f"Requirement: {field} = {expected}", "source": _ref(req)},
                            {"claim": f"Submitted: {field} = {actual}", "source": _ref(sub)}]
                if actual is None:
                    status, confidence, sentence = "uncertain", 0.45, f"Submitted value for {field} is not stated by vendor {sub.get('vendor_id', 'unknown')}."
                elif isinstance(expected, (int, float)) and not isinstance(expected, bool) and isinstance(actual, (int, float)) and not isinstance(actual, bool):
                    op = req.get("operator", "min")
                    req_unit, sub_unit = req.get("unit"), sub.get("unit")
                    if req_unit and sub_unit:
                        left, right = _normalize_unit(expected, req_unit), _normalize_unit(actual, sub_unit)
                        if left is None or right is None or left[1] != right[1]:
                            status, confidence = "uncertain", 0.4
                            sentence = f"Vendor {sub.get('vendor_id', 'unknown')} submitted {field} = {actual} {sub_unit}; could not safely normalize against {expected} {req_unit}."
                        else:
                            ok = right[0] >= left[0] if op == "min" else right[0] <= left[0] if op == "max" else abs(right[0] - left[0]) <= max(abs(left[0]), 1.0) * 1e-9
                            status, confidence = ("compliant", 0.99) if ok else ("deviation", 0.99)
                            sentence = f"Vendor {sub.get('vendor_id', 'unknown')} submitted {field} = {actual} {sub_unit} ({right[0]:g} {left[1]}); requirement is {op} {expected} {req_unit} ({left[0]:g} {left[1]})."
                    else:
                        ok = actual >= expected if op == "min" else actual <= expected if op == "max" else actual == expected
                        status, confidence = ("compliant", 0.99) if ok else ("deviation", 0.99)
                        sentence = f"Vendor {sub.get('vendor_id', 'unknown')} submitted {field} = {actual}; requirement is {op} {expected}."
                else:
                    ok = str(actual).strip().casefold() == str(expected).strip().casefold()
                    status, confidence = ("compliant", 0.98) if ok else ("deviation", 0.97)
                    sentence = f"Vendor {sub.get('vendor_id', 'unknown')} submitted {field} = {actual}; required value is {expected}."
                finding = _finding("SPEC_CHECK", sentence, status, confidence, evidence,
                    "Accept this item." if status == "compliant" else "Ask the design authority to review the deviation or missing value.")
                finding["vendor_id"] = sub.get("vendor_id")
                findings.append(finding)
    counts = {s: sum(f["status"] == s for f in findings) for s in ("compliant", "deviation", "missing", "uncertain")}
    return {"agent": "spec_compliance", "package_id": package.get("package_id"), "findings": findings,
            "summary": counts, "confidence": round(sum(f["confidence"] for f in findings) / max(1, len(findings)), 2),
            "human_review_required": any(f["human_review_required"] for f in findings)}


def bid_leveling(package: dict[str, Any], compliance: dict[str, Any] | None = None) -> dict[str, Any]:
    """Normalize bid totals and expose scope gaps; no automatic award is made."""
    required = {line["id"] for line in package.get("scope", []) if line.get("required", True)}
    bid_rows = []
    for bid in package.get("bids", []):
        covered = {line for line in bid.get("included_scope_ids", [])}
        exclusions = bid.get("exclusions", [])
        missing = sorted(required - covered)
        total = bid.get("total_price")
        vendor_compliance = [f for f in (compliance or {}).get("findings", []) if f.get("vendor_id") == bid.get("vendor_id")]
        issues = []
        evidence = [{"claim": f"Quoted total: {total} {bid.get('currency', package.get('currency', 'USD'))}", "source": _ref(bid, "total_price")}]
        if missing:
            issues.append(f"Required scope not confirmed: {', '.join(missing)}")
            evidence.append({"claim": f"Bid covers scope IDs: {', '.join(sorted(covered)) or 'none stated'}", "source": _ref(bid, "included_scope_ids")})
        for exclusion in exclusions:
            issues.append(f"Exclusion: {exclusion.get('text', 'details not stated')}")
            evidence.append({"claim": exclusion.get("text", "Exclusion reported"), "source": _ref(exclusion)})
        conds = bid.get("qualifications", [])
        for cond in conds:
            issues.append(f"Qualification: {cond.get('text', str(cond))}")
            evidence.append({"claim": cond.get("text", str(cond)), "source": _ref(cond)})
        for check in vendor_compliance:
            if check.get("status") != "compliant":
                issues.append(f"Submittal {check.get('status')}: {check.get('finding')}")
                evidence.extend(check.get("evidence", []))
        currency = bid.get("currency", package.get("currency", "USD"))
        alternates = bid.get("scope_add_alternates", [])
        alternate_by_scope: dict[str, dict[str, Any]] = {}
        invalid_alternates = []
        for alternate in alternates:
            sid = alternate.get("scope_id")
            price = alternate.get("price")
            source = alternate.get("source", {})
            valid = (sid in missing and sid not in alternate_by_scope
                and isinstance(price, (int, float)) and not isinstance(price, bool)
                and math.isfinite(price) and price >= 0
                and alternate.get("currency", currency) == currency
                and isinstance(source, dict)
                and source.get("document") not in (None, "", "unavailable")
                and source.get("location") not in (None, "", "unavailable"))
            if valid:
                alternate_by_scope[sid] = alternate
            else:
                invalid_alternates.append(sid or "unspecified")
        adjustments = []
        for sid in missing:
            alternate = alternate_by_scope.get(sid)
            if alternate:
                adjustments.append({"scope_id": sid, "price": alternate["price"], "currency": currency,
                    "source": alternate["source"], "method": "supplier_quoted_add_alternate"})
                evidence.append({"claim": f"Supplier add alternate for {sid}: {alternate['price']} {currency}", "source": alternate["source"]})
        unresolved_exclusions = [e for e in exclusions if e.get("scope_id") not in alternate_by_scope]
        unpriced_required_scope = sorted(set(missing) - set(alternate_by_scope))
        base_valid = isinstance(total, (int, float)) and not isinstance(total, bool) and math.isfinite(total) and total >= 0
        price_comparable = base_valid and not unpriced_required_scope and not unresolved_exclusions and not invalid_alternates
        common_scope_total = total + sum(a["price"] for a in adjustments) if price_comparable else None
        if invalid_alternates:
            issues.append(f"Invalid or unsupported add-alternate record(s): {', '.join(invalid_alternates)}")
        bid_rows.append({"vendor_id": bid.get("vendor_id"), "vendor_name": bid.get("vendor_name"),
            "total_price": total, "currency": currency,
            "scope_complete_quoted_total": total if base_valid and not missing and not exclusions else None,
            "common_scope_total": common_scope_total,
            "scope_add_adjustments": adjustments,
            "unpriced_required_scope": unpriced_required_scope,
            "unresolved_exclusions": [e.get("text", "details not stated") for e in unresolved_exclusions],
            "price_comparability_status": ("comparable_with_priced_add_alternates" if adjustments else "scope_complete_provisional") if price_comparable else "not_comparable_without_clarification",
            "included_scope_ids": sorted(covered), "unconfirmed_required_scope": missing,
            "exclusions": exclusions, "qualifications": conds,
            "submittal_findings": vendor_compliance,
            "finding": _finding("BID_SCOPE_REVIEW", "Bid requires scope and commercial review." if issues else "No scope gap represented in supplied structured bid.",
                "needs_review" if issues else "clear", 0.96 if issues else 0.85, evidence,
                "Clarify listed scope gaps and exclusions before leveling price." if issues else "Validate the bid against the original document."),
            "source": _ref(bid)})
    ranked = sorted((r for r in bid_rows if isinstance(r["total_price"], (int, float))), key=lambda r: r["total_price"])
    return {"agent": "bid_leveling", "package_id": package.get("package_id"), "currency": package.get("currency"),
        "bids": bid_rows, "lowest_quoted_total_vendor": ranked[0]["vendor_id"] if ranked else None,
        "lowest_comparable_total_vendor": min((r for r in bid_rows if r.get("common_scope_total") is not None), key=lambda r: r["common_scope_total"], default={}).get("vendor_id"),
        "award_recommendation": "pending_suite_checks_and_human_approval", "compliance_input_received": compliance is not None,
        "note": "Raw quotes are not comparable when required scope is missing. Only explicit, cited supplier add-alternates are added; missing prices are never estimated."}


def vendor_prequalification(package: dict[str, Any]) -> dict[str, Any]:
    """Summarize only supplied qualification evidence; absent records remain unknown."""
    results = []
    required_checks = package.get("qualification_checks", [])
    vendor_records = {v.get("vendor_id"): v for v in package.get("vendors", []) if v.get("vendor_id")}
    bid_records = {b.get("vendor_id"): b for b in package.get("bids", []) if b.get("vendor_id")}
    vendor_ids = sorted(set(vendor_records) | set(bid_records))
    for vendor_id in vendor_ids:
        vendor = vendor_records.get(vendor_id)
        profile_missing = vendor is None
        if profile_missing:
            vendor = {"vendor_id": vendor_id, "vendor_name": bid_records[vendor_id].get("vendor_name"), "qualification_evidence": []}
        checks = []
        records = {r.get("check_id"): r for r in vendor.get("qualification_evidence", [])}
        if profile_missing:
            checks.append(_finding("VENDOR_PROFILE_MISSING", f"No qualification profile supplied for vendor {vendor_id}.",
                "unknown", 0.3, [{"claim": "Bid exists but no vendor qualification profile was supplied",
                    "source": _input_ref(package, f"vendors[]; no profile for {vendor_id}")}], "Request vendor qualification records."))
        for req in required_checks:
            record = records.get(req.get("id"))
            if not record:
                checks.append(_finding("QUALIFICATION_UNKNOWN", f"No evidence supplied for {req.get('label', req.get('id'))}.",
                    "unknown", 0.3, [{"claim": "No record supplied", "source": _input_ref(package, f"vendors[{vendor_id}].qualification_evidence; no record for {req.get('id')}")}], "Request current evidence."))
                continue
            value = record.get("status", "unknown")
            status = "pass" if value == "verified" else "flag" if value == "flag" else "unknown"
            checks.append(_finding("QUALIFICATION_CHECK", f"{req.get('label', req.get('id'))}: {value}.", status,
                0.98 if status != "unknown" else 0.4, [{"claim": record.get("detail", value), "source": _ref(record)}],
                "Confirm evidence currency and requirements with procurement." if status != "pass" else ""))
        results.append({"vendor_id": vendor.get("vendor_id"), "vendor_name": vendor.get("vendor_name"),
            "checks": checks, "overall_status": "flag" if any(c["status"] == "flag" for c in checks) else "review" if any(c["status"] == "unknown" for c in checks) else "evidence_passed",
            "human_review_required": any(c["status"] != "pass" for c in checks)})
    return {"agent": "vendor_prequalification", "package_id": package.get("package_id"), "vendors": results}


def schedule_delivery_risk(package: dict[str, Any]) -> dict[str, Any]:
    """Compare stated delivery dates to the package's required-on-site date."""
    required = package.get("required_on_site_date")
    results = []
    deliveries_by_vendor: dict[str, list[dict[str, Any]]] = {}
    for delivery in package.get("deliveries", []):
        if delivery.get("vendor_id"):
            deliveries_by_vendor.setdefault(delivery["vendor_id"], []).append(delivery)
    vendor_ids = sorted({b.get("vendor_id") for b in package.get("bids", []) if b.get("vendor_id")}
        | {v.get("vendor_id") for v in package.get("vendors", []) if v.get("vendor_id")}
        | set(deliveries_by_vendor))
    required_source = _ref(package, "required_on_site_date")
    if required_source.get("document") == "unavailable":
        required_source = _input_ref(package, "required_on_site_date")
    for vendor_id in vendor_ids:
        vendor_deliveries = deliveries_by_vendor.get(vendor_id, [])
        if not vendor_deliveries:
            sentence = f"No delivery commitment was supplied for vendor {vendor_id}."
            finding = _finding("DELIVERY_RECORD_MISSING", sentence, "unknown", 0.3,
                [{"claim": f"Required on-site date: {required}", "source": required_source},
                 {"claim": "No delivery record supplied", "source": _input_ref(package, f"deliveries[]; no record for {vendor_id}")}],
                "Request a dated delivery commitment.")
            results.append({"vendor_id": vendor_id, "item": None, "days_vs_required": None,
                "finding": finding, "human_review_required": True})
        for index, delivery in enumerate(vendor_deliveries):
            promised = delivery.get("promised_date")
            promised_source = _ref(delivery, "promised_date")
            if promised_source.get("document") == "unavailable":
                promised_source = _input_ref(package, f"deliveries[{vendor_id}][{index}].promised_date")
            evidence = [{"claim": f"Required on site: {required}", "source": required_source},
                        {"claim": f"Vendor stated delivery: {promised}", "source": promised_source}]
            try:
                if not required or not promised:
                    raise ValueError("missing date")
                days = (date.fromisoformat(promised) - date.fromisoformat(required)).days
                status, confidence = ("at_risk", 0.99) if days > 0 else ("on_track", 0.96)
                sentence = f"Stated delivery is {days} days after the required-on-site date." if days > 0 else f"Stated delivery is {-days} days before the required-on-site date."
            except (TypeError, ValueError):
                days, status, confidence, sentence = None, "unknown", 0.35, "Required or promised delivery date is missing or invalid."
            results.append({"vendor_id": vendor_id, "item": delivery.get("item"),
                "days_vs_required": days, "finding": _finding("DELIVERY_DATE_CHECK", sentence, status, confidence, evidence,
                    "Confirm recovery options and schedule impact." if status != "on_track" else "Reconfirm milestone as procurement progresses."),
                "human_review_required": status != "on_track"})
    return {"agent": "schedule_delivery_risk", "package_id": package.get("package_id"),
        "required_on_site_date": required, "deliveries": results,
        "human_review_required": any(r["human_review_required"] for r in results)}


def lead_time_prediction(package: dict[str, Any]) -> dict[str, Any]:
    """Estimate an empirical lead-time range from supplied, cited completed orders.

    This is a transparent baseline, not a trained or calibrated forecasting model.
    It abstains when the evidence pool is too small or has invalid records.
    """
    from statistics import median
    from math import floor, ceil

    history = package.get("lead_time_history", [])
    requests = package.get("lead_time_requests", [])
    forecasts = []

    def percentile(values: list[int], fraction: float) -> float:
        ordered = sorted(values)
        pos = (len(ordered) - 1) * fraction
        low, high = floor(pos), ceil(pos)
        return ordered[low] + (ordered[high] - ordered[low]) * (pos - low)

    for request in requests:
        category = request.get("item_category")
        vendor_id = request.get("vendor_id")
        matching = [row for row in history
            if row.get("item_category") == category
            and row.get("status", "completed") == "completed"
            and (vendor_id is None or row.get("vendor_id") == vendor_id)]
        valid = [row for row in matching
            if isinstance(row.get("lead_time_days"), int)
            and not isinstance(row.get("lead_time_days"), bool)
            and row["lead_time_days"] > 0
            and _ref(row).get("document") not in ("unavailable", "")
            and _ref(row).get("location") not in ("unavailable", "")]
        evidence = [{"claim": f"Completed-order lead time: {row['lead_time_days']} days; category {category}; vendor {row.get('vendor_id', 'not specified')}",
            "source": _ref(row)} for row in valid]
        if len(valid) < 10:
            request_source = request.get("source") or _input_ref(package, f"lead_time_requests[{category or 'unspecified'}]")
            evidence.append({"claim": f"Only {len(valid)} valid completed-order records are available; at least 10 are required for a directional interval.", "source": request_source})
            forecasts.append({"item_category": category, "vendor_id": vendor_id,
                "status": "unknown", "estimate_days": None, "p10_days": None, "p90_days": None,
                "sample_size": len(valid), "confidence": 0.2,
                "finding": _finding("LEAD_TIME_INSUFFICIENT_HISTORY",
                    f"Cannot estimate lead time for {category or 'unspecified item'} from {len(valid)} valid records; at least 10 are required.",
                    "unknown", 0.2, evidence, "Collect more comparable completed-order history or request a dated supplier commitment."),
                "human_review_required": True})
            continue
        days = [row["lead_time_days"] for row in valid]
        point = round(median(days), 1)
        lower, upper = round(percentile(days, .1), 1), round(percentile(days, .9), 1)
        # This transparently reflects sample quantity only; it is not calibrated probability.
        confidence = round(min(.75, .45 + .015 * len(valid)), 2)
        forecasts.append({"item_category": category, "vendor_id": vendor_id,
            "status": "directional_historical_range", "estimate_days": point,
            "p10_days": lower, "p90_days": upper, "sample_size": len(valid),
            "confidence": confidence, "confidence_type": "uncalibrated sample-size heuristic",
            "finding": _finding("LEAD_TIME_HISTORICAL_RANGE",
                f"Comparable completed orders had a median lead time of {point} days and an empirical 10th–90th percentile range of {lower}–{upper} days.",
                "needs_review", confidence, evidence,
                "Treat this as historical context, then obtain a current supplier commitment and validate project-specific drivers."),
            "human_review_required": True})
    return {"agent": "lead_time_prediction", "package_id": package.get("package_id"),
        "forecasts": forecasts, "method": "empirical median and 10th/90th percentiles over completed comparable orders",
        "limitations": ["Requires source-cited structured order history.", "Sample-size confidence is not calibrated probability.", "No supplier-specific adjustment is inferred without vendor_id-scoped history."],
        "human_review_required": any(item["human_review_required"] for item in forecasts)}


def product_discovery(package: dict[str, Any]) -> dict[str, Any]:
    """Evaluate supplied alternative products against explicit requirements.

    Candidate discovery/retrieval happens upstream. This specialist only ranks
    package-provided alternatives and cites the exact input evidence used.
    """
    search = package.get("product_search", {})
    requirements = search.get("requirements", [])
    candidates = search.get("candidates", [])
    results = []
    for candidate in candidates:
        checks = []
        evidence = []
        points = 0
        for requirement in requirements:
            field = requirement.get("field")
            expected, actual = requirement.get("required_value"), candidate.get("attributes", {}).get(field)
            req_ref, candidate_ref = _ref(requirement), _ref(candidate, field)
            evidence.extend([{"claim": f"Required {field}: {requirement.get('operator', 'eq')} {expected} {requirement.get('unit', '')}".strip(), "source": req_ref},
                             {"claim": f"Candidate {field}: {actual} {candidate.get('attributes', {}).get(field + '_unit', '')}".strip(), "source": candidate_ref}])
            if (req_ref.get("document") == "unavailable" or req_ref.get("location") == "unavailable"
                or candidate_ref.get("document") == "unavailable" or candidate_ref.get("location") == "unavailable"):
                status, reason = "unknown", "Requirement or candidate evidence lacks a source location."
            elif actual is None:
                status, reason = "unknown", f"Candidate does not state {field}."
            elif isinstance(expected, (int, float)) and not isinstance(expected, bool) and isinstance(actual, (int, float)) and not isinstance(actual, bool):
                left = _normalize_unit(expected, requirement.get("unit")); right = _normalize_unit(actual, candidate.get("attributes", {}).get(field + "_unit", requirement.get("unit")))
                if left is None or right is None or left[1] != right[1]:
                    status, reason = "unknown", f"Could not safely normalize units for {field}."
                else:
                    op = requirement.get("operator", "eq")
                    ok = right[0] >= left[0] if op == "min" else right[0] <= left[0] if op == "max" else abs(right[0] - left[0]) <= max(abs(left[0]), 1.0) * 1e-9
                    status = "match" if ok else "deviation"
                    reason = f"Normalized candidate value {right[0]:g} {left[1]} {'meets' if ok else 'does not meet'} required {op} {left[0]:g} {left[1]}."
            else:
                ok = str(actual).strip().casefold() == str(expected).strip().casefold()
                status, reason = ("match", "Explicit value matches the requirement.") if ok else ("deviation", f"Explicit candidate value {actual!r} differs from required {expected!r}.")
            points += status == "match"
            checks.append({"field": field, "status": status, "reason": reason})
        unresolved = any(c["status"] != "match" for c in checks)
        complete_sources = all(e["source"].get("document") not in ("unavailable", "") and e["source"].get("location") not in ("unavailable", "") for e in evidence)
        score = round(points / max(1, len(requirements)), 2)
        status = "potential_match" if checks and not unresolved and complete_sources else "needs_review" if any(c["status"] == "unknown" for c in checks) else "does_not_meet_all_requirements"
        findings = _finding("PRODUCT_ALTERNATIVE_REVIEW",
            f"{candidate.get('manufacturer', 'Unspecified manufacturer')} {candidate.get('model', 'unspecified model')} scored {score:.0%} against supplied requirements: {status.replace('_', ' ')}.",
            "needs_review", .9 if complete_sources and not unresolved else .4,
            evidence, "A qualified engineer must verify the source documents and approve any substitution.")
        results.append({"candidate_id": candidate.get("candidate_id"), "manufacturer": candidate.get("manufacturer"),
            "model": candidate.get("model"), "status": status, "match_score": score,
            "checks": checks, "finding": findings, "human_review_required": True})
    results.sort(key=lambda row: (-row["match_score"], str(row.get("candidate_id") or "")))
    return {"agent": "product_discovery", "package_id": package.get("package_id"),
        "requested": bool(search), "candidate_source_mode": "provided_records_only",
        "candidates": results, "limitations": ["Does not search the public web or manufacturer catalogues.", "Only source-cited candidate records in the input are evaluated.", "Confidence is a rule-based evidence indicator, not a calibrated probability."],
        "human_review_required": bool(results)}


def run_suite(package: dict[str, Any]) -> dict[str, Any]:
    """Run specialists in a connected workflow and assemble an evidence trail."""
    compliance = spec_compliance(package)
    bids = bid_leveling(package, compliance)
    vendors = vendor_prequalification(package)
    schedule = schedule_delivery_risk(package)
    lead_time = lead_time_prediction(package)
    products = product_discovery(package)
    reviews = []
    for agent_result in (compliance, bids, vendors, schedule):
        for finding in agent_result.get("findings", []):
            if finding.get("human_review_required"):
                reviews.append({"agent": agent_result["agent"], **finding})
        for bid in agent_result.get("bids", []):
            if bid["finding"]["human_review_required"]:
                reviews.append({"agent": agent_result["agent"], "vendor_id": bid["vendor_id"], **bid["finding"]})
        for vendor in agent_result.get("vendors", []):
            reviews.extend({"agent": agent_result["agent"], "vendor_id": vendor["vendor_id"], **c}
                           for c in vendor["checks"] if c["human_review_required"])
        for delivery in agent_result.get("deliveries", []):
            if delivery["human_review_required"]:
                reviews.append({"agent": agent_result["agent"], "vendor_id": delivery["vendor_id"], **delivery["finding"]})
    for forecast in lead_time["forecasts"]:
        if forecast["human_review_required"]:
            reviews.append({"agent": "lead_time_prediction", "vendor_id": forecast.get("vendor_id"), **forecast["finding"]})
    for candidate in products["candidates"]:
        if candidate["human_review_required"]:
            reviews.append({"agent": "product_discovery", "candidate_id": candidate.get("candidate_id"), **candidate["finding"]})
    vendor_ids = sorted({x.get("vendor_id") for x in package.get("bids", []) if x.get("vendor_id")})
    qualification_by_vendor = {v["vendor_id"]: v for v in vendors["vendors"]}
    schedule_by_vendor = {d["vendor_id"]: d for d in schedule["deliveries"]}
    review_by_vendor = []
    for vendor_id in vendor_ids:
        bid = next((b for b in bids["bids"] if b["vendor_id"] == vendor_id), {})
        qualification = qualification_by_vendor.get(vendor_id, {})
        delivery = schedule_by_vendor.get(vendor_id, {})
        review_by_vendor.append({"vendor_id": vendor_id,
            "bid_scope_status": bid.get("price_comparability_status", "no_bid_record"),
            "submittal_statuses": sorted({c["status"] for c in bid.get("submittal_findings", [])}),
            "qualification_status": qualification.get("overall_status", "not_provided"),
            "delivery_status": delivery.get("finding", {}).get("status", "not_provided"),
            "human_review_required": bid.get("finding", {}).get("human_review_required", True)
                or qualification.get("human_review_required", True)
                or delivery.get("human_review_required", True)
                or any(c.get("human_review_required") for c in bid.get("submittal_findings", []))})
    qualified_candidates = []
    for vendor_id in vendor_ids:
        bid = next((b for b in bids["bids"] if b["vendor_id"] == vendor_id), {})
        qualification = qualification_by_vendor.get(vendor_id, {})
        delivery = schedule_by_vendor.get(vendor_id, {})
        checks = bid.get("submittal_findings", [])
        if (bid.get("common_scope_total") is not None
            and qualification.get("overall_status") == "evidence_passed"
            and len(checks) == len(package.get("requirements", []))
            and all(c.get("status") == "compliant" for c in checks)
            and delivery.get("finding", {}).get("status") == "on_track"):
            qualified_candidates.append((bid["common_scope_total"], vendor_id, bid, qualification, delivery, checks))
    recommendation = None
    if qualified_candidates:
        price, vendor_id, bid, qualification, delivery, checks = min(qualified_candidates, key=lambda row: (row[0], row[1]))
        all_confidences = ([c["confidence"] for c in checks]
            + [c["confidence"] for c in qualification.get("checks", [])]
            + [delivery["finding"]["confidence"]])
        evidence = [{"claim": f"Comparable common-scope price: {price} {bid['currency']}", "source": bid["source"]}]
        for adjustment in bid.get("scope_add_adjustments", []):
            evidence.append({"claim": f"Supplier-quoted add alternate for {adjustment['scope_id']}: {adjustment['price']} {adjustment['currency']}", "source": adjustment["source"]})
        for check in checks:
            evidence.extend(check.get("evidence", []))
        for check in qualification.get("checks", []):
            for item in check.get("evidence", []): evidence.append(item)
        evidence.extend(delivery["finding"].get("evidence", []))
        recommendation = {"status": "candidate_for_human_approval", "vendor_id": vendor_id,
            "confidence": round(min(all_confidences), 2) if all_confidences else 0.0,
            "reasons": ["Required scope is included or covered by explicit, source-backed supplier add-alternates.",
                "Every required submittal check passed against the supplied package.",
                "All configured vendor qualification checks have supplied passing evidence.",
                "Stated delivery is on or before the required-on-site date.",
                "Lowest comparable common-scope total among vendors passing these gates."],
            "evidence": evidence, "human_approval_required": True}
    else:
        recommendation = {"status": "no_vendor_met_all_gates", "vendor_id": None, "confidence": 1.0,
            "reasons": ["No vendor has complete scope, passing required submittals and qualification evidence, and an on-track stated delivery date."],
            "evidence": [], "human_approval_required": True}
    return {"schema_version": "1.0", "package_id": package.get("package_id"),
        "workflow": ["spec_compliance", "bid_leveling", "vendor_prequalification", "schedule_delivery_risk", "lead_time_prediction", "product_discovery"],
        "workflow_handoffs": [{"from": "spec_compliance", "to": "bid_leveling", "records_passed": len(compliance["findings"]), "key": "submittal_findings grouped by vendor_id"},
            {"from": ["bid_leveling", "vendor_prequalification", "schedule_delivery_risk"], "to": "package_decision_review", "records_passed": len(vendor_ids), "key": "review_by_vendor"},
            {"from": ["lead_time_prediction", "product_discovery"], "to": "specialist_review", "records_passed": len(lead_time["forecasts"]) + len(products["candidates"]), "key": "evidence-backed advisory forecasts and alternatives"}],
        "specialists": {"spec_compliance": compliance, "bid_leveling": bids,
                        "vendor_prequalification": vendors, "schedule_delivery_risk": schedule,
                        "lead_time_prediction": lead_time, "product_discovery": products},
        "review_by_vendor": review_by_vendor,
        "decision": {"status": "human_review_required" if reviews else "recommendation_ready_for_human_approval" if recommendation["vendor_id"] else "ready_for_human_decision",
            "award": None, "recommendation": recommendation, "human_review_items": reviews,
            "statement": "This system provides evidence-backed procurement analysis; a qualified person makes the award decision."},
        "audit": {"agent_calls": ["spec_compliance", "bid_leveling", "vendor_prequalification", "schedule_delivery_risk", "lead_time_prediction", "product_discovery"],
                  "execution": "local_deterministic_python", "external_model_calls": 0}}

