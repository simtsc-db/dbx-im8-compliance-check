# IM8 Reform Compliance Assessment — Databricks Platform

Automated compliance assessment of the Databricks platform against Singapore's
[IM8 Reform](https://docs.standards.tech.gov.sg/) security controls (Instruction Manual 8),
codified in [OSCAL format](https://github.com/GovTechSG/tech-standards) by GovTech Singapore.

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│  Data Sources                                                    │
│  ┌──────────────────────┐  ┌──────────────────────────────────┐ │
│  │ GovTechSG/           │  │ Databricks Public Docs           │ │
│  │ tech-standards (OSCAL)│  │ + Trust & Security Center        │ │
│  └──────────┬───────────┘  └──────────────┬───────────────────┘ │
└─────────────┼─────────────────────────────┼─────────────────────┘
              │                             │
              ▼                             ▼
┌─────────────────────────┐  ┌─────────────────────────────────┐
│ 1. Parser Notebook      │  │ 2. Evidence Agent Notebook       │
│    (deterministic)      │  │    (LLM-based, per cloud)        │
│    im8_parser.py        │  │    im8_evidence_agent.py         │
└──────────┬──────────────┘  └──────────────┬──────────────────┘
           │                                │
           ▼                                ▼
┌──────────────────────────────────────────────────────────────┐
│  Lakebase (Managed PostgreSQL)                                │
│  ┌─────────────────────┐  ┌────────────────────────────────┐ │
│  │ im8_requirements     │  │ im8_evidence                    │ │
│  │ PK: (catalog_version,│  │ PK: (requirement_id, cloud,     │ │
│  │     id)              │  │     catalog_version)             │ │
│  └──────────┬──────────┘  └──────────────┬─────────────────┘ │
└─────────────┼─────────────────────────────┼──────────────────┘
              │          JOIN               │
              └──────────┬──────────────────┘
                         ▼
┌──────────────────────────────────────────────────────────────┐
│  APX App (React + FastAPI)                                    │
│  - Dashboard with donut chart, bar charts, profile coverage   │
│  - Filterable controls table with per-cloud evidence          │
│  - Version selector (filter by IM8 Reform catalog version)    │
│  - CSV export                                                 │
└──────────────────────────────────────────────────────────────┘
```

## Prerequisites

| Tool | Version | Install |
|------|---------|---------|
| Databricks CLI | >= 0.290 | `brew install databricks` |
| apx | latest | `uv tool install apx` |
| uv | >= 0.10 | `brew install uv` |
| bun | >= 1.0 | `brew install bun` |
| Python | >= 3.11 | via uv |

You also need a configured Databricks CLI profile. The default profile used is
`fe-vm-serverless-sandbox-simtsc-new`. To use a different profile, edit
`workspace.profile` in `databricks.yml`.

## Quick Start

```bash
# Clone the repository
git clone <repo-url> && cd IM8

# Clone the IM8 tech-standards OSCAL data
git clone https://github.com/GovTechSG/tech-standards.git

# Install Python dependencies
cd app && uv sync && cd ..

# Install frontend dependencies
cd app && bun install && cd ..
```

## Deployment (Command Line)

Everything is managed via a single Databricks Asset Bundle (DABs). All
resources — Lakebase database, App, and Jobs — are deployed together.

### Build the App (required before first deploy)

```bash
cd app && apx build && cd ..
```

This builds the React frontend and Python wheel into `app/.build/`.

### Deploy All Resources

```bash
# Deploy to dev target (default)
databricks bundle deploy

# Deploy to a specific target
databricks bundle deploy -t dev
```

This provisions:
- **Lakebase instance** `im8-assess-db` (CU_1 capacity)
- **Databricks App** `im8-assess` (React + FastAPI)
- **Job** `im8-parser` (OSCAL parser)
- **Job** `im8-evidence-agent` (LLM evidence gatherer)

### Run the Parser (populate requirements)

```bash
databricks bundle run im8-parser
```

Parses the GovTechSG/tech-standards OSCAL catalog, resolves all references,
parameters, and profile inheritance, then upserts into the `im8_requirements`
table.

### Run the Evidence Agent (gather compliance evidence)

```bash
databricks bundle run im8-evidence-agent
```

Reads requirements from the database, fetches Databricks public documentation,
and uses Foundation Model API to assess each control per cloud (AWS, Azure, GCP).
Results are upserted into the `im8_evidence` table.

### Validate Bundle

```bash
databricks bundle validate
```

### Destroy Resources

```bash
databricks bundle destroy
```

## Local Development

```bash
cd app

# Start all dev servers (backend + frontend + OpenAPI watcher)
apx dev start

# View logs
apx dev logs -f

# Check for TypeScript/Python errors
apx dev check

# Stop dev servers
apx dev stop
```

The app runs at `http://localhost:8888` in dev mode with hot reload.

## Project Structure

```
IM8/
├── databricks.yml              # Root DABs bundle (DB instance, jobs)
├── notebooks/
│   ├── im8_parser.py           # Deterministic OSCAL parser → Lakebase
│   └── im8_evidence_agent.py   # LLM-based evidence gatherer → Lakebase
├── app/                        # APX full-stack application
│   ├── databricks.yml          # App DABs resource (included from root)
│   ├── app.yml                 # App runtime config (uvicorn)
│   ├── pyproject.toml          # Python deps (FastAPI, SQLModel)
│   ├── package.json            # Frontend deps (React, TanStack)
│   └── src/im8_compliance/
│       ├── backend/
│       │   ├── app.py          # FastAPI entry point
│       │   ├── router.py       # API routes (read-only JOINs)
│       │   ├── models.py       # SQLModel + Pydantic schemas
│       │   ├── oscal_parser.py # OSCAL parsing library
│       │   └── core/           # DI, config, Lakebase engine
│       └── ui/
│           ├── routes/         # TanStack Router pages
│           ├── components/     # Dashboard, charts, filters
│           └── lib/api.ts      # Generated API client
└── tech-standards/             # GovTechSG OSCAL data (git submodule)
```

## Data Model

### `im8_requirements` (populated by parser)

| Column | Type | Description |
|--------|------|-------------|
| `catalog_version` | VARCHAR(20) | IM8 Reform version (e.g. `2025.05.13`) |
| `id` | VARCHAR(20) | Control ID (e.g. `as-1`, `ns-10`) |
| `title` | VARCHAR(500) | Control title |
| `statement` | TEXT | Full requirement statement (params resolved) |
| `recommendations` | TEXT | Guidance / recommendations |
| `risk_rationale` | TEXT | Risk statement |
| `references` | TEXT | Semicolon-separated reference texts |
| `ssp_profile_level` | TEXT | Semicolon-separated profile titles |
| `last_modified` | DATE | Control last modified date |
| `group_id` | VARCHAR(20) | Control group (e.g. `as`, `ns`) |
| `profile_*` | BOOLEAN | Profile membership flags (6 columns) |

**Primary key**: `(catalog_version, id)`

### `im8_evidence` (populated by agent)

| Column | Type | Description |
|--------|------|-------------|
| `requirement_id` | VARCHAR(20) | Maps to `im8_requirements.id` |
| `cloud` | VARCHAR(10) | `aws`, `azure`, or `gcp` |
| `compliance_status` | VARCHAR(50) | Assessment status |
| `databricks_capability` | TEXT | How Databricks addresses this control |
| `evidence_urls` | TEXT | JSON array of documentation URLs |
| `cloud_notes` | TEXT | Cloud-specific notes |
| `assessed_by` | VARCHAR(100) | Model used for assessment |
| `assessed_at` | TIMESTAMPTZ | When assessment was performed |
| `catalog_version` | VARCHAR(20) | Links to requirements version |

**Primary key**: `(requirement_id, cloud, catalog_version)`

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/version` | App version |
| GET | `/api/catalog-versions` | List available IM8 catalog versions |
| GET | `/api/assessment/summary` | Summary stats (by status, group, profile) |
| GET | `/api/assessment/controls` | Controls with joined evidence |
| GET | `/api/assessment/export/csv` | CSV download |

All assessment endpoints accept an optional `catalog_version` query parameter
to filter by IM8 Reform version. Defaults to the latest version.

## How the Evidence Agent Works

1. Reads all requirements from `im8_requirements` for the latest catalog version
2. Fetches ~24 Databricks documentation pages (security, networking, auth, etc.)
3. Groups controls by control group (AS, NS, AC, etc.)
4. For each group, sends a structured prompt to Foundation Model API with:
   - The control requirements
   - The fetched documentation as context
   - Instructions to assess per-cloud (AWS, Azure, GCP)
5. Parses structured JSON responses
6. Upserts results into `im8_evidence` with one row per (control, cloud)

The agent is configured to **never guess** — if documentation doesn't clearly
address a control, it returns "Insufficient Information".

## Configuration

### Databricks Profile

Edit `workspace.profile` in `databricks.yml`:

```yaml
workspace:
  profile: your-profile-name
```

### Foundation Model

The evidence agent defaults to `databricks-claude-sonnet-4`. Override via job parameter:

```bash
databricks bundle run im8-evidence-agent -- --model_name=databricks-claude-sonnet-4
```

### Lakebase Instance

The database instance name is `im8-assess-db` with capacity `CU_1`.
To change capacity, edit the `database_instances` section in `databricks.yml`.

### Serverless Compute

Both jobs run on serverless compute (no cluster configuration needed).
The workspace must have serverless compute enabled.
