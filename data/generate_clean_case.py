"""Generate the second, all-gates-pass synthetic test package."""
from __future__ import annotations
import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

def build_clean_case(source_package: dict) -> dict:
    clean = copy.deepcopy(source_package)
    for sub in clean["submittals"]:
        if sub["vendor_id"] == "V-B":
            if sub["field"] == "short_circuit_rating_ka": sub["value"] = 65
            if sub["field"] == "arc_resistant": sub["value"] = True
    for bid in clean["bids"]:
        bid["included_scope_ids"] = [line["id"] for line in clean["scope"] if line.get("required", True)]
        bid["exclusions"], bid["qualifications"] = [], []
    for vendor in clean["vendors"]:
        labels = {check["id"]: check["label"] for check in clean["qualification_checks"]}
        for record in vendor["qualification_evidence"]:
            record["status"] = "verified"
            record["detail"] = f"Synthetic demo: {labels.get(record['check_id'], record['check_id'])} evidence verified."
        known = {record["check_id"] for record in vendor["qualification_evidence"]}
        for check_id, label in labels.items():
            if check_id not in known:
                vendor["qualification_evidence"].append({"check_id": check_id, "status": "verified",
                    "detail": f"Synthetic demo: {label} evidence verified.",
                    "source": {"document": "data/source_docs/SYNTH-DC-002-clean-scenario.md", "location": f"{vendor['vendor_id']} {label} evidence"}})
    clean["deliveries"][1]["promised_date"] = "2027-03-10"
    clean["deliveries"][2]["promised_date"] = "2027-03-12"
    clean["source_manifest"]["package_record"]["document"] = "data/sample_package_clean.json"
    def retarget(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if key == "document" and isinstance(child, str) and child.startswith("data/source_docs/"):
                    value[key] = "data/source_docs/SYNTH-DC-002-clean-scenario.md"
                else: retarget(child)
        elif isinstance(value, list):
            for child in value: retarget(child)
    retarget(clean)
    clean["package_id"] = "SYNTH-DC-002"
    clean["project_name"] = "Northstar Data Hall — clean review scenario (synthetic)"
    return clean

def main() -> None:
    source = json.loads((ROOT / "data" / "sample_package.json").read_text(encoding="utf-8"))
    target = build_clean_case(source)
    (ROOT / "data" / "sample_package_clean.json").write_text(json.dumps(target, indent=2) + "\n", encoding="utf-8")
    print("Generated clean synthetic case: data/sample_package_clean.json")

if __name__ == "__main__": main()
