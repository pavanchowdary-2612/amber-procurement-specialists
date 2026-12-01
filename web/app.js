const $ = id => document.getElementById(id);
let pkg;

const esc = value => String(value ?? "—").replace(/[&<>"']/g, char => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
}[char]));
const badge = (label, tone = "") => `<span class="badge ${tone}">${esc(label)}</span>`;
const money = (amount, currency = "USD") => amount == null ? "not stated" :
  new Intl.NumberFormat("en-US", {style: "currency", currency, maximumFractionDigits: 0}).format(amount);

function source(ev) {
  const ref = ev?.source || {};
  const document = ref.document || "";
  const location = ref.location || "Location not supplied";
  if (!document.startsWith("data/")) {
    return `<div class="source-ref"><span>Input: ${esc(document || "source unavailable")}</span><small>${esc(location)}</small></div>`;
  }
  return `<div class="source-ref"><button class="source-button" data-source="${esc(document)}" data-location="${esc(location)}">View cited source</button><small>${esc(location)}</small></div>`;
}

function evidence(items = []) {
  if (!items.length) return "";
  return `<details class="evidence"><summary>Evidence (${items.length} source${items.length === 1 ? "" : "s"})</summary>${items.map(source).join("")}</details>`;
}

function finding(item) {
  const tone = ["compliant", "on_track", "pass", "clear"].includes(item.status) ? "ok" :
    ["deviation", "at_risk", "flag"].includes(item.status) ? "risk" : "warn";
  return `<article class="finding"><div class="finding-top"><b>${esc(item.finding || item.code)}</b>${badge((item.status || "review").replaceAll("_", " "), tone)}</div><p>${esc(item.recommendation || "Check this item against the original source before approving.")} <span class="confidence">Confidence ${Math.round((item.confidence || 0) * 100)}%</span></p>${evidence(item.evidence)}</article>`;
}

function vendorName(result, vendorId) {
  return result.specialists.bid_leveling.bids.find(row => row.vendor_id === vendorId)?.vendor_name || vendorId || "Supplier";
}

function buildBrief(result) {
  const bids = result.specialists.bid_leveling.bids;
  const spec = result.specialists.spec_compliance.findings;
  const vendors = result.specialists.vendor_prequalification.vendors;
  const deliveries = result.specialists.schedule_delivery_risk.deliveries;
  const recommendation = result.decision.recommendation || {};
  const findings = [];

  const incompleteBids = bids.filter(row => row.common_scope_total == null);
  if (incompleteBids.length) {
    const row = incompleteBids[0];
    const gapCount = row.unconfirmed_required_scope.length;
    const exclusions = row.exclusions.map(entry => entry.text).filter(Boolean);
    findings.push({title: "Bid price", tone: "risk", text:
      `${row.vendor_name} quoted ${money(row.total_price, row.currency)}, but ${gapCount} required scope item${gapCount === 1 ? " is" : "s are"} unconfirmed${exclusions.length ? ` and the bid excludes ${exclusions.join(" and ")}` : ""}. Treat this price as not comparable until clarified.`});
  }

  const specIssues = spec.filter(item => ["deviation", "missing", "uncertain"].includes(item.status));
  if (specIssues.length) {
    const primary = specIssues.find(item => item.status === "deviation") || specIssues[0];
    const countText = specIssues.length > 1 ? ` There are ${specIssues.length} product checks to resolve.` : "";
    const plainFinding = primary.finding.replaceAll("_", " ").replace("requirement is min", "required value is at least").replace("requirement is max", "required value is no more than");
    findings.push({title: "Product requirements", tone: "risk", text: `${plainFinding}${countText}`});
  }

  const flagged = vendors.filter(vendor => vendor.overall_status === "flag");
  const unknown = vendors.filter(vendor => vendor.overall_status === "review");
  if (flagged.length || unknown.length) {
    const parts = [];
    if (flagged.length) parts.push(`${flagged.map(vendor => vendor.vendor_name).join(", ")} has flagged qualification evidence`);
    if (unknown.length) parts.push(`${unknown.map(vendor => vendor.vendor_name).join(", ")} has missing qualification records`);
    findings.push({title: "Supplier records", tone: "warn", text: `${parts.join("; ")}. Request current records and review any flags.`});
  }

  const deliveryIssues = deliveries.filter(row => row.finding.status !== "on_track");
  if (deliveryIssues.length) {
    const late = deliveryIssues.filter(row => row.finding.status === "at_risk");
    const unknownDate = deliveryIssues.filter(row => row.finding.status !== "at_risk");
    const parts = [];
    if (late.length) parts.push(`${late.map(row => `${vendorName(result, row.vendor_id)} is ${row.days_vs_required} days late`).join("; ")}`);
    if (unknownDate.length) parts.push(`delivery date missing for ${unknownDate.map(row => vendorName(result, row.vendor_id)).join(", ")}`);
    findings.push({title: "Delivery", tone: "warn", text: `${parts.join("; ")}. Get dated commitments and recovery plans.`});
  }

  const allClear = findings.length === 0 && recommendation.vendor_id;
  $("result-status").textContent = result.decision.human_review_items.length ? "PERSON REVIEW REQUIRED" : "CHECKS COMPLETE";
  $("result-status").className = `result-status ${result.decision.human_review_items.length ? "attention" : "ready"}`;
  if (allClear) {
    $("result-title").textContent = "All supplied checks passed";
    const candidateBid = bids.find(row => row.vendor_id === recommendation.vendor_id);
    $("result-description").textContent = `${vendorName(result, recommendation.vendor_id)} is the lowest comparable bid that passed the supplied checks. This is a candidate for human approval, not an award.`;
    $("key-findings").innerHTML = `<div class="quick-card clear"><b>Conditional candidate</b><p>${esc(vendorName(result, recommendation.vendor_id))} . ${money(candidateBid?.common_scope_total, result.specialists.bid_leveling.currency) + " common-scope total"}</p></div><div class="quick-card clear"><b>What to do</b><p>Review the sources and have an authorized procurement reviewer approve or reject the candidate.</p></div>`;
    $("next-step").textContent = "Confirm the source records and project-specific requirements, then document the human award decision.";
  } else {
    $("result-title").textContent = "Do not award yet";
    $("result-description").textContent = recommendation.vendor_id ? "A possible candidate exists, but open review items must be resolved before award." : "No supplier passed every check using the evidence provided in this package.";
    $("key-findings").innerHTML = findings.map(item => `<div class="quick-card ${item.tone}"><b>${esc(item.title)}</b><p>${esc(item.text)}</p></div>`).join("") || `<div class="quick-card"><b>No complete recommendation</b><p>Review the supplier records and source evidence before making a decision.</p></div>`;
    const requiredActions = [];
    if (incompleteBids.length) requiredActions.push(`ask ${incompleteBids.map(row => row.vendor_name).join(", ")} for a complete, revised price`);
    if (specIssues.length) requiredActions.push("resolve the product deviations and missing submittal information");
    if (flagged.length || unknown.length) requiredActions.push("review flagged supplier checks and request missing records");
    if (deliveryIssues.length) requiredActions.push("obtain dated delivery and recovery commitments");
    $("next-step").textContent = `${requiredActions.join("; ") || "review the source records"}, then run the review again. A qualified person makes the award decision.`;
  }

  const calls = result.audit?.agent_calls?.length || 4;
  $("run-meta").textContent = calls + " evidence checks ran locally in Python . no external model/API call or inference fee.";
}

function render(result) {
  buildBrief(result);
  const specialist = result.specialists;
  const bids = specialist.bid_leveling.bids;
  $("bid-count").textContent = `${bids.length} bids . ${bids.filter(row => row.common_scope_total == null).length} need clarification`;
  $("bids").innerHTML = `<div class="table-wrap"><table><thead><tr><th>Supplier</th><th>Raw quote</th><th>Common-scope total</th><th>Comparison</th><th>Scope and adjustments</th><th>Source</th></tr></thead><tbody>${bids.map(row => `<tr><td><b>${esc(row.vendor_name)}</b></td><td>${money(row.total_price, row.currency)}</td><td>${money(row.common_scope_total, row.currency)}</td><td>${row.common_scope_total == null ? badge("Not comparable", "warn") : badge(row.scope_add_adjustments.length ? "Priced adds included" : "Comparable", "ok")}</td><td>${esc([...row.unpriced_required_scope.map(id => `Scope ${id} unpriced`), ...row.scope_add_adjustments.map(a => `${a.scope_id} add: ${money(a.price, a.currency)}`), ...row.unresolved_exclusions, ...row.qualifications.map(entry => entry.text)].join(" . ") || "No gap stated")}</td><td>${evidence(row.finding.evidence)}</td></tr>`).join("")}</tbody></table></div><p class="plain-note">Common-scope totals add only explicit, cited supplier alternates. Missing prices are never estimated; award decisions stay with a human reviewer.</p>`;

  const spec = specialist.spec_compliance.findings;
  $("spec-count").textContent = `${spec.filter(item => item.status !== "compliant").length} need review`;
  $("spec").innerHTML = spec.map(finding).join("") || `<p class="plain-note">No product requirements were included.</p>`;

  const vendors = specialist.vendor_prequalification.vendors;
  $("vendor-count").textContent = `${vendors.filter(vendor => vendor.overall_status !== "evidence_passed").length} need review`;
  $("vendors").innerHTML = vendors.map(vendor => `<div class="finding"><div class="finding-top"><b>${esc(vendor.vendor_name)}</b>${badge(vendor.overall_status.replaceAll("_", " "), vendor.overall_status === "evidence_passed" ? "ok" : vendor.overall_status === "flag" ? "risk" : "warn")}</div>${vendor.checks.map(finding).join("")}</div>`).join("") || `<p class="plain-note">No supplier qualification checks were included.</p>`;

  const deliveries = specialist.schedule_delivery_risk.deliveries;
  $("delivery-count").textContent = `${deliveries.filter(row => row.finding.status !== "on_track").length} need review`;
  $("delivery").innerHTML = `<div class="table-wrap"><table><thead><tr><th>Supplier</th><th>Assessment</th><th>Days vs required</th><th>Source</th></tr></thead><tbody>${deliveries.map(row => `<tr><td>${esc(vendorName(result, row.vendor_id))}</td><td>${esc(row.finding.finding)}</td><td>${row.days_vs_required == null ? "Unknown" : `${row.days_vs_required > 0 ? "+" : ""}${row.days_vs_required} days`}</td><td>${evidence(row.finding.evidence)}</td></tr>`).join("")}</tbody></table></div>`;

  const lead = specialist.lead_time_prediction;
  $("lead-count").textContent = `${lead.forecasts.length} request${lead.forecasts.length === 1 ? "" : "s"}`;
  $("lead").innerHTML = lead.forecasts.map(row => `<article class="finding"><div class="finding-top"><b>${esc(row.item_category)}${row.vendor_id ? ` · ${esc(row.vendor_id)}` : ""}</b>${badge(row.status.replaceAll("_", " "), "warn")}</div><p>${row.estimate_days == null ? "No estimate: " + esc(row.finding.finding) : `Median ${esc(row.estimate_days)} days; observed 10th–90th percentile ${esc(row.p10_days)}–${esc(row.p90_days)} days from ${esc(row.sample_size)} completed orders.`} <span class="confidence">Rule score ${Math.round(row.confidence * 100)}% · human validation required</span></p>${evidence(row.finding.evidence)}</article>`).join("") || `<p class="plain-note">No lead-time forecast was requested. Supply cited completed-order history to receive a directional range.</p><p class="plain-note">A small authored scenario can demonstrate arithmetic; reliable forecasting needs a larger, representative history and calibration.</p>`;

  const products = specialist.product_discovery;
  $("product-count").textContent = `${products.candidates.length} candidates`;
  $("product").innerHTML = products.candidates.map(row => `<article class="finding"><div class="finding-top"><b>${esc(row.manufacturer)} · ${esc(row.model || "model not stated")}</b>${badge(row.status.replaceAll("_", " "), row.status === "potential_match" ? "ok" : "warn")}</div><p>${Math.round(row.match_score * 100)}% of explicit checks matched. ${row.human_review_required ? "Engineer approval is required." : ""}</p>${row.checks.map(check => `<p><b>${esc(check.field)}:</b> ${esc(check.reason)} ${badge(check.status.replaceAll("_", " "), check.status === "match" ? "ok" : "warn")}</p>`).join("")}${evidence(row.finding.evidence)}</article>`).join("") || `<p class="plain-note">No alternatives were supplied to compare. This specialist does not perform live public-catalog search; provide source-cited candidate records in the package.</p>`;

  const reviews = result.decision.human_review_items;
  $("review-count").textContent = `${reviews.length} item${reviews.length === 1 ? "" : "s"}`;
  $("review").innerHTML = reviews.map(finding).join("") || `<p class="plain-note">No open review items.</p>`;



  $("brief").classList.remove("hidden");
  $("agent-details").classList.remove("hidden");
  $("json").textContent = JSON.stringify(result, null, 2);
}

async function loadPackage() {
  const scenario = $("case").value;
  const response = await fetch(`/api/sample?case=${encodeURIComponent(scenario)}`);
  if (!response.ok) throw new Error("Could not load the example package.");
  pkg = await response.json();
  $("project").textContent = pkg.project_name;
  $("package-name").textContent = pkg.package_name;
  $("date").textContent = pkg.required_on_site_date;
  $("input-count").textContent = `${pkg.bids.length} bids . ${pkg.requirements.length} requirements`;
}

async function runReview() {
  const button = $("run");
  button.disabled = true;
  button.textContent = "Checking package…";
  try {
    const response = await fetch("/api/analyze", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(pkg)});
    if (!response.ok) throw new Error((await response.json()).error || `Review failed (${response.status}).`);
    render(await response.json());
    $("brief").scrollIntoView({behavior: "smooth", block: "start"});
  } catch (error) {
    $("result-title").textContent = "Review could not finish";
    $("result-description").textContent = error.message;
    $("brief").classList.remove("hidden");
    $("result-status").textContent = "CHECK FAILED";
    $("result-status").className = "result-status attention";
  } finally {
    button.disabled = false;
    button.innerHTML = "Review this package <span>→</span>";
  }
}

async function openSource(document, location) {
  $("source-location").textContent = `${document} . ${location}`;
  $("source-content").textContent = "Loading cited source…";
  $("source-modal").classList.remove("hidden");
  try {
    const response = await fetch(`/api/source?${new URLSearchParams({path: document})}`);
    if (!response.ok) throw new Error("The source file was not found by the running app. Restart it with .\\scripts\\start.ps1.");
    $("source-content").textContent = await response.text();
  } catch (error) {
    $("source-content").textContent = error.message;
  }
}

async function ingestSource() {
  const file = $("source-file").files[0];
  if (!file) { $("ingest-status").textContent = "Choose a PDF or XLSX file first."; return; }
  $("ingest").disabled = true;
  $("ingest-status").textContent = "Extracting locally…";
  $("ingest-results").classList.add("hidden");
  try {
    const form = new FormData(); form.append("file", file, file.name);
    const response = await fetch("/api/ingest", {method: "POST", body: form});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Could not extract this file.");
    $("ingest-status").textContent = `${result.format.toUpperCase()} · ${result.document} · not persisted`;
    const pages = (result.pages || []).map(page => `<article class="ingest-page"><b>${esc(page.location)}</b><pre>${esc(page.text)}</pre></article>`).join("");
    const sheets = (result.sheets || []).map(sheet => `<section><h3>${esc(sheet.name)}</h3>${sheet.rows.map(row => `<article class="ingest-page"><b>${esc(row.location)}</b><pre>${esc(row.cells.map(cell => `${cell.cell}: ${cell.value}`).join(" · "))}</pre></article>`).join("")}</section>`).join("");
    $("ingest-results").innerHTML = pages + sheets || `<p class="plain-note">No searchable text was extracted. Scanned PDFs need OCR.</p>`;
    $("ingest-results").classList.remove("hidden");
  } catch (error) { $("ingest-status").textContent = error.message; }
  finally { $("ingest").disabled = false; }
}

async function searchPublicVendors() {
  const naics = $("vendor-naics").value.trim();
  const state = $("vendor-state").value.trim().toUpperCase();
  if (!/^\d{2,6}$/.test(naics)) { $("vendor-status").textContent = "Enter a 2–6 digit NAICS code."; return; }
  $("vendor-search").disabled = true;
  $("vendor-status").textContent = "Searching USAspending public contract records…";
  $("vendor-results").classList.add("hidden");
  try {
    const response = await fetch("/api/vendors/search", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({naics_code: naics, state, limit: 25})});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Public search failed.");
    $("vendor-status").textContent = `${result.vendors.length} recipient leads from ${result.records_returned} award records. All require independent qualification.`;
    $("vendor-results").innerHTML = result.vendors.map(vendor => `<article class="ingest-page"><b>${esc(vendor.company_name)}</b><p>${vendor.award_count} awards in returned records · $${Number(vendor.observed_award_amount_usd).toLocaleString()} observed award amount · confidence ${Math.round(vendor.confidence * 100)}% (discovery only)</p>${vendor.awards.map(award => `<p><a href="${esc(award.source.document)}" target="_blank" rel="noopener noreferrer">${esc(award.award_id || "Award record")}</a> · ${esc(award.awarding_agency || "agency not stated")} · ${esc(award.start_date || "date not stated")} · $${Number(award.amount_usd || 0).toLocaleString()}</p>`).join("")}</article>`).join("") || `<p class="plain-note">No award recipients returned for this filter. Try a broader NAICS code or remove the state filter.</p>`;
    $("vendor-results").classList.remove("hidden");
  } catch (error) { $("vendor-status").textContent = error.message; }
  finally { $("vendor-search").disabled = false; }
}

$("run").addEventListener("click", runReview);
$("ingest").addEventListener("click", ingestSource);
$("vendor-search").addEventListener("click", searchPublicVendors);
$("case").addEventListener("change", async () => {
  $("brief").classList.add("hidden");
  $("agent-details").classList.add("hidden");
  try { await loadPackage(); } catch (error) { $("result-title").textContent = error.message; }
});
document.addEventListener("click", event => {
  const button = event.target.closest("[data-source]");
  if (button) openSource(button.dataset.source, button.dataset.location);
});
$("close-source").addEventListener("click", () => $("source-modal").classList.add("hidden"));
$("source-modal").addEventListener("click", event => { if (event.target === $("source-modal")) $("source-modal").classList.add("hidden"); });
document.addEventListener("keydown", event => { if (event.key === "Escape") $("source-modal").classList.add("hidden"); });
loadPackage().catch(error => { $("project").textContent = error.message; });
