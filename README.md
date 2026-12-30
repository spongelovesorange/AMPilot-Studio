<div align="center">

<a href="https://ampilotlab.com/"><img src="frontend/public/brand/ampilot-peptide-navigator-v1.png" width="370" alt="AMPilot"></a>

### An AI research workbench for antimicrobial peptides

Follow a question from the first paper to a report you can review, revise and share.

<a href="https://2026.igem.wiki/xjtlu-software/"><img src="https://img.shields.io/badge/iGEM%202026-XJTLU--Software-6145A6?style=flat-square" alt="iGEM 2026 · XJTLU-Software"></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache%202.0-4265AB?style=flat-square" alt="Apache License 2.0"></a>
<a href="#quick-start"><img src="https://img.shields.io/badge/Python-3.11-14788B?style=flat-square" alt="Python 3.11"></a>
<a href="https://doi.org/10.5281/zenodo.23029749"><img src="https://img.shields.io/badge/Zenodo-10.5281%2Fzenodo.23029749-435076?style=flat-square" alt="Zenodo data DOI 10.5281/zenodo.23029749"></a>

**[Open AMPilot](https://ampilotlab.com/)**　·　**[Read a conversation](https://ampilotlab.com/#shared/nisin-lysozyme)**　·　**[Knowledge base](https://ampilotlab.com/public/explorer/en/index.html?lang=en#entries)**　·　**[Team wiki](https://2026.igem.wiki/xjtlu-software/)**

English and Chinese · Guest access · Built by XJTLU-Software for iGEM 2026

</div>

[![AMPilot Studio showing a researcher's question, the agent's source review and a link to the saved report](docs/images/shared-conversation.png)](https://ampilotlab.com/#shared/nisin-lysozyme)

## What happens when the question changes?

A researcher asks AMPilot to compare two ingredients for chilled cheese packaging. Halfway through, the brief changes to dry crackers at room temperature. Which papers still apply? What should the report say now?

[![The original question about chilled cheese changes to dry crackers. AMPilot reviews the evidence again and saves report version two.](docs/images/research-record.svg)](https://ampilotlab.com/#shared/nisin-lysozyme?turn=turn-2)

Open the [first exchange](https://ampilotlab.com/#shared/nisin-lysozyme?turn=turn-1), then jump to the [revised question](https://ampilotlab.com/#shared/nisin-lysozyme?turn=turn-2). Select **Materials** to read the second version of the report. The conversation is read-only, so you can explore it without an account or an API key.

| Explore the workbench | What to look for |
| --- | --- |
| [Literature comparison](https://ampilotlab.com/#shared/nisin-lysozyme) | See which sources support each statement and where the evidence runs out. |
| [Packaging materials](https://ampilotlab.com/#shared/coating-wash) | Follow the researcher's choices across seven exchanges and open the saved figures. |
| [Two approaches to a cheese film](https://ampilotlab.com/#shared/cheese-film) | Compare the illustrations with the assumptions and unanswered questions in the report. |

## How a round works

AMPilot brings literature, calculations and researcher decisions into a single conversation. A short question can get a short answer. In a longer project the **Research overview** tracks up to twelve stages across five phases. Each stage reflects saved work, so a missing item remains visible even after the discussion moves on.

![Research overview with an open formulation question highlighted under the five phases](docs/images/the-stage-rail.png)

| In the conversation | In the research record |
| --- | --- |
| Ask for a comparison | Source links, excerpts and the limits of each comparison |
| Answer a question or revise a constraint | The selected option, alternatives and any decision you choose to record |
| Review a result | Computed properties, prediction methods and model limitations |
| Open **Materials** | Saved documents, figures and files from that project |

<details>
<summary><b>See a recorded choice and a model limitation in the interface</b></summary>

A researcher can record why they chose an option and still change direction later.

![An answered question with its alternatives and an option to keep the decision](docs/images/a-question-that-changes-the-work.png)

The result card shows how quantities were obtained. Here a model's held-out performance limits what the researcher can infer from its output.

![A comparison card with computed descriptors and an explicit warning about model performance](docs/images/candidates-with-their-limits.png)

The [stage definitions](backend/studio/pipeline.py) determine which saved items count toward progress. The [turn check](backend/studio/agent.py) uses a disjunction of 12 conditions to detect missing work. 8 of them live in [input_needs.py](backend/studio/input_needs.py).

</details>

> **Research scope**
>
> AMPilot helps researchers compare evidence and prepare a handoff. Researchers make the decisions. Model estimates and diagrams do not establish safety, efficacy or experimental feasibility. A completed report still needs expert review and independent validation.

## Explore the knowledge base

The [bilingual knowledge base](https://ampilotlab.com/public/explorer/en/index.html?lang=en#entries) connects four collections. The sequence [catalogue manifest](data/amp_database/explorer/catalog.manifest.json) records **25,585 peptides**, **101,823 MIC records** and **958 organisms**. MIC stands for minimum inhibitory concentration.

[![Four knowledge-base collections for sequences, literature, drugs and clinical trials](docs/images/knowledge-base.png)](https://ampilotlab.com/public/explorer/en/index.html?lang=en#entries)

[Browse in English](https://ampilotlab.com/public/explorer/en/index.html?lang=en#entries) · [中文版](https://ampilotlab.com/public/explorer/index.html?lang=zh#entries) · [How the collections are built](tools/kb/README.md)

## Quick start

For a guided tour, open the [hosted workbench](https://ampilotlab.com/) and choose **Team research** in the sidebar. To run the source locally, use **Python 3.11** and **Node.js 22.12+** on macOS, Linux or WSL2.

### 1. Install the application

```bash
git clone https://github.com/spongelovesorange/AMPilot-Studio.git
cd AMPilot-Studio
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
npm ci
npm run build
cp .env.example .env
```

### 2. Build the catalogue and start Studio

```bash
python ops/fetch_assets.py explorer
python tools/import_explorer_catalog.py \
  frontend/public/explorer/AMPilot_Explorer.html \
  data/amp_database/explorer/catalog.sqlite
python tools/scripts/prepare_data.py
PORT=8765 python server.py
```

Open [localhost:8765](http://localhost:8765). If that port is in use, check the server log for the selected port. You can read the bundled examples without model credentials. For new agent replies, configure your provider and restart the server.

<details>
<summary><b>Model access, privacy and deployment</b></summary>

Use [the configuration template](.env.example) as a starting point. Keep the populated `.env` on the server. Choose a provider that supports streaming and tool calls.

| Variable | Purpose |
| --- | --- |
| `AEGIS_LLM_API_KEY` | Private provider credential |
| `AEGIS_LLM_BASE_URL` | Compatible API endpoint. Use HTTPS. |
| `AMPILOT_RESEARCH_MODEL` | Default model for interactive research |
| `AEGIS_BRIEF_MODEL` and `AEGIS_REVIEWER_MODEL` | Available models for briefs and evidence review |
| `AMPILOT_ALLOWED_MODELS` | Optional comma-separated list for the model selector |

In guest mode, signed checkpoints live in the browser. Profiles on the same device have separate histories. People using the same profile share that history. Clearing site data removes access. The server keeps a temporary workspace while work is active. Feedback is stored separately.

Model requests go to the chosen provider. Check the connection notice before sending anything. Avoid confidential research on the public demo or on unencrypted connections.

[Storage and deletion](docs/data-lifecycle.md) · [Server settings](backend/runtime/settings.py) · [Container configuration](compose.yaml) · [Deployment guide](docs/full-ai-deployment.md)

</details>

## Developer guide

| I want to… | Start here |
| --- | --- |
| Integrate a client | [Interactive API documentation](https://ampilotlab.com/docs) · [API index](https://ampilotlab.com/api/v1) · [Route definitions](backend/api/tools.py) |
| Inspect a metric | [Measurement provenance](docs/measurement_provenance.md) · [Model cards](backend/amp/data/model_cards/) |
| Check a scientific claim | [Claims and limits](docs/claims_and_limits.md) · [Evaluation](docs/evaluation.md) · [Reproducibility files](docs/reproducibility/) |
| Contribute a change | [Contributor guide](CONTRIBUTING.md) · [Tests](tests/) · [Report an issue](https://github.com/spongelovesorange/AMPilot-Studio/issues) |

<details>
<summary><b>API, tests and local development</b></summary>

The `/api/v1` index describes five operations. Read the response metadata before comparing estimates across models. Measurement planning can return `determined: false` when the evidence is inconclusive. The earlier claim that the undetermined share fell from 59 % to 14 % was withdrawn after a problem was found in the evaluation. See the [method and corrections](docs/measurement_decision_method.md).

With the backend running, `npm run dev` starts the Vue development server. `npm run mcp` starts the [MCP bridge](tools/ampilot-mcp.mjs).

The reference checkout with optional assets collected 3458 backend tests. A clean checkout can collect fewer. The frontend suite contains 244 frontend tests. Run the checks below to see results for your environment.

```bash
python -m pip install '.[dev]'
AEGIS_RUNTIME_ROOT=.amp_runtime_test python -m pytest tests packages/amp-select/tests -q
python ops/lint.py
npm test
npm run typecheck
npm run build
```

</details>

## Repository layout

<details>
<summary><b>Expand the source tree</b></summary>

```text
server.py                 Local entry point
backend/
  api/                    Studio, library, authentication and public API routes
  studio/                 Agent loop, conversation state and reports
  amp/
    analysis/             Profiles and evidence summaries
    bench/                Handoff records
    constructs/           Construct records and review
    data/                 Model cards and reference data
    data_quality/         Dataset checks
    datahub/              Catalogue search and provenance
    design/               Design decisions
    domain/               Shared vocabulary
    evaluation/           Metrics and claim registry
    formulation/          Evidence review
    generation/           Model adapters
    ingestion/            Data import
    literature/           Retrieval and source scope
    tools/                Predictors and unit conversion
  runtime/                Settings, storage, sessions and events
  resources/              Reference files and the example workspace
frontend/
  studio/                 Vue and TypeScript interface
  public/                 Branding, shared conversations and explorer files
packages/
  amp-select/             Standalone package and benchmarks
data/                     Catalogue manifests
models/                   Local assets, fetched separately
tests/                    Backend and frontend tests
tools/                    Development and data utilities
ops/                      Asset verification, deployment and backups
docs/                     Evaluation, provenance and reproducibility
```

</details>

## Data and large files

The repository contains the application and its examples. The trained regressors and the bilingual explorers are stored outside it.
They are archived on Zenodo under [10.5281/zenodo.23029749](https://doi.org/10.5281/zenodo.23029749),
a DOI that always resolves to the latest version.
[The asset manifest](ops/assets.json) pins the version and checksums for this checkout.

<details>
<summary><b>Check the archived assets and optional dependencies</b></summary>

- **Models** include ten scikit-learn regressors for MIC (pooled, Gram-negative, Gram-positive, *E. coli*, *K. pneumoniae*, *S. aureus* and *S. epidermidis*), haemolysis (percent lysis and HC50) and cytotoxicity. Together they occupy about 58 MB unpacked. Some archived models are retained for comparison and are excluded from automatic selection.
- **Explorers** include the landing page and four collections in each language. Rebuild the local database from the published export as shown in [Quick start](#quick-start).
- **Optional integrations** include frozen encoders and two external programs, HemoPI2 and Macrel. They have separate installation and licensing requirements. The measurement-planning bundle and TC-SRF-AMP weights are separate from the ten regressors.

```bash
python ops/fetch_assets.py models
python ops/fetch_assets.py --check
```

The [asset fetcher](ops/fetch_assets.py) verifies files against the manifest. Check any mismatch before replacing local files. The [deployment guide](docs/full-ai-deployment.md) describes optional assets and the limits of each capability check.

</details>

## Reading the evaluation

The project records both positive and negative findings. Start with [Claims and limits](docs/claims_and_limits.md) to see the evidence behind a claim, then open the corresponding evaluation.

<details>
<summary><b>Why some archived models are excluded from automatic selection</b></summary>

The team compared nine target-specific models with a pooled baseline. Under the current release rule, **5 of the 9** qualify for automatic use. The figure shows the historical release. The [updated review](docs/reproducibility/mic-review/README.md) explains the change for *S. epidermidis* and the [decision file](backend/amp/data/model_cards/organism_model_decisions.json) records current status.

![Historical comparison of nine targets with the pooled baseline, showing intervals and split stability](docs/images/nine-targets-measured.png)

</details>

<details>
<summary><b>What the measurement study supports and what was withdrawn</b></summary>

Across eleven strains, the estimated log-score advantage of retaining bounds increased by **+0.051** per unit increase in the censoring rate. This is an evaluation result from a specific dataset.

![Estimated value of retaining censored observations across eleven strains](docs/images/what-a-bound-is-worth.png)

The change in ranking from a shared study offset was **0.0000** in all 30 studies. An earlier reduction from 59 % to 14 % in the undetermined share was **withdrawn** because the comparison used inconsistent definitions and allowed data leakage. The original confirmation set is **spent**. It cannot provide independent validation after repeated inspection.

[Measurement study and corrections](docs/measurement_decision_method.md) · [Reproducibility review](docs/reproducibility/mic-review/README.md)

</details>

## Citation and credits

Built by **Team XJTLU-Software** for **iGEM 2026**. See the [team wiki](https://2026.igem.wiki/xjtlu-software/), [iGEM competition repository](https://gitlab.igem.org/2026/software/xjtlu-software/ampilot) and [responsible AI guidelines](.claude/RESPONSIBLE_AI_USE.md). This GitHub edition includes subsequent work on the interface and the agent. The initial public snapshot omits private development history and local machine paths.

Use [CITATION.cff](CITATION.cff) to cite the software. Cite the [Zenodo archive](https://doi.org/10.5281/zenodo.23029749) for the data and model files. Cite TC-SRF-AMP separately if you use it.

**[Apache License 2.0](LICENSE)** applies to the software. See [NOTICE](NOTICE) and [Python dependency notices](THIRD_PARTY_NOTICES.python.txt). Source databases, model weights, TC-SRF-AMP and the two external programs have their own terms. Verify them before redistributing those materials.

<p align="center"><a href="https://ampilotlab.com/"><img src="frontend/public/brand/ampilot-mark-96.png" width="50" alt="AMPilot mascot"></a><br><a href="#quick-start">Quick start</a> · <a href="https://ampilotlab.com/">Open Studio</a> · <a href="https://2026.igem.wiki/xjtlu-software/">Team wiki</a></p>
