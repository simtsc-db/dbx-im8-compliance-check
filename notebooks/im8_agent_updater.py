# Databricks notebook source
# MAGIC %md
# MAGIC # IM8 Compliance Agent — Automated Assessment Updater
# MAGIC
# MAGIC This notebook uses Foundation Model API to read public Databricks documentation
# MAGIC and assess compliance against IM8 Reform controls. Results are written to
# MAGIC a Lakebase branch for versioning.
# MAGIC
# MAGIC ## How it works
# MAGIC 1. Parse IM8 OSCAL catalog (137 controls)
# MAGIC 2. Fetch key Databricks security documentation pages
# MAGIC 3. For each control group, call an LLM to assess compliance
# MAGIC 4. Write results to Lakebase (production branch)
# MAGIC 5. Record a new assessment version

# COMMAND ----------

# MAGIC %pip install beautifulsoup4 psycopg2-binary
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

import json
import os
import re
import subprocess
import time
from datetime import datetime, timezone

import requests
from bs4 import BeautifulSoup

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. Configuration

# COMMAND ----------

# Lakebase connection config — set via job parameters or widgets
dbutils.widgets.text("lakebase_project", "im8-compliance", "Lakebase Project ID")
dbutils.widgets.text("lakebase_branch", "production", "Lakebase Branch")
dbutils.widgets.text("db_name", "databricks_postgres", "Database Name")
dbutils.widgets.text("model_name", "databricks-claude-sonnet-4", "Foundation Model")

LAKEBASE_PROJECT = dbutils.widgets.get("lakebase_project")
LAKEBASE_BRANCH = dbutils.widgets.get("lakebase_branch")
DB_NAME = dbutils.widgets.get("db_name")
MODEL_NAME = dbutils.widgets.get("model_name")

print(f"Lakebase Project: {LAKEBASE_PROJECT}")
print(f"Lakebase Branch: {LAKEBASE_BRANCH}")
print(f"Model: {MODEL_NAME}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. Parse IM8 OSCAL Catalog

# COMMAND ----------

REPO_DIR = "/tmp/tech-standards"
if not os.path.exists(REPO_DIR):
    subprocess.run(["git", "clone", "https://github.com/GovTechSG/tech-standards.git", REPO_DIR], check=True)
else:
    subprocess.run(["git", "-C", REPO_DIR, "pull"], capture_output=True)

with open(os.path.join(REPO_DIR, "catalogs", "im8-reform.json")) as f:
    catalog = json.load(f)["catalog"]


def resolve_params(prose, params):
    def replacer(match):
        pid = match.group(1).strip()
        p = params.get(pid, {})
        label = p.get("label", pid)
        select = p.get("select", {})
        choices = select.get("choice", [])
        if choices:
            return f"[{' / '.join(choices)}]"
        return f"[{label}]"
    return re.sub(r"\{\{\s*insert:\s*param,\s*([^}]+)\s*\}\}", replacer, prose)


controls = []
for group in catalog.get("groups", []):
    for ctrl in group.get("controls", []):
        params = {p["id"]: p for p in ctrl.get("params", [])}
        statement = guidance = risk = ""
        for part in ctrl.get("parts", []):
            if part.get("name") == "statement":
                statement = resolve_params(part.get("prose", ""), params)
            elif part.get("name") == "guidance":
                guidance = resolve_params(part.get("prose", ""), params)
        for prop in ctrl.get("props", []):
            if prop.get("name") == "risk-statement":
                risk = prop.get("value", "")
        controls.append({
            "control_id": ctrl["id"], "control_title": ctrl["title"],
            "group_id": group["id"], "group_title": group["title"],
            "statement": statement, "guidance": guidance, "risk_statement": risk,
        })

# Resolve profiles
def resolve_profiles(profiles_dir):
    files = ["low-risk-level-0.json", "low-risk-level-1.json", "low-risk-level-2.json",
             "medium-risk-level-0.json", "medium-risk-level-1.json", "medium-risk-level-2.json"]
    raw = {}
    for pf in files:
        path = os.path.join(profiles_dir, pf)
        if not os.path.exists(path):
            continue
        with open(path) as f:
            profile = json.load(f).get("profile", {})
        meta = profile.get("metadata", {})
        label = next((p["value"] for p in meta.get("props", []) if p["name"] == "label"), pf)
        ids = set()
        imports_profiles = []
        for imp in profile.get("imports", []):
            if "include-all" in imp:
                imports_profiles.append(imp["href"])
            for ic in imp.get("include-controls", []):
                ids.update(ic.get("with-ids", []))
        raw[pf] = {"label": label, "control_ids": ids, "imports_profiles": imports_profiles}
    resolved = {}
    def _resolve(fn):
        if fn in resolved:
            return resolved[fn]
        p = raw.get(fn, {})
        ids = set(p.get("control_ids", set()))
        for href in p.get("imports_profiles", []):
            ids |= _resolve(href.split("/")[-1])
        resolved[fn] = ids
        return ids
    result = {}
    for pf in files:
        if pf in raw:
            _resolve(pf)
            result[raw[pf]["label"]] = resolved[pf]
    return result

profiles = resolve_profiles(os.path.join(REPO_DIR, "profiles"))
print(f"Parsed {len(controls)} controls, {len(profiles)} profiles")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. Fetch Databricks Security Documentation

# COMMAND ----------

DOC_URLS = {
    "security_overview": "https://docs.databricks.com/aws/en/security/",
    "encryption_keys": "https://docs.databricks.com/aws/en/security/keys/",
    "cmk": "https://docs.databricks.com/aws/en/security/keys/customer-managed-keys",
    "encrypt_otw": "https://docs.databricks.com/aws/en/security/keys/encrypt-otw",
    "networking": "https://docs.databricks.com/aws/en/security/network/",
    "privatelink": "https://docs.databricks.com/aws/en/security/network/concepts/privatelink-concepts",
    "ip_access_lists": "https://docs.databricks.com/aws/en/security/network/front-end/ip-access-list",
    "serverless_network": "https://docs.databricks.com/aws/en/security/network/serverless-network-security/",
    "audit_logs": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs",
    "unity_catalog_acl": "https://docs.databricks.com/aws/en/data-governance/unity-catalog/access-control",
    "sso": "https://docs.databricks.com/aws/en/security/auth/single-sign-on/",
    "auth_overview": "https://docs.databricks.com/aws/en/security/auth/",
    "secrets": "https://docs.databricks.com/aws/en/security/secrets/",
    "scim": "https://docs.databricks.com/aws/en/admin/users-groups/scim/",
    "disaster_recovery": "https://docs.databricks.com/aws/en/admin/disaster-recovery",
    "trust_compliance": "https://www.databricks.com/trust/compliance",
    "trust_security": "https://www.databricks.com/trust/security-features",
}

docs_content = {}
for name, url in DOC_URLS.items():
    try:
        resp = requests.get(url, timeout=30, headers={"User-Agent": "Databricks-IM8-Agent/1.0"})
        if resp.status_code == 200:
            soup = BeautifulSoup(resp.text, "html.parser")
            # Remove scripts, styles, nav
            for tag in soup(["script", "style", "nav", "header", "footer"]):
                tag.decompose()
            text = soup.get_text(separator="\n", strip=True)
            # Truncate to ~4000 chars to fit context windows
            docs_content[name] = text[:4000]
            print(f"  Fetched {name}: {len(text)} chars (truncated to {len(docs_content[name])})")
        else:
            print(f"  WARN: {name} returned {resp.status_code}")
    except Exception as e:
        print(f"  ERROR fetching {name}: {e}")

print(f"\nFetched {len(docs_content)} documentation pages")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. Assess Controls with Foundation Model

# COMMAND ----------

from openai import OpenAI

client = OpenAI(
    api_key=dbutils.notebook.entry_point.getDbutils().notebook().getContext().apiToken().get(),
    base_url=f"{spark.conf.get('spark.databricks.workspaceUrl').rstrip('/')}/serving-endpoints",
)

# Build documentation context (concatenate all docs)
all_docs = "\n\n---\n\n".join(
    f"## {name}\n{content}" for name, content in docs_content.items()
)

# Group controls by group_id for batch processing
from collections import defaultdict
groups = defaultdict(list)
for c in controls:
    groups[c["group_id"]].append(c)

VALID_STATUSES = [
    "Compliant", "Partially Compliant", "Shared Responsibility",
    "Customer Responsibility", "Not Applicable", "Insufficient Information"
]

assessment_results = []

for group_id, group_controls in groups.items():
    group_title = group_controls[0]["group_title"]
    print(f"\nAssessing {group_id.upper()} - {group_title} ({len(group_controls)} controls)...")

    controls_text = "\n".join(
        f"- {c['control_id']}: {c['control_title']} — {c['statement']}"
        for c in group_controls
    )

    prompt = f"""You are assessing Databricks platform compliance against Singapore IM8 Reform security controls.

Based ONLY on the Databricks documentation provided below, assess each control.
Do NOT guess or make things up. If the documentation does not clearly address a control, use "Insufficient Information".

For each control, determine:
1. compliance_status: One of: {json.dumps(VALID_STATUSES)}
2. databricks_capability: A factual description of how Databricks addresses this (or why it doesn't apply). 2-3 sentences max.
3. evidence_url_aws: The most relevant AWS docs URL (https://docs.databricks.com/aws/en/...)
4. evidence_url_azure: The equivalent Azure docs URL (https://learn.microsoft.com/en-us/azure/databricks/...)
5. evidence_url_gcp: The equivalent GCP docs URL (https://docs.databricks.com/gcp/en/...)
6. cloud_note_aws: Any AWS-specific notes (empty string if same across clouds)
7. cloud_note_azure: Any Azure-specific notes (empty string if same across clouds)
8. cloud_note_gcp: Any GCP-specific notes (empty string if same across clouds)

Guidelines:
- "Compliant" = Databricks directly provides the capability
- "Partially Compliant" = Databricks addresses some aspects but not all
- "Shared Responsibility" = Both Databricks and customer must act
- "Customer Responsibility" = Customer must implement; Databricks provides tools
- "Not Applicable" = Control doesn't apply to Databricks as a SaaS platform
- "Insufficient Information" = Can't determine from available documentation

Controls to assess:
{controls_text}

Databricks Documentation:
{all_docs[:15000]}

Respond with a JSON array of objects, one per control. Each object must have:
control_id, compliance_status, databricks_capability, evidence_url_aws, evidence_url_azure, evidence_url_gcp, cloud_note_aws, cloud_note_azure, cloud_note_gcp
"""

    try:
        response = client.chat.completions.create(
            model=MODEL_NAME,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=4096,
            temperature=0.1,
        )
        content = response.choices[0].message.content

        # Extract JSON from response (may be wrapped in ```json blocks)
        json_match = re.search(r"\[[\s\S]*\]", content)
        if json_match:
            results = json.loads(json_match.group())
            for r in results:
                # Validate status
                if r.get("compliance_status") not in VALID_STATUSES:
                    r["compliance_status"] = "Insufficient Information"
                assessment_results.append(r)
            print(f"  Got {len(results)} assessments")
        else:
            print(f"  WARN: Could not parse JSON from response for {group_id}")
            for c in group_controls:
                assessment_results.append({
                    "control_id": c["control_id"],
                    "compliance_status": "Insufficient Information",
                    "databricks_capability": "LLM assessment failed to produce valid output.",
                    "evidence_url_aws": "", "evidence_url_azure": "", "evidence_url_gcp": "",
                    "cloud_note_aws": "", "cloud_note_azure": "", "cloud_note_gcp": "",
                })
    except Exception as e:
        print(f"  ERROR: {e}")
        for c in group_controls:
            assessment_results.append({
                "control_id": c["control_id"],
                "compliance_status": "Insufficient Information",
                "databricks_capability": f"LLM assessment error: {str(e)[:200]}",
                "evidence_url_aws": "", "evidence_url_azure": "", "evidence_url_gcp": "",
                "cloud_note_aws": "", "cloud_note_azure": "", "cloud_note_gcp": "",
            })

print(f"\nTotal assessments: {len(assessment_results)}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 5. Merge with OSCAL control data and profiles

# COMMAND ----------

# Build lookup from LLM results
llm_lookup = {r["control_id"]: r for r in assessment_results}

# Build final rows
final_rows = []
for ctrl in controls:
    cid = ctrl["control_id"]
    llm = llm_lookup.get(cid, {
        "compliance_status": "Insufficient Information",
        "databricks_capability": "Not assessed.",
        "evidence_url_aws": "", "evidence_url_azure": "", "evidence_url_gcp": "",
        "cloud_note_aws": "", "cloud_note_azure": "", "cloud_note_gcp": "",
    })
    final_rows.append({
        **ctrl,
        "compliance_status": llm["compliance_status"],
        "databricks_capability": llm.get("databricks_capability", ""),
        "evidence_url": llm.get("evidence_url_aws", ""),
        "evidence_url_aws": llm.get("evidence_url_aws", ""),
        "evidence_url_azure": llm.get("evidence_url_azure", ""),
        "evidence_url_gcp": llm.get("evidence_url_gcp", ""),
        "cloud_note_aws": llm.get("cloud_note_aws", ""),
        "cloud_note_azure": llm.get("cloud_note_azure", ""),
        "cloud_note_gcp": llm.get("cloud_note_gcp", ""),
        "notes": f"AI-assessed on {datetime.now(timezone.utc).strftime('%Y-%m-%d')} using {MODEL_NAME}",
        "profile_low_risk_level_0": cid in profiles.get("low-risk-level-0", set()),
        "profile_low_risk_level_1": cid in profiles.get("low-risk-level-1", set()),
        "profile_low_risk_level_2": cid in profiles.get("low-risk-level-2", set()),
        "profile_medium_risk_level_0": cid in profiles.get("medium-risk-level-0", set()),
        "profile_medium_risk_level_1": cid in profiles.get("medium-risk-level-1", set()),
        "profile_medium_risk_level_2": cid in profiles.get("medium-risk-level-2", set()),
    })

print(f"Final rows: {len(final_rows)}")

# Summary
from collections import Counter
status_counts = Counter(r["compliance_status"] for r in final_rows)
for s, c in status_counts.most_common():
    print(f"  {s}: {c}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 6. Write to Lakebase

# COMMAND ----------

import psycopg2

# Get Lakebase connection details via Databricks SDK
from databricks.sdk import WorkspaceClient
w = WorkspaceClient()

# Get endpoint host for the branch
endpoint_path = f"projects/{LAKEBASE_PROJECT}/branches/{LAKEBASE_BRANCH}/endpoints/primary"
branch_path = f"projects/{LAKEBASE_PROJECT}/branches/{LAKEBASE_BRANCH}"

resp = w.api_client.do("GET", f"/api/2.0/postgres/{branch_path}/endpoints")
endpoints = resp.get("endpoints", [resp]) if isinstance(resp, dict) else resp
host = endpoints[0]["status"]["hosts"]["host"] if endpoints else None

if not host:
    # Fallback: try listing
    resp2 = w.api_client.do("GET", f"/api/2.0/postgres/{branch_path}/endpoints")
    print(f"Endpoint response: {json.dumps(resp2, indent=2)}")
    raise ValueError("Could not find Lakebase endpoint host")

# Generate OAuth credential
cred_resp = w.api_client.do("POST", f"/api/2.0/postgres/{endpoint_path}:generateCredential")
token = cred_resp["token"]
email = w.current_user.me().user_name

print(f"Connecting to Lakebase: {host} as {email}")

conn = psycopg2.connect(
    host=host, port=5432, database=DB_NAME,
    user=email, password=token, sslmode="require"
)
cur = conn.cursor()

# Create tables if not exist
cur.execute("""
CREATE TABLE IF NOT EXISTS assessment_versions (
    id SERIAL PRIMARY KEY,
    version_label VARCHAR(50) NOT NULL,
    description TEXT DEFAULT '',
    created_at TIMESTAMP DEFAULT NOW(),
    is_current BOOLEAN DEFAULT TRUE
)
""")

cur.execute("""
CREATE TABLE IF NOT EXISTS assessment_controls (
    id SERIAL PRIMARY KEY,
    version_id INTEGER REFERENCES assessment_versions(id),
    control_id VARCHAR(20) NOT NULL,
    control_title VARCHAR(200) NOT NULL,
    group_id VARCHAR(10) NOT NULL,
    group_title VARCHAR(200) NOT NULL,
    statement TEXT DEFAULT '',
    guidance TEXT DEFAULT '',
    risk_statement TEXT DEFAULT '',
    compliance_status VARCHAR(50) NOT NULL,
    databricks_capability TEXT DEFAULT '',
    evidence_url TEXT DEFAULT '',
    evidence_url_aws TEXT DEFAULT '',
    evidence_url_azure TEXT DEFAULT '',
    evidence_url_gcp TEXT DEFAULT '',
    cloud_note_aws TEXT DEFAULT '',
    cloud_note_azure TEXT DEFAULT '',
    cloud_note_gcp TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    profile_low_risk_level_0 BOOLEAN DEFAULT FALSE,
    profile_low_risk_level_1 BOOLEAN DEFAULT FALSE,
    profile_low_risk_level_2 BOOLEAN DEFAULT FALSE,
    profile_medium_risk_level_0 BOOLEAN DEFAULT FALSE,
    profile_medium_risk_level_1 BOOLEAN DEFAULT FALSE,
    profile_medium_risk_level_2 BOOLEAN DEFAULT FALSE
)
""")

# Unset current on existing versions
cur.execute("UPDATE assessment_versions SET is_current = FALSE WHERE is_current = TRUE")

# Create new version
version_label = f"agent-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M')}"
description = f"AI-assessed using {MODEL_NAME} on {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}"
cur.execute(
    "INSERT INTO assessment_versions (version_label, description, is_current) VALUES (%s, %s, TRUE) RETURNING id",
    (version_label, description)
)
version_id = cur.fetchone()[0]
print(f"Created version: {version_label} (id={version_id})")

# Insert control rows
for r in final_rows:
    cur.execute("""
        INSERT INTO assessment_controls (
            version_id, control_id, control_title, group_id, group_title,
            statement, guidance, risk_statement, compliance_status,
            databricks_capability, evidence_url,
            evidence_url_aws, evidence_url_azure, evidence_url_gcp,
            cloud_note_aws, cloud_note_azure, cloud_note_gcp, notes,
            profile_low_risk_level_0, profile_low_risk_level_1, profile_low_risk_level_2,
            profile_medium_risk_level_0, profile_medium_risk_level_1, profile_medium_risk_level_2
        ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    """, (
        version_id, r["control_id"], r["control_title"], r["group_id"], r["group_title"],
        r["statement"], r["guidance"], r["risk_statement"], r["compliance_status"],
        r["databricks_capability"], r["evidence_url"],
        r["evidence_url_aws"], r["evidence_url_azure"], r["evidence_url_gcp"],
        r["cloud_note_aws"], r["cloud_note_azure"], r["cloud_note_gcp"], r["notes"],
        r["profile_low_risk_level_0"], r["profile_low_risk_level_1"], r["profile_low_risk_level_2"],
        r["profile_medium_risk_level_0"], r["profile_medium_risk_level_1"], r["profile_medium_risk_level_2"],
    ))

conn.commit()
print(f"Wrote {len(final_rows)} controls to Lakebase version {version_label}")

# Verify
cur.execute("SELECT COUNT(*) FROM assessment_controls WHERE version_id = %s", (version_id,))
count = cur.fetchone()[0]
print(f"Verified: {count} rows in database")

cur.close()
conn.close()

# COMMAND ----------

# MAGIC %md
# MAGIC ## 7. Summary
# MAGIC
# MAGIC The agent has:
# MAGIC 1. Parsed the IM8 OSCAL catalog (137 controls)
# MAGIC 2. Fetched latest Databricks security documentation
# MAGIC 3. Used Foundation Model API to assess each control
# MAGIC 4. Written results to Lakebase with version tracking
# MAGIC
# MAGIC The new assessment version is now available in the IM8 Compliance App.
