"""Small transparent acceptance evaluation over a labeled synthetic package."""
from __future__ import annotations
import json
import sys
import copy
from pathlib import Path
from datetime import datetime, timezone
from time import perf_counter
from collections.abc import Mapping

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from amber_agents.agents import run_suite  # noqa: E402

def main() -> int:
    package = json.loads((ROOT / "data" / "sample_package.json").read_text(encoding="utf-8"))
    expected = json.loads((ROOT / "eval" / "expected.json").read_text(encoding="utf-8"))
    run_at = datetime.now(timezone.utc).isoformat()
    for _ in range(10):
        run_suite(package)  # warm-up; excluded from measurements
    samples = []
    result = None
    for _ in range(200):
        before = perf_counter()
        result = run_suite(package)
        samples.append(perf_counter() - before)
    elapsed = sum(samples)
    ordered = sorted(samples)
    findings = []
    def collect(value):
        if isinstance(value, Mapping):
            if {"code", "finding", "status", "confidence", "evidence"}.issubset(value):
                findings.append(value)
            for child in value.values(): collect(child)
        elif isinstance(value, list):
            for child in value: collect(child)
    collect(result)
    def source_ok(e):
        source = e.get("source", {})
        doc, location = source.get("document"), source.get("location")
        return bool(doc not in (None, "", "unavailable") and location not in (None, "", "unavailable")
            and (not str(doc).startswith("data/") or (ROOT / doc).is_file()))
    sourced = sum(bool(f.get("evidence")) and all(source_ok(e) for e in f["evidence"]) for f in findings)
    clean_package = json.loads((ROOT / "data" / "sample_package_clean.json").read_text(encoding="utf-8"))
    clean_result = run_suite(clean_package)
    missing_package = copy.deepcopy(package)
    missing_package["submittals"] = [s for s in missing_package["submittals"] if not (s["vendor_id"] == "V-A" and s["requirement_id"] == "R-03")]
    missing_package["vendors"] = [v for v in missing_package["vendors"] if v["vendor_id"] != "V-C"]
    missing_package["deliveries"] = [d for d in missing_package["deliveries"] if d["vendor_id"] != "V-A"]
    missing_result = run_suite(missing_package)
    levelled_package = json.loads((ROOT / "data" / "sample_package_levelled.json").read_text(encoding="utf-8"))
    levelled_result = run_suite(levelled_package)
    levelled_b = next(b for b in levelled_result["specialists"]["bid_leveling"]["bids"] if b["vendor_id"] == "V-B")
    lead_time = levelled_result["specialists"]["lead_time_prediction"]["forecasts"][0]
    product_candidates = levelled_result["specialists"]["product_discovery"]["candidates"]
    insufficient_history = copy.deepcopy(levelled_package)
    insufficient_history["lead_time_history"] = insufficient_history["lead_time_history"][:9]
    insufficient_result = run_suite(insufficient_history)
    actual = {
        "bid_count": len(result["specialists"]["bid_leveling"]["bids"]),
        "lowest_quote_vendor": result["specialists"]["bid_leveling"]["lowest_quoted_total_vendor"],
        "scope_gap_vendors": sorted(b["vendor_id"] for b in result["specialists"]["bid_leveling"]["bids"] if b["unconfirmed_required_scope"]),
        "spec_deviation_count": result["specialists"]["spec_compliance"]["summary"]["deviation"],
        "spec_missing_or_uncertain_count": result["specialists"]["spec_compliance"]["summary"]["missing"] + result["specialists"]["spec_compliance"]["summary"]["uncertain"],
        "vendor_flag_ids": sorted(v["vendor_id"] for v in result["specialists"]["vendor_prequalification"]["vendors"] if v["overall_status"] == "flag"),
        "unknown_qualification_count": sum(c["status"] == "unknown" for v in result["specialists"]["vendor_prequalification"]["vendors"] for c in v["checks"]),
        "delivery_risk_ids": sorted(d["vendor_id"] for d in result["specialists"]["schedule_delivery_risk"]["deliveries"] if d["finding"]["status"] == "at_risk"),
        "unknown_delivery_count": sum(d["finding"]["status"] == "unknown" for d in result["specialists"]["schedule_delivery_risk"]["deliveries"]),
        "vendor_b_scope_complete_price": next(b["scope_complete_quoted_total"] for b in result["specialists"]["bid_leveling"]["bids"] if b["vendor_id"] == "V-B"),
        "compliance_handoff_count": result["workflow_handoffs"][0]["records_passed"],
        "review_by_vendor_count": len(result["review_by_vendor"]),
        "award_decision_is_deferred": result["decision"]["award"] is None,
        "all_findings_have_source": bool(findings) and sourced == len(findings),
        "source_artifacts_exist": all(source_ok(e) for f in findings for e in f.get("evidence", [])),
        "decision_requires_human": result["decision"]["status"] == "human_review_required",
        "clean_case_recommendation_vendor": clean_result["decision"]["recommendation"]["vendor_id"],
        "clean_case_no_review_queue": len(clean_result["decision"]["human_review_items"]) == 0,
        "clean_case_recommendation_requires_human_approval": clean_result["decision"]["recommendation"]["human_approval_required"],
        "clean_case_recommendation_evidence_exists": all((ROOT / item["source"]["document"]).is_file()
            for item in clean_result["decision"]["recommendation"]["evidence"]),
        "missing_case_submittal_flagged_for_vendor_a": any(f.get("code") == "SUBMITTAL_MISSING" and f.get("vendor_id") == "V-A" for f in missing_result["specialists"]["spec_compliance"]["findings"]),
        "missing_case_vendor_profile_flagged_for_c": any(c.get("code") == "VENDOR_PROFILE_MISSING" for v in missing_result["specialists"]["vendor_prequalification"]["vendors"] if v["vendor_id"] == "V-C" for c in v["checks"]),
        "missing_case_delivery_flagged_for_a": any(d.get("finding", {}).get("code") == "DELIVERY_RECORD_MISSING" and d.get("vendor_id") == "V-A" for d in missing_result["specialists"]["schedule_delivery_risk"]["deliveries"]),
        "missing_case_requires_human_review": missing_result["decision"]["status"] == "human_review_required",
        "levelled_case_vendor_b_common_total": levelled_b["common_scope_total"],
        "levelled_case_lowest_comparable_vendor": levelled_result["specialists"]["bid_leveling"]["lowest_comparable_total_vendor"],
        "levelled_case_recommendation_vendor": levelled_result["decision"]["recommendation"]["vendor_id"],
        "levelled_case_award_deferred": levelled_result["decision"]["award"] is None,
        "levelled_case_alternate_sources_exist": len(levelled_b["scope_add_adjustments"]) == 2 and all(
            (ROOT / a["source"]["document"]).is_file() and a["source"].get("location") for a in levelled_b["scope_add_adjustments"]),
        "levelled_case_lead_time_n": lead_time["sample_size"],
        "levelled_case_lead_time_estimate": lead_time["estimate_days"],
        "levelled_case_lead_time_human_review": lead_time["human_review_required"],
        "levelled_product_candidate_order": [c["candidate_id"] for c in product_candidates],
        "levelled_product_first_status": product_candidates[0]["status"],
        "levelled_product_second_status": product_candidates[1]["status"],
        "levelled_product_needs_engineer_review": all(c["human_review_required"] and c["finding"]["evidence"] for c in product_candidates),
        "levelled_product_citations_exist": all(source_ok(item) for c in product_candidates for item in c["finding"]["evidence"]),
        "insufficient_lead_time_history_abstains": insufficient_result["specialists"]["lead_time_prediction"]["forecasts"][0]["status"] == "unknown" and insufficient_result["specialists"]["lead_time_prediction"]["forecasts"][0]["estimate_days"] is None,
        "levelled_advisory_results_enter_human_queue": any(item["agent"] == "lead_time_prediction" for item in levelled_result["decision"]["human_review_items"]) and {item.get("candidate_id") for item in levelled_result["decision"]["human_review_items"] if item["agent"] == "product_discovery"} == {"ALT-A", "ALT-B"},
    }
    checks = {key: {"expected": value, "actual": actual.get(key), "passed": actual.get(key) == value} for key, value in expected.items()}
    output = {"run_at_utc": run_at, "dataset": "four synthetic sample scenarios; see data/README.md",
        "package_count": 4, "warmup_runs_excluded": 10, "measured_repetitions": len(samples),
        "package_input_bytes": len((ROOT / "data" / "sample_package.json").read_bytes()),
        "total_measured_seconds": round(elapsed, 6), "latency_p50_ms": round(ordered[len(ordered)//2] * 1000, 4),
        "latency_p95_ms": round(ordered[int(len(ordered)*0.95)-1] * 1000, 4),
        "throughput_packages_per_second_single_process": round(len(samples) / elapsed, 2) if elapsed else None,
        "finding_records_checked": len(findings), "finding_source_coverage": round(sourced / len(findings), 4) if findings else None,
        "clean_case_review_by_vendor": clean_result["review_by_vendor"],
        "clean_case_review_item_codes": [{"agent": x.get("agent"), "vendor_id": x.get("vendor_id"), "code": x.get("code"), "status": x.get("status")} for x in clean_result["decision"]["human_review_items"]],
        "model_used": False, "checks": checks, "passed": all(c["passed"] for c in checks.values()), "actual": actual}
    out = ROOT / "eval-results" / "latest.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(output, indent=2))
    return 0 if output["passed"] else 1

if __name__ == "__main__": raise SystemExit(main())

