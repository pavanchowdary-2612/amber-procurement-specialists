# Amber Procurement Specialists

An evidence-first Python suite for **Track 03: Vertical Agents** in The Dawn of Superintelligence | Kaya AI Grand Challenge.

## What it does

Amber coordinates six specialists over a shared, structured package and offers an opt-in seventh public-source discovery tool:

1. **Spec and submittal compliance** compares supplied product values (with unit normalization when compatible units are provided on both sides) with explicit requirements.
2. **Bid leveling** compares quoted scope, exclusions, qualifications, and price against shared scope IDs. It adds only explicit, source-cited supplier alternate prices to a common-scope total; unpriced gaps remain uncomparable.
3. **Vendor pre-qualification** summarizes supplied license, safety, financial, and legal evidence. Missing evidence stays unknown.
4. **Schedule and delivery risk** compares supplier dates with the required-on-site date.
5. **Lead-time prediction** calculates an empirical median and 10th–90th percentile range from cited completed orders, abstaining below 10 comparable records and requiring human validation.
6. **Product discovery** ranks source-cited alternatives supplied in the package, normalizes supported units, marks deviations and missing data, and requires engineer approval. It does not search the public web.
7. **Public vendor discovery (opt-in)** searches USAspending.gov federal contract award history by NAICS code and optional state, returning named recipients, award evidence, low discovery confidence, and mandatory human checks. This is a lead source for U.S. federal award recipients, not a verified supplier directory or qualification result.

The suite returns structured findings, confidence, source references, and a human-review queue. It can recommend a conditional candidate only when supplied checks pass; a person always approves the award. Specialists are callable independently and over MCP; the suite has an HTTP interface. Public vendor discovery is invoked separately by explicit query so a package run never silently sends any procurement data to an external source.

## Demo flow

```mermaid
flowchart TD
    A[Select a synthetic package] --> B[Validate structured input and source references]
    B --> C[Spec compliance]
    B --> D[Bid leveling]
    B --> E[Vendor qualification]
    B --> F[Delivery risk]
    F --> M[Historical lead-time range when evidence is supplied]
    M --> G
    B --> N[Compare supplied product alternatives]
    V[Optional NAICS/state query] --> W[USAspending public contract history]
    W --> X[Unqualified recipient leads with award citations]
    N --> G
    C --> G[Shared structured findings with confidence and citations]
    D --> G
    E --> G
    F --> G
    G --> H{Missing evidence, low confidence, or exception?}
    H -->|Yes| I[Human review queue and next steps]
    H -->|No| J[Conditional candidate]
    I --> K[Human procurement decision]
    J --> K
    G --> L[HTTP response, MCP result, and audit metadata]
```

In the web demo, choose **Needs review**, **Checks pass**, or **Scope add-alternates** to inspect the three synthetic scenarios. The last case demonstrates like-scope bid totals and an advisory historical lead-time range. Start with the plain-language result, expand a specialist, then open a citation to inspect the exact sourcebook record. Source buttons open local sample records; they are not external vendor links.

## Quick start

Requires Python 3.10+. The core application uses Python's standard library. Optional PDF/XLSX extraction uses PyMuPDF and openpyxl; install them with `py -m pip install -e ".[ingestion]"`. After dependencies are installed, `scripts/start.ps1` starts a localhost-only app. Agent execution makes no outbound requests and requires no API key or model download.

```powershell
.\scripts\start.ps1
```

Open http://127.0.0.1:8010. Stop the server with Ctrl+C.

Run the synthetic acceptance evaluation and HTTP/MCP smoke checks:

```powershell
.\scripts\evaluate.ps1
.\scripts\check.ps1
```

The scripts select an installed Python executable on Windows. No `.env` configuration is needed.

### Private, outbound-isolated container

Build and start with `docker compose up --build`, then open http://127.0.0.1:8010. The compose network is internal, the container filesystem is read-only, and `AMBER_OFFLINE=1` disables public supplier search. This mode runs the deterministic workflow after the image and dependencies have been built. Initial image build requires a Python base image and packages, so perform it in an approved connected build environment, then transfer the image to the private environment. This implementation uses no model, so it has no cloud-versus-local model accuracy comparison to claim. Local hardware and throughput depend on the deployment host.

## Interfaces

### HTTP

- `GET /api/health` — service status and local execution mode.
- `GET /api/sample?case=risk|clean|levelled` — synthetic example package.
- `POST /api/analyze` — analyze a JSON package (2 MB request limit).
- `POST /api/ingest` — extract PDF page text or XLSX sheet/row cells ephemerally in memory (15 MB limit).
- `POST /api/vendors/search` — opt-in public federal-award search. Body: `{"naics_code":"238210","state":"TX","limit":25}`. Only these filters are sent to USAspending.gov; this endpoint requires internet access.
- `GET /api/source?path=data/...` — open an included citation sourcebook; paths are restricted to the data directory.

Example:

```powershell
Get-Content .\data\sample_package.json -Raw | Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8010/api/analyze -ContentType application/json
```

### MCP over stdio

Run `py -m amber_agents.cli mcp` with `PYTHONPATH=src`. The newline-delimited JSON-RPC server supports initialize, tool discovery, and calls. Available tools:

- `run_procurement_suite`
- `bid_leveling`
- `spec_compliance`
- `vendor_prequalification`
- `schedule_delivery_risk`
- `lead_time_prediction`
- `product_discovery`
- `public_vendor_discovery` (separate query; USAspending.gov federal contract awards, not qualifications)
- `ingest_document` (base64 PDF/XLSX content; page or row citations; optional dependencies)

Specialist tools accept a structured package; `ingest_document` accepts `filename` and `content_base64`. All return structured content. Input schema: [data/package.schema.json](data/package.schema.json).

## Data, evidence, and limits

All bundled examples are self-authored synthetic data. Dataset design, generation, and provenance are documented in [data/README.md](data/README.md); sourcebooks are under `data/source_docs/`. No confidential client data or third-party dataset is bundled.

The local source reader extracts selectable PDF text by page and XLSX values by sheet, row, and cell. Uploads are processed in memory, never persisted or sent to a model, and receive a content-hash document reference. Extraction does not map facts into the normalized package automatically; a reviewer must verify the original and prepare structured input. Scanned-PDF OCR, DOCX, drawings, email, source-image verification, and a durable audit store are not implemented. Findings cite the source locations supplied in normalized records.

For bid leveling, an optional `scope_add_alternates` array can price a required but excluded scope line. Each entry needs a `scope_id`, non-negative `price`, currency, and source `document` plus `location`; exclusions must identify the same scope ID. Only valid, uniquely matched cited alternates are added. The package schema describes this field. Unknown, duplicate, unsupported, or uncited add prices do not produce a common-scope total.

This MVP has six package specialists, one separate public vendor discovery specialist, and a local document-extraction tool. The vendor specialist searches USAspending federal contract awards for explicit NAICS/state filters only ([official endpoint docs](https://api.usaspending.gov/docs/endpoints)). Award history is a weak lead signal: it does not verify a current supplier, manufacturer, capacity, licensing, safety, financial health, or legal standing. Results require independent checks. Product alternatives are ranked only from records supplied in the package; there is no public product catalogue search. Automated document-to-package extraction, scanned-PDF OCR, durable multi-day state, validated forecasting, and production authentication and authorization are not implemented. An outbound-isolated local container is provided, but it runs deterministic Python rules with no model; therefore there is no cloud-versus-local model accuracy comparison. Lead-time ranges are empirical descriptive statistics from supplied history, not a calibrated predictive model. Exact categorical comparisons and fixed rule thresholds are not semantic matching. Confidence values are rule-level indicators, not statistically calibrated probabilities. The synthetic acceptance set is small and is not proof of general accuracy.

## Model, cost, latency, and throughput

**No external model or paid inference API is used or required.** The optional public vendor search makes one explicit query to USAspending.gov's public API; it is not called by package analysis and does not transmit project documents. The challenge does not require a model vendor: it requires callable specialists, structured inputs/outputs, evidence traceability, confidence, and human escalation. For this bounded, already-normalized JSON workflow, Python rules keep arithmetic and gates reproducible, avoid unnecessary API fees, and reduce data exposure. An LLM may become useful for extracting and understanding unstructured documents, but that requires a separately evaluated ingestion feature and model choice.

- **Inference cost per run:** $0.00 (no model calls). Optional supplier discovery uses the public USAspending API; it incurs no model-inference fee, but requires internet access.
- **Latency/throughput measurement (2026-12-01):** Windows, Python 3.12, 10 warm-ups and 200 repetitions on the 10,320-byte normalized fixture: **0.1826 ms p50**, **0.4166 ms p95**, **4,635.96 packages/second** observed single-process. Re-run `scripts/evaluate.ps1` for a fresh local measurement. This microbenchmark excludes ingestion, HTTP overhead, concurrency, and startup; host load affects results, and it is not a production load guarantee.
- **Data handling:** package inputs remain in the local process; no prompt or package data goes to a model service. Only a user-entered NAICS code and optional state are sent when public supplier discovery is explicitly run.
- **Trade-off:** deterministic rules are cheap and auditable for represented fields, but cannot interpret arbitrary prose or resolve ambiguous engineering equivalence. Human source checks and award approval remain required.

For labor comparison, use actual measured review time and local loaded labor cost. The U.S. Bureau of Labor Statistics reports a $37.36 median hourly wage for U.S. buyers and purchasing agents in May 2025; this is a wage-only reference, not a universal loaded cost. [BLS wage table](https://www.bls.gov/news.release/ocwage.t01.htm).

```text
manual review cost = measured manual review hours × local loaded hourly cost
Amber-assisted cost = remaining human review hours × local loaded hourly cost + $0 inference
net savings = manual review cost − Amber-assisted cost − operating costs
```

We have not measured time saved against a procurement team's baseline, so total workflow savings are **unproven**. The defensible cost claim is limited to zero model-inference fees in this local prototype.

## Evaluation

```powershell
.\scripts\evaluate.ps1
.\scripts\check.ps1
```

The evaluator checks four synthetic scenarios: risk, clean evidence with a conditional candidate, missing records, and common-scope leveling from explicit supplier add-alternates. The synthetic evaluator passed **39/39 designed acceptance checks**; the HTTP/MCP smoke suite also exercises PDF/XLSX upload and extraction. In the baseline risk scenario, all **44/44 findings (100%)** have source artifacts. These checks use authored examples and verify traceability and expected rule behavior; they are not an independently labeled benchmark or proof that citations semantically support every claim. Evaluation output is written to the ignored `eval-results/latest.json` when the local filesystem supports it.

## Narrated demo

The narrated, captioned walkthrough is generated locally using Windows speech synthesis and synthetic source material. Recording makes no model/API calls.

<video src="demo-artifacts/amber-track03-demo.webm" controls width="100%">
  <track kind="captions" src="demo-artifacts/amber-track03-demo.srt" srclang="en" label="English" default>
  Your viewer does not support inline video playback. <a href="demo-artifacts/amber-track03-demo.webm">Watch the narrated demo video</a>.
</video>

- [Captions (SRT)](demo-artifacts/amber-track03-demo.srt)

To re-record on Windows, start the app, install recorder-only dependencies, then run:

```powershell
pip install pillow websocket-client imageio-ffmpeg
$env:AMBER_DEMO_URL = "http://127.0.0.1:8010"
py demo/record_demo.py
```

Chrome and Windows Speech are needed by the local recorder.

## Pitch deck

The nine-slide hackathon pitch presentation includes an editable workflow diagram, screenshots of the app's risk and clean scenarios, the local benchmark, costs, limitations, roadmap, and speaker notes. The add-alternate and lead-time examples are available in the app and demo; these new examples have not yet been added to the deck. All application examples shown are synthetic. [Open the PowerPoint deck](pitch-deck/Amber_Procurement_Specialists_Pitch_Final.pptx).

## Repository layout

```text
src/amber_agents/       Python specialists, HTTP app, MCP server
Dockerfile              Private deployment image
compose.yaml             Outbound-isolated local deployment
web/                    Plain-language browser demo
data/                   Shared package schema, synthetic cases, sourcebooks
eval/                   Expected outcomes and reproducible evaluation/smoke checks
scripts/                Windows start, evaluate, and check commands
demo/                   Local narration and video recorder
demo-artifacts/         Final narrated video and captions
README.md               Setup, flow, data, evaluation, costs, limitations
```

## Submission checklist

- [x] Track 03 and six connected package specialists plus optional public vendor discovery stated.
- [ ] Team members: Pavan and Anil. Still needed: division (Students or Professionals), affiliations, and updating the editable presenter line on the pitch deck cover.
- [ ] Repository link.
- [x] Nine-slide pitch deck with speaker notes: [PowerPoint](pitch-deck/Amber_Procurement_Specialists_Pitch_Final.pptx).
- [x] README setup, interfaces, dataset methodology, model/cost/latency disclosure, evaluation, and limitations.
- [x] Narrated, captioned demo under five minutes.
- The supplied brief lists December 6, 2026 as the deadline.

## Pros and next work

**Strengths:** six specialists share a contract; evidence travels through structured outputs; local deterministic checks are inexpensive and repeatable; unknowns reach a person; HTTP and MCP handoffs are available.

**Next engineering steps:** ingest PDF/DOCX/XLSX with page and table coordinates; validate evidence IDs against originals; build a larger independently labeled corpus; measure extraction and decision errors; add equivalent-product and verified vendor discovery; add authentication, a durable audit store, and load testing. Add an LLM only if evaluation shows material value on unstructured inputs.

## Cost comparison

The app's specialist analysis and local PDF/XLSX text extraction have **$0 model/API inference cost per run**. This does not mean the whole application is free to operate: compute, storage, maintenance, source validation, and human review have costs. It also does not establish labor savings. A valid comparison needs a time study of the same packages with and without the tool, counting remaining human work and local operating costs.
