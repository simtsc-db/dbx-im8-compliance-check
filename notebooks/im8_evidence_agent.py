# Databricks notebook source
# MAGIC %md
# MAGIC # IM8 Evidence Agent — Databricks Compliance Assessment
# MAGIC
# MAGIC Reads IM8 requirements from `im8_requirements` in Lakebase and uses the
# MAGIC **Foundation Model API** to find factual Databricks compliance evidence from
# MAGIC public documentation and the [Databricks Trust Center](https://www.databricks.com/trust).
# MAGIC
# MAGIC For each cloud (AWS, Azure, GCP) the agent produces:
# MAGIC - **compliance_status**: Compliant / Partially Compliant / Shared Responsibility / Customer Responsibility / Not Applicable / Insufficient Information
# MAGIC - **databricks_capability**: what Databricks does to meet the requirement
# MAGIC - **evidence_urls**: JSON array of public documentation links
# MAGIC - **cloud_notes**: cloud-specific notes
# MAGIC - **assessed_at**: timestamp of assessment
# MAGIC
# MAGIC The agent does **not** guess. If it cannot find evidence, it says "Insufficient Information".

# COMMAND ----------

# MAGIC %pip install "psycopg[binary]>=3.2" "databricks-sdk[openai]>=0.74.0"
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

import json
import time
from datetime import datetime, timezone

import psycopg
from databricks.sdk import WorkspaceClient

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

INSTANCE_NAME = "im8-assess-db"
DB_NAME = "im8app"
MODEL_ENDPOINT = "databricks-claude-sonnet-4"  # Foundation Model API endpoint
BATCH_SIZE = 5  # controls per LLM call to reduce round-trips
ASSESSED_BY = "im8-evidence-agent-v1"

# ---------------------------------------------------------------------------
# 1. Connect to Lakebase
# ---------------------------------------------------------------------------

w = WorkspaceClient()

instance = w.database.get_database_instance(INSTANCE_NAME)
host = instance.read_write_dns
user = w.config.client_id or w.current_user.me().user_name
cred = w.database.generate_database_credential(instance_names=[INSTANCE_NAME])

conn = psycopg.connect(
    host=host, port=5432, dbname=DB_NAME, user=user,
    password=cred.token, sslmode="require", autocommit=False,
)
print(f"Connected to Lakebase ({host})")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. Read requirements from latest catalog version

# COMMAND ----------

with conn.cursor() as cur:
    cur.execute(
        "SELECT catalog_version FROM im8_requirements "
        "GROUP BY catalog_version ORDER BY catalog_version DESC LIMIT 1"
    )
    row = cur.fetchone()
    if not row:
        raise RuntimeError("No requirements found in im8_requirements. Run the parser first.")
    catalog_version = row[0]

print(f"Processing catalog version: {catalog_version}")

with conn.cursor() as cur:
    cur.execute(
        "SELECT id, title, statement, recommendations, risk_rationale, \"references\", "
        "group_id, group_title, ssp_profile_level "
        "FROM im8_requirements WHERE catalog_version = %s ORDER BY id",
        (catalog_version,),
    )
    requirements = cur.fetchall()
    columns = [desc[0] for desc in cur.description]

reqs = [dict(zip(columns, r)) for r in requirements]
print(f"Loaded {len(reqs)} requirements")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. Foundation Model API client

# COMMAND ----------

# Use Databricks SDK to get an OpenAI-compatible client for serving endpoints.
# See: https://docs.databricks.com/aws/en/generative-ai/agent-framework/query-agent
client = w.serving_endpoints.get_open_ai_client()

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. Databricks security reference knowledge
# MAGIC
# MAGIC Curated reference of authoritative Databricks documentation organized by security topic.
# MAGIC The agent uses this to ground its responses in factual, verifiable sources.

# COMMAND ----------

DATABRICKS_SECURITY_REFERENCE = """
## Authoritative Databricks Security Documentation Sources

### General Security & Trust
- Trust Center: https://www.databricks.com/trust
- Security Guide (AWS): https://docs.databricks.com/en/security/index.html
- Security Guide (Azure): https://learn.microsoft.com/en-us/azure/databricks/security/
- Security Guide (GCP): https://docs.gcp.databricks.com/en/security/index.html
- Compliance & Certifications: https://www.databricks.com/trust/compliance
- SOC 2 Type II, ISO 27001, ISO 27017, ISO 27018, CSA STAR, HIPAA, FedRAMP, PCI DSS

### Authentication & Access Control
- Unity Catalog: https://docs.databricks.com/en/data-governance/unity-catalog/index.html
- SSO/SAML: https://docs.databricks.com/en/security/auth-authz/index.html
- OAuth/Token Auth: https://docs.databricks.com/en/dev-tools/auth/oauth-m2m.html
- IP Access Lists: https://docs.databricks.com/en/security/network/ip-access-list.html
- SCIM Provisioning: https://docs.databricks.com/en/admin/users-groups/scim/index.html
- MFA (via IdP): Databricks delegates MFA to the configured identity provider (Okta, Azure AD, etc.)
- Service Principals: https://docs.databricks.com/en/admin/users-groups/service-principals.html
- Attribute-Based Access Control: https://docs.databricks.com/en/data-governance/unity-catalog/abac.html
- Row/Column Security: https://docs.databricks.com/en/data-governance/unity-catalog/row-filters.html

### Network Security
- Private Link (AWS): https://docs.databricks.com/en/security/network/classic/privatelink.html
- Private Link (Azure): https://learn.microsoft.com/en-us/azure/databricks/security/network/classic/private-link-standard
- Private Link (GCP): https://docs.gcp.databricks.com/en/security/network/classic/private-service-connect.html
- VPC/VNet Peering: https://docs.databricks.com/en/security/network/classic/customer-managed-vpc.html
- Network Security Perimeter: https://docs.databricks.com/en/security/network/index.html
- Serverless Network: https://docs.databricks.com/en/security/network/serverless-network-security.html

### Encryption & Key Management
- Encryption at Rest: https://docs.databricks.com/en/security/keys/index.html
- Customer-Managed Keys (AWS): https://docs.databricks.com/en/security/keys/customer-managed-keys.html
- Customer-Managed Keys (Azure): https://learn.microsoft.com/en-us/azure/databricks/security/keys/customer-managed-keys
- Customer-Managed Keys (GCP): https://docs.gcp.databricks.com/en/security/keys/customer-managed-keys-gcp.html
- Encryption in Transit: TLS 1.2+ enforced on all connections
- Double Encryption (Azure): https://learn.microsoft.com/en-us/azure/databricks/security/keys/customer-managed-key-managed-services-azure

### Data Protection & Governance
- Unity Catalog Data Governance: https://docs.databricks.com/en/data-governance/index.html
- Data Lineage: https://docs.databricks.com/en/data-governance/unity-catalog/data-lineage.html
- Data Classification: https://docs.databricks.com/en/data-governance/unity-catalog/tags.html
- Audit Logging: https://docs.databricks.com/en/admin/account-settings/audit-logs.html
- Delta Sharing: https://docs.databricks.com/en/delta-sharing/index.html
- Data Loss Prevention: Data access controlled via Unity Catalog permissions

### Logging & Monitoring
- Audit Logs: https://docs.databricks.com/en/admin/account-settings/audit-logs.html
- System Tables: https://docs.databricks.com/en/admin/system-tables/index.html
- Diagnostic Logs (Azure): https://learn.microsoft.com/en-us/azure/databricks/admin/account-settings/azure-diagnostic-logs

### Secure Development
- Repos / Git Integration: https://docs.databricks.com/en/repos/index.html
- Secrets Management: https://docs.databricks.com/en/security/secrets/index.html
- Secret Scopes: https://docs.databricks.com/en/security/secrets/secret-scopes.html
- Environment Variables: https://docs.databricks.com/en/compute/configure.html

### Infrastructure & Compute
- Cluster Policies: https://docs.databricks.com/en/admin/clusters/policy-definition.html
- Serverless Compute: https://docs.databricks.com/en/compute/serverless.html
- Photon: https://docs.databricks.com/en/compute/photon.html
- Compliance Security Profile: https://docs.databricks.com/en/security/privacy/security-profile.html

### Container Security
- Custom Containers: https://docs.databricks.com/en/compute/custom-images.html
- Container Services: https://docs.databricks.com/en/compute/container-services.html

### Backup & Recovery
- Delta Time Travel: https://docs.databricks.com/en/delta/history.html
- Table Restore: https://docs.databricks.com/en/delta/restore.html
- Disaster Recovery: https://docs.databricks.com/en/admin/disaster-recovery.html

### Third Party & Supply Chain
- Marketplace: https://docs.databricks.com/en/marketplace/index.html
- Partner Connect: https://docs.databricks.com/en/partners/index.html

### Cryptography
- TLS 1.2+: Enforced on all API and data connections
- FIPS 140-2: Available in certain deployment configurations
"""

# COMMAND ----------

# MAGIC %md
# MAGIC ## 5. Assess requirements in batches

# COMMAND ----------

SYSTEM_PROMPT = """You are a Databricks compliance assessment agent. Your task is to evaluate whether the Databricks platform meets specific security requirements from Singapore's IM8 Reform framework.

RULES:
1. ONLY cite information from official Databricks documentation, the Databricks Trust Center, or well-known cloud provider documentation.
2. If you cannot find clear evidence, set status to "Insufficient Information" — do NOT guess.
3. For each requirement, assess for ALL THREE clouds: AWS, Azure, GCP.
4. Use ONLY these compliance statuses:
   - "Compliant" — Databricks fully meets this via platform capabilities
   - "Partially Compliant" — Databricks partially meets this; some aspects require configuration
   - "Shared Responsibility" — Databricks provides the capability but the customer must enable/configure it
   - "Customer Responsibility" — This is entirely the customer's responsibility (e.g., application-level logic)
   - "Not Applicable" — This requirement does not apply to a data platform
   - "Insufficient Information" — Cannot determine from available documentation

KNOWN DATABRICKS SECURITY REFERENCE:
{reference}

OUTPUT FORMAT: Return a JSON array where each element has:
{{
  "requirement_id": "<control-id>",
  "compliance_status": "<one of the six statuses>",
  "databricks_capability": "<what Databricks provides to address this requirement>",
  "clouds": {{
    "aws": {{
      "evidence_urls": ["<url1>", ...],
      "notes": "<AWS-specific notes>"
    }},
    "azure": {{
      "evidence_urls": ["<url1>", ...],
      "notes": "<Azure-specific notes>"
    }},
    "gcp": {{
      "evidence_urls": ["<url1>", ...],
      "notes": "<GCP-specific notes>"
    }}
  }}
}}

Return ONLY valid JSON. No markdown fences, no commentary outside the JSON array.
"""

def assess_batch(batch: list[dict]) -> list[dict]:
    """Send a batch of requirements to the LLM and parse structured response."""
    req_texts = []
    for r in batch:
        req_texts.append(
            f"ID: {r['id']}\n"
            f"Title: {r['title']}\n"
            f"Group: {r['group_id']} ({r['group_title']})\n"
            f"Statement: {r['statement']}\n"
            f"Recommendations: {r['recommendations']}\n"
            f"Risk: {r['risk_rationale']}"
        )

    user_msg = "Assess the following IM8 requirements:\n\n" + "\n\n---\n\n".join(req_texts)

    response = client.chat.completions.create(
        model=MODEL_ENDPOINT,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT.format(reference=DATABRICKS_SECURITY_REFERENCE)},
            {"role": "user", "content": user_msg},
        ],
        max_tokens=16000,
        temperature=0,
    )

    raw = response.choices[0].message.content.strip()
    # Strip markdown fences if present
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[1]
        if raw.endswith("```"):
            raw = raw.rsplit("```", 1)[0]

    try:
        results = json.loads(raw)
        if isinstance(results, dict):
            results = [results]
        return results
    except json.JSONDecodeError as e:
        print(f"  WARNING: Failed to parse LLM response: {e}")
        print(f"  Raw (first 500 chars): {raw[:500]}")
        # Return empty results for this batch — mark as insufficient
        return [
            {
                "requirement_id": r["id"],
                "compliance_status": "Insufficient Information",
                "databricks_capability": "Assessment failed — LLM response could not be parsed.",
                "clouds": {
                    "aws": {"evidence_urls": [], "notes": ""},
                    "azure": {"evidence_urls": [], "notes": ""},
                    "gcp": {"evidence_urls": [], "notes": ""},
                },
            }
            for r in batch
        ]


# Process in batches
all_results = []
for i in range(0, len(reqs), BATCH_SIZE):
    batch = reqs[i : i + BATCH_SIZE]
    batch_ids = [r["id"] for r in batch]
    print(f"Assessing batch {i // BATCH_SIZE + 1}: {batch_ids}")
    results = assess_batch(batch)
    all_results.extend(results)
    # Respect rate limits
    if i + BATCH_SIZE < len(reqs):
        time.sleep(1)

print(f"\nAssessed {len(all_results)} requirements total")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 6. Create evidence table and upsert

# COMMAND ----------

# Regenerate credential in case the previous one expired during assessment
cred = w.database.generate_database_credential(instance_names=[INSTANCE_NAME])
conn.close()
conn = psycopg.connect(
    host=host, port=5432, dbname=DB_NAME, user=user,
    password=cred.token, sslmode="require", autocommit=False,
)

CREATE_EVIDENCE_SQL = """
CREATE TABLE IF NOT EXISTS im8_evidence (
    requirement_id      TEXT NOT NULL,
    cloud               TEXT NOT NULL,
    catalog_version     TEXT NOT NULL,
    compliance_status   TEXT,
    databricks_capability TEXT DEFAULT '',
    evidence_urls       TEXT DEFAULT '[]',
    cloud_notes         TEXT DEFAULT '',
    assessed_by         TEXT,
    assessed_at         TIMESTAMPTZ,
    PRIMARY KEY (requirement_id, cloud, catalog_version)
);
"""

with conn.cursor() as cur:
    cur.execute(CREATE_EVIDENCE_SQL)
conn.commit()
print("Table im8_evidence ready")

# COMMAND ----------

UPSERT_EVIDENCE_SQL = """
INSERT INTO im8_evidence (
    requirement_id, cloud, catalog_version,
    compliance_status, databricks_capability, evidence_urls, cloud_notes,
    assessed_by, assessed_at
)
VALUES (
    %(requirement_id)s, %(cloud)s, %(catalog_version)s,
    %(compliance_status)s, %(databricks_capability)s, %(evidence_urls)s, %(cloud_notes)s,
    %(assessed_by)s, %(assessed_at)s
)
ON CONFLICT (requirement_id, cloud, catalog_version) DO UPDATE SET
    compliance_status = EXCLUDED.compliance_status,
    databricks_capability = EXCLUDED.databricks_capability,
    evidence_urls = EXCLUDED.evidence_urls,
    cloud_notes = EXCLUDED.cloud_notes,
    assessed_by = EXCLUDED.assessed_by,
    assessed_at = EXCLUDED.assessed_at
"""

assessed_at = datetime.now(timezone.utc)
upserted = 0

with conn.cursor() as cur:
    for result in all_results:
        req_id = result.get("requirement_id", "")
        status = result.get("compliance_status", "Insufficient Information")
        capability = result.get("databricks_capability", "")
        clouds = result.get("clouds", {})

        for cloud_key in ["aws", "azure", "gcp"]:
            cloud_data = clouds.get(cloud_key, {})
            evidence_urls = json.dumps(cloud_data.get("evidence_urls", []))
            notes = cloud_data.get("notes", "")

            cur.execute(UPSERT_EVIDENCE_SQL, {
                "requirement_id": req_id,
                "cloud": cloud_key,
                "catalog_version": catalog_version,
                "compliance_status": status,
                "databricks_capability": capability,
                "evidence_urls": evidence_urls,
                "cloud_notes": notes,
                "assessed_by": ASSESSED_BY,
                "assessed_at": assessed_at,
            })
            upserted += cur.rowcount

conn.commit()
print(f"Upserted {upserted} evidence rows ({len(all_results)} requirements × 3 clouds)")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 7. Verification

# COMMAND ----------

with conn.cursor() as cur:
    cur.execute(
        "SELECT compliance_status, COUNT(*) FROM im8_evidence "
        "WHERE catalog_version = %s GROUP BY compliance_status ORDER BY COUNT(*) DESC",
        (catalog_version,),
    )
    print(f"Evidence summary for {catalog_version}:")
    for row in cur.fetchall():
        print(f"  {row[0]}: {row[1]} entries")

    cur.execute(
        "SELECT cloud, COUNT(*) FROM im8_evidence "
        "WHERE catalog_version = %s GROUP BY cloud ORDER BY cloud",
        (catalog_version,),
    )
    print("\nBy cloud:")
    for row in cur.fetchall():
        print(f"  {row[0]}: {row[1]} entries")

conn.close()
print("\nEvidence agent complete. Connection closed.")
