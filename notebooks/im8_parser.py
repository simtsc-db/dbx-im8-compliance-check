# Databricks notebook source
# MAGIC %md
# MAGIC # IM8 Reform OSCAL Parser → Lakebase
# MAGIC
# MAGIC Deterministic parser that:
# MAGIC 1. Clones/pulls `GovTechSG/tech-standards` OSCAL repository
# MAGIC 2. Parses the IM8 Reform catalog with full reference resolution (params, markdown refs, nested parts)
# MAGIC 3. Resolves profile inheritance (Low/Medium Risk, Levels 0-2)
# MAGIC 4. Upserts requirements into Lakebase `im8_requirements` table keyed on `(catalog_version, id)`
# MAGIC
# MAGIC **Output schema** matches the im8-lite-catalog.xlsx format plus metadata fields.

# COMMAND ----------

# MAGIC %pip install "psycopg[binary]>=3.2" "databricks-sdk>=0.74.0"
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

import json
import os
import re
import subprocess
from datetime import datetime, timezone

# ---------------------------------------------------------------------------
# 1. Clone / pull tech-standards repository
# ---------------------------------------------------------------------------

REPO_URL = "https://github.com/GovTechSG/tech-standards.git"
REPO_DIR = "/tmp/tech-standards"

if not os.path.exists(REPO_DIR):
    subprocess.run(["git", "clone", "--depth", "1", REPO_URL, REPO_DIR], check=True)
else:
    subprocess.run(["git", "-C", REPO_DIR, "pull", "--ff-only"], check=True)

CATALOG_PATH = os.path.join(REPO_DIR, "catalogs", "im8-reform.json")
PROFILES_DIR = os.path.join(REPO_DIR, "profiles")

print(f"Catalog: {CATALOG_PATH}")
print(f"Profiles: {sorted(os.listdir(PROFILES_DIR))}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. OSCAL Parser (deterministic, fully resolved)

# COMMAND ----------

def _load_json(path: str) -> dict:
    with open(path) as f:
        return json.load(f)


# --- Back-matter resource resolution ---

def _build_resource_lookup(catalog: dict) -> dict:
    """Build UUID → {title, url, citation} lookup from back-matter."""
    resources = catalog.get("back-matter", {}).get("resources", [])
    lookup = {}
    for r in resources:
        url = ""
        rlinks = r.get("rlinks", [])
        if rlinks:
            url = rlinks[0].get("href", "")
        lookup[r["uuid"]] = {
            "title": r.get("title", ""),
            "url": url,
            "citation": r.get("citation", {}).get("text", ""),
        }
    return lookup


def _resolve_markdown_refs(prose: str, resources: dict) -> str:
    """Resolve OSCAL markdown [text](#uuid) → [text](actual_url) via back-matter."""
    def _replacer(match):
        text = match.group(1)
        ref_uuid = match.group(2)
        res = resources.get(ref_uuid, {})
        url = res.get("url", "")
        if url:
            return f"[{text}]({url})"
        return text
    return re.sub(r"\[([^\]]+)\]\(#([a-f0-9-]+)\)", _replacer, prose)


# --- Parameter resolution ---

def _resolve_params(prose: str, params: dict) -> str:
    """Resolve {{ insert: param, <id> }} → human-readable labels/choices."""
    def _replacer(match):
        param_id = match.group(1).strip()
        p = params.get(param_id, {})
        label = p.get("label", param_id)
        select = p.get("select", {})
        choices = select.get("choice", [])
        if choices:
            return f"[{' / '.join(choices)}]"
        return f"[{label}]"
    return re.sub(r"\{\{\s*insert:\s*param,\s*([^}]+)\s*\}\}", _replacer, prose)


# --- Parts flattening ---

def _flatten_parts(parts: list, params: dict, resources: dict, indent: int = 0) -> str:
    """Recursively flatten parts into a single string with sub-items as markdown bullets."""
    lines = []
    for part in parts:
        prose = part.get("prose", "")
        if prose:
            prose = _resolve_params(prose, params)
            prose = _resolve_markdown_refs(prose, resources)
            name = part.get("name", "")
            if name == "item":
                prefix = "  " * indent + "- "
                lines.append(f"{prefix}{prose}")
            else:
                lines.append(prose)
        nested = part.get("parts", [])
        if nested:
            lines.append(_flatten_parts(nested, params, resources, indent + 1))
    return "\n".join(lines)


# --- Main catalog parser ---

def parse_catalog(catalog_path: str) -> tuple[dict, list[dict]]:
    """
    Parse OSCAL catalog into flat list of control dicts with all fields resolved.
    Returns (catalog_metadata, controls_list).
    """
    data = _load_json(catalog_path)
    catalog = data.get("catalog", data)
    metadata = catalog.get("metadata", {})
    resources = _build_resource_lookup(catalog)

    controls = []
    for group in catalog.get("groups", []):
        group_id = group["id"]
        group_title = group["title"]

        for ctrl in group.get("controls", []):
            # Build param lookup for this control
            params = {p["id"]: p for p in ctrl.get("params", [])}

            # Extract props
            risk_statement = published = last_modified = ""
            for prop in ctrl.get("props", []):
                if prop["name"] == "risk-statement":
                    risk_statement = prop["value"]
                elif prop["name"] == "published":
                    published = prop["value"]
                elif prop["name"] == "last-modified":
                    last_modified = prop["value"]

            # Extract and flatten parts: statement + guidance
            statement = ""
            guidance = ""
            for part in ctrl.get("parts", []):
                if part.get("name") == "statement":
                    top_prose = part.get("prose", "")
                    top_prose = _resolve_params(top_prose, params)
                    top_prose = _resolve_markdown_refs(top_prose, resources)
                    nested = part.get("parts", [])
                    if nested:
                        items = _flatten_parts(nested, params, resources, indent=0)
                        statement = f"{top_prose}\n{items}" if top_prose else items
                    else:
                        statement = top_prose
                elif part.get("name") == "guidance":
                    top_prose = part.get("prose", "")
                    top_prose = _resolve_params(top_prose, params)
                    top_prose = _resolve_markdown_refs(top_prose, resources)
                    nested = part.get("parts", [])
                    if nested:
                        items = _flatten_parts(nested, params, resources, indent=0)
                        guidance = f"{top_prose}\n{items}" if top_prose else items
                    else:
                        guidance = top_prose

            # Extract references (link texts with resolved URLs)
            ref_parts = []
            for link in ctrl.get("links", []):
                uuid_ref = link.get("href", "").lstrip("#")
                res = resources.get(uuid_ref, {})
                text = link.get("text", "")
                url = res.get("url", "")
                if text:
                    if url:
                        ref_parts.append(f"[{text}]({url})")
                    else:
                        ref_parts.append(text)
            references_str = ";".join(ref_parts)

            controls.append({
                "control_id": ctrl["id"],
                "control_title": ctrl["title"],
                "group_id": group_id,
                "group_title": group_title,
                "statement": statement.strip(),
                "recommendations": guidance.strip(),
                "risk_rationale": risk_statement,
                "references": references_str,
                "published": published,
                "last_modified": last_modified,
            })

    return metadata, controls


metadata, controls = parse_catalog(CATALOG_PATH)
catalog_version = metadata.get("version", "unknown")
catalog_last_modified_str = metadata.get("last-modified", "")

print(f"Catalog version: {catalog_version}")
print(f"Catalog last modified: {catalog_last_modified_str}")
print(f"Parsed {len(controls)} controls")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. Profile Resolution (with inheritance)

# COMMAND ----------

def resolve_profiles(profiles_dir: str) -> dict:
    """Resolve all profiles with inheritance. Returns {label: set_of_control_ids}."""
    files = [
        "low-risk-level-0.json", "low-risk-level-1.json", "low-risk-level-2.json",
        "medium-risk-level-0.json", "medium-risk-level-1.json", "medium-risk-level-2.json",
    ]
    raw = {}
    for pf in files:
        path = os.path.join(profiles_dir, pf)
        if not os.path.exists(path):
            continue
        data = _load_json(path)
        profile = data.get("profile", data)
        meta = profile.get("metadata", {})
        label = next(
            (p["value"] for p in meta.get("props", []) if p["name"] == "label"),
            pf.replace(".json", ""),
        )
        ids = set()
        imports_profiles = []
        for imp in profile.get("imports", []):
            if "include-all" in imp:
                imports_profiles.append(imp["href"])
            for ic in imp.get("include-controls", []):
                ids.update(ic.get("with-ids", []))
        raw[pf] = {"label": label, "control_ids": ids, "imports_profiles": imports_profiles}

    resolved = {}

    def _resolve(filename):
        if filename in resolved:
            return resolved[filename]
        p = raw.get(filename, {})
        ids = set(p.get("control_ids", set()))
        for href in p.get("imports_profiles", []):
            ids |= _resolve(href.split("/")[-1])
        resolved[filename] = ids
        return ids

    result = {}
    for pf in files:
        if pf in raw:
            _resolve(pf)
            result[raw[pf]["label"]] = resolved[pf]
    return result


# Human-readable label mapping
PROFILE_LABELS = {
    "low-risk-level-0": "Low-Risk Level 0",
    "low-risk-level-1": "Low-Risk Level 1",
    "low-risk-level-2": "Low-Risk Level 2",
    "medium-risk-level-0": "Medium-Risk Level 0",
    "medium-risk-level-1": "Medium-Risk Level 1",
    "medium-risk-level-2": "Medium-Risk Level 2",
}

# DB column mapping
PROFILE_COLUMNS = {
    "low-risk-level-0": "profile_low_risk_level_0",
    "low-risk-level-1": "profile_low_risk_level_1",
    "low-risk-level-2": "profile_low_risk_level_2",
    "medium-risk-level-0": "profile_medium_risk_level_0",
    "medium-risk-level-1": "profile_medium_risk_level_1",
    "medium-risk-level-2": "profile_medium_risk_level_2",
}

profiles = resolve_profiles(PROFILES_DIR)
for label, ids in profiles.items():
    print(f"  {label}: {len(ids)} controls")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. Build requirement rows

# COMMAND ----------

def build_ssp_profile_level(control_id: str, profiles: dict) -> str:
    """Build semicolon-separated SSP-Profile Level string for a control."""
    levels = []
    for raw_label, control_ids in profiles.items():
        if control_id in control_ids:
            human_label = PROFILE_LABELS.get(raw_label, raw_label)
            levels.append(human_label)
    return ";".join(sorted(levels))


def build_profile_booleans(control_id: str, profiles: dict) -> dict:
    """Build per-profile boolean columns."""
    booleans = {}
    for raw_label in PROFILE_COLUMNS:
        col = PROFILE_COLUMNS[raw_label]
        booleans[col] = control_id in profiles.get(raw_label, set())
    return booleans


# Parse catalog_last_modified into datetime
catalog_last_modified = None
if catalog_last_modified_str:
    try:
        catalog_last_modified = datetime.fromisoformat(catalog_last_modified_str)
    except ValueError:
        pass

ingested_at = datetime.now(timezone.utc)

rows = []
for ctrl in controls:
    ssp = build_ssp_profile_level(ctrl["control_id"], profiles)
    bools = build_profile_booleans(ctrl["control_id"], profiles)

    # Parse dates
    pub_date = None
    if ctrl["published"]:
        try:
            pub_date = datetime.strptime(ctrl["published"], "%Y-%m-%d").date()
        except ValueError:
            pass

    mod_date = None
    if ctrl["last_modified"]:
        try:
            mod_date = datetime.strptime(ctrl["last_modified"], "%Y-%m-%d").date()
        except ValueError:
            pass

    row = {
        "catalog_version": catalog_version,
        "id": ctrl["control_id"],
        "title": ctrl["control_title"],
        "statement": ctrl["statement"],
        "recommendations": ctrl["recommendations"],
        "risk_rationale": ctrl["risk_rationale"],
        "references": ctrl["references"],
        "ssp_profile_level": ssp,
        "last_modified": mod_date,
        "catalog_last_modified": catalog_last_modified,
        "group_id": ctrl["group_id"],
        "group_title": ctrl["group_title"],
        "published": pub_date,
        "ingested_at": ingested_at,
        **bools,
    }
    rows.append(row)

print(f"Built {len(rows)} requirement rows for catalog version {catalog_version}")
# Show sample
for r in rows[:3]:
    print(f"  {r['id']}: {r['title']} | profiles: {r['ssp_profile_level'][:60]}...")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 5. Connect to Lakebase and upsert

# COMMAND ----------

import psycopg
from databricks.sdk import WorkspaceClient

INSTANCE_NAME = "im8-assess-db"
DB_NAME = "im8app"

w = WorkspaceClient()

# Get instance connection details
instance = w.database.get_database_instance(INSTANCE_NAME)
host = instance.read_write_dns
user = w.config.client_id or w.current_user.me().user_name

# Generate short-lived credential
cred = w.database.generate_database_credential(instance_names=[INSTANCE_NAME])

print(f"Connecting to Lakebase: host={host}, user={user}, db={DB_NAME}")

conn = psycopg.connect(
    host=host,
    port=5432,
    dbname=DB_NAME,
    user=user,
    password=cred.token,
    sslmode="require",
    autocommit=False,
)
print("Connected to Lakebase successfully")

# COMMAND ----------

# MAGIC %md
# MAGIC ### Create table if not exists

# COMMAND ----------

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS im8_requirements (
    catalog_version     TEXT NOT NULL,
    id                  TEXT NOT NULL,
    title               TEXT NOT NULL,
    statement           TEXT DEFAULT '',
    recommendations     TEXT DEFAULT '',
    risk_rationale      TEXT DEFAULT '',
    "references"        TEXT DEFAULT '',
    ssp_profile_level   TEXT DEFAULT '',
    last_modified       DATE,
    catalog_last_modified TIMESTAMPTZ,
    group_id            TEXT,
    group_title         TEXT,
    published           DATE,
    profile_low_risk_level_0    BOOLEAN DEFAULT FALSE,
    profile_low_risk_level_1    BOOLEAN DEFAULT FALSE,
    profile_low_risk_level_2    BOOLEAN DEFAULT FALSE,
    profile_medium_risk_level_0 BOOLEAN DEFAULT FALSE,
    profile_medium_risk_level_1 BOOLEAN DEFAULT FALSE,
    profile_medium_risk_level_2 BOOLEAN DEFAULT FALSE,
    ingested_at         TIMESTAMPTZ,
    PRIMARY KEY (catalog_version, id)
);
"""

with conn.cursor() as cur:
    cur.execute(CREATE_TABLE_SQL)
conn.commit()
print("Table im8_requirements ready")

# COMMAND ----------

# MAGIC %md
# MAGIC ### Upsert rows (INSERT ... ON CONFLICT DO UPDATE)

# COMMAND ----------

UPSERT_SQL = """
INSERT INTO im8_requirements (
    catalog_version, id, title, statement, recommendations, risk_rationale,
    "references", ssp_profile_level, last_modified, catalog_last_modified,
    group_id, group_title, published,
    profile_low_risk_level_0, profile_low_risk_level_1, profile_low_risk_level_2,
    profile_medium_risk_level_0, profile_medium_risk_level_1, profile_medium_risk_level_2,
    ingested_at
)
VALUES (
    %(catalog_version)s, %(id)s, %(title)s, %(statement)s, %(recommendations)s, %(risk_rationale)s,
    %(references)s, %(ssp_profile_level)s, %(last_modified)s, %(catalog_last_modified)s,
    %(group_id)s, %(group_title)s, %(published)s,
    %(profile_low_risk_level_0)s, %(profile_low_risk_level_1)s, %(profile_low_risk_level_2)s,
    %(profile_medium_risk_level_0)s, %(profile_medium_risk_level_1)s, %(profile_medium_risk_level_2)s,
    %(ingested_at)s
)
ON CONFLICT (catalog_version, id) DO UPDATE SET
    title = EXCLUDED.title,
    statement = EXCLUDED.statement,
    recommendations = EXCLUDED.recommendations,
    risk_rationale = EXCLUDED.risk_rationale,
    "references" = EXCLUDED."references",
    ssp_profile_level = EXCLUDED.ssp_profile_level,
    last_modified = EXCLUDED.last_modified,
    catalog_last_modified = EXCLUDED.catalog_last_modified,
    group_id = EXCLUDED.group_id,
    group_title = EXCLUDED.group_title,
    published = EXCLUDED.published,
    profile_low_risk_level_0 = EXCLUDED.profile_low_risk_level_0,
    profile_low_risk_level_1 = EXCLUDED.profile_low_risk_level_1,
    profile_low_risk_level_2 = EXCLUDED.profile_low_risk_level_2,
    profile_medium_risk_level_0 = EXCLUDED.profile_medium_risk_level_0,
    profile_medium_risk_level_1 = EXCLUDED.profile_medium_risk_level_1,
    profile_medium_risk_level_2 = EXCLUDED.profile_medium_risk_level_2,
    ingested_at = EXCLUDED.ingested_at
WHERE
    EXCLUDED.last_modified IS DISTINCT FROM im8_requirements.last_modified
    OR EXCLUDED.ingested_at > im8_requirements.ingested_at
"""

upserted = 0
with conn.cursor() as cur:
    for row in rows:
        cur.execute(UPSERT_SQL, row)
        upserted += cur.rowcount
conn.commit()
print(f"Upserted {upserted} rows into im8_requirements for catalog version {catalog_version}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 6. Verification

# COMMAND ----------

with conn.cursor() as cur:
    cur.execute(
        "SELECT catalog_version, COUNT(*), MAX(ingested_at) "
        "FROM im8_requirements GROUP BY catalog_version ORDER BY catalog_version DESC"
    )
    for row in cur.fetchall():
        print(f"  Version {row[0]}: {row[1]} controls, last ingested {row[2]}")

conn.close()
print("\nParser complete. Connection closed.")
