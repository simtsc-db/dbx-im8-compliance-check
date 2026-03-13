# Databricks notebook source
# MAGIC %md
# MAGIC # IM8 Reform Compliance Assessment – Databricks Platform
# MAGIC
# MAGIC This notebook assesses Databricks platform compliance against Singapore's **IM8 Reform** security controls
# MAGIC (Instruction Manual 8, codified in OSCAL format by GovTech Singapore).
# MAGIC
# MAGIC **Source**: [GovTechSG/tech-standards](https://github.com/GovTechSG/tech-standards)
# MAGIC
# MAGIC ## Outputs
# MAGIC - Delta table with full compliance assessment
# MAGIC - CSV export
# MAGIC - OSCAL Assessment Results JSON export
# MAGIC - Summary statistics

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. Setup & Clone OSCAL Repository

# COMMAND ----------

# MAGIC %pip install pandas
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

import json
import os
import subprocess
import uuid
from datetime import datetime, timezone

import pandas as pd

# Clone the tech-standards repo
REPO_DIR = "/tmp/tech-standards"
if not os.path.exists(REPO_DIR):
    subprocess.run(["git", "clone", "https://github.com/GovTechSG/tech-standards.git", REPO_DIR], check=True)
else:
    subprocess.run(["git", "-C", REPO_DIR, "pull"], check=True)

CATALOG_PATH = os.path.join(REPO_DIR, "catalogs", "im8-reform.json")
PROFILES_DIR = os.path.join(REPO_DIR, "profiles")

print(f"Catalog: {CATALOG_PATH}")
print(f"Profiles: {os.listdir(PROFILES_DIR)}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. Parse OSCAL Catalog

# COMMAND ----------

def load_json(path):
    with open(path, "r") as f:
        return json.load(f)

def parse_catalog(catalog_path):
    data = load_json(catalog_path)
    catalog = data.get("catalog", data)
    controls = []
    for group in catalog.get("groups", []):
        group_id = group["id"]
        group_title = group["title"]
        group_overview = ""
        for part in group.get("parts", []):
            if part.get("name") == "overview":
                group_overview = part.get("prose", "")
        for ctrl in group.get("controls", []):
            statement = ""
            guidance = ""
            for part in ctrl.get("parts", []):
                if part.get("name") == "statement":
                    statement = part.get("prose", "")
                elif part.get("name") == "guidance":
                    guidance = part.get("prose", "")
            risk_statement = ""
            for prop in ctrl.get("props", []):
                if prop.get("name") == "risk-statement":
                    risk_statement = prop.get("value", "")
            references = [link.get("text", "") for link in ctrl.get("links", [])]
            controls.append({
                "control_id": ctrl["id"],
                "control_title": ctrl["title"],
                "group_id": group_id,
                "group_title": group_title,
                "group_overview": group_overview,
                "statement": statement,
                "guidance": guidance,
                "risk_statement": risk_statement,
                "references": json.dumps(references),
            })
    return controls

controls = parse_catalog(CATALOG_PATH)
print(f"Parsed {len(controls)} controls from IM8 Reform catalog")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. Parse Profiles (Risk Levels)

# COMMAND ----------

def parse_profile(profile_path):
    data = load_json(profile_path)
    profile = data.get("profile", data)
    meta = profile.get("metadata", {})
    label = ""
    for prop in meta.get("props", []):
        if prop["name"] == "label":
            label = prop["value"]
    control_ids = set()
    imports_profiles = []
    for imp in profile.get("imports", []):
        href = imp.get("href", "")
        if "include-all" in imp:
            imports_profiles.append(href)
        for ic in imp.get("include-controls", []):
            for cid in ic.get("with-ids", []):
                control_ids.add(cid)
    return {"label": label, "control_ids": control_ids, "imports_profiles": imports_profiles}

def resolve_profiles(profiles_dir):
    profile_files = [
        "low-risk-level-0.json", "low-risk-level-1.json", "low-risk-level-2.json",
        "medium-risk-level-0.json", "medium-risk-level-1.json", "medium-risk-level-2.json",
    ]
    raw = {}
    for pf in profile_files:
        path = os.path.join(profiles_dir, pf)
        if os.path.exists(path):
            raw[pf] = parse_profile(path)
    resolved = {}
    def _resolve(filename):
        if filename in resolved:
            return resolved[filename]
        p = raw.get(filename, {})
        ids = set(p.get("control_ids", set()))
        for imp_href in p.get("imports_profiles", []):
            parent_file = imp_href.split("/")[-1]
            ids |= _resolve(parent_file)
        resolved[filename] = ids
        return ids
    result = {}
    for pf in profile_files:
        _resolve(pf)
        label = raw[pf]["label"]
        result[label] = resolved[pf]
    return result

profiles = resolve_profiles(PROFILES_DIR)
for label, ids in profiles.items():
    print(f"  {label}: {len(ids)} controls")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. Compliance Mapping
# MAGIC
# MAGIC Each IM8 control is mapped to Databricks capabilities with one of these statuses:
# MAGIC - **Compliant** – Databricks directly meets the requirement
# MAGIC - **Partially Compliant** – Databricks addresses some aspects
# MAGIC - **Shared Responsibility** – Both Databricks and customer share obligations
# MAGIC - **Customer Responsibility** – Customer must implement; Databricks may provide tools
# MAGIC - **Not Applicable** – Control does not apply to Databricks as a platform
# MAGIC - **Insufficient Information** – Unable to determine from publicly available info

# COMMAND ----------

COMPLIANCE_MAP = {
    # AS – Application Security
    "as-1": {"status": "Customer Responsibility", "databricks_capability": "Databricks uses parameterized SQL and input validation internally. Customers must validate inputs in their own applications/notebooks.", "evidence_url": "https://docs.databricks.com/aws/en/security/"},
    "as-2": {"status": "Customer Responsibility", "databricks_capability": "Databricks SQL uses parameterized queries internally. Customers should use parameterized queries in their notebooks/jobs.", "evidence_url": "https://docs.databricks.com/aws/en/sql/language-manual/sql-ref-syntax-qry-select.html"},
    "as-3": {"status": "Customer Responsibility", "databricks_capability": "Databricks escapes output in its UI. Customers must sanitize outputs in their own Databricks Apps.", "evidence_url": ""},
    "as-4": {"status": "Compliant", "databricks_capability": "Databricks enforces rate limiting on authentication endpoints and API calls.", "evidence_url": "https://docs.databricks.com/aws/en/resources/limits.html"},
    "as-5": {"status": "Compliant", "databricks_capability": "SSO via IdP enforces password policies at the IdP level. Databricks-managed passwords (now deprecated) enforced complexity.", "evidence_url": "https://docs.databricks.com/aws/en/security/auth/single-sign-on/"},
    "as-6": {"status": "Compliant", "databricks_capability": "Password hashing and salting handled internally. With SSO, password management delegated to IdP.", "evidence_url": "https://docs.databricks.com/aws/en/security/auth/single-sign-on/"},
    "as-7": {"status": "Compliant", "databricks_capability": "Unity Catalog enforces access control checks on every data access. All permissions evaluated server-side.", "evidence_url": "https://docs.databricks.com/aws/en/data-governance/unity-catalog/access-control"},
    "as-8": {"status": "Compliant", "databricks_capability": "Databricks Secret Scopes (Databricks-backed or Azure Key Vault / AWS Secrets Manager / HashiCorp Vault).", "evidence_url": "https://docs.databricks.com/aws/en/security/secrets/"},
    "as-9": {"status": "Customer Responsibility", "databricks_capability": "CSP headers relevant for customer-built Databricks Apps. Platform UI sets appropriate security headers.", "evidence_url": ""},
    "as-10": {"status": "Compliant", "databricks_capability": "Databricks platform enforces HSTS on all web endpoints.", "evidence_url": "https://www.databricks.com/trust/security-features"},
    "as-11": {"status": "Compliant", "databricks_capability": "Configurable session timeouts. Session tokens securely generated and invalidated on logout.", "evidence_url": "https://docs.databricks.com/aws/en/security/auth/"},
    "as-12": {"status": "Not Applicable", "databricks_capability": "Databricks is a data analytics platform, not a file-upload web application.", "evidence_url": ""},
    "as-13": {"status": "Compliant", "databricks_capability": "Databricks does not expose internal system details to end users. Error messages are sanitized.", "evidence_url": "https://www.databricks.com/trust/security-features"},
    "as-14": {"status": "Compliant", "databricks_capability": "Industry-standard cryptographic libraries (TLS 1.2+, AES-256).", "evidence_url": "https://docs.databricks.com/aws/en/security/keys/"},
    # SC – Software Supply Chain
    "sc-1": {"status": "Customer Responsibility", "databricks_capability": "Databricks Repos provides Git integration. Customers manage their own code repositories.", "evidence_url": "https://docs.databricks.com/aws/en/repos/"},
    "sc-2": {"status": "Customer Responsibility", "databricks_capability": "Commit signing is a Git-provider feature. Databricks Repos integrates with Git providers supporting signed commits.", "evidence_url": "https://docs.databricks.com/aws/en/repos/"},
    "sc-3": {"status": "Customer Responsibility", "databricks_capability": "Peer review via Git workflow. Databricks Repos supports pull request workflows.", "evidence_url": "https://docs.databricks.com/aws/en/repos/"},
    "sc-4": {"status": "Customer Responsibility", "databricks_capability": "Customers manage dependency versions in requirements.txt, conda environments, or cluster libraries.", "evidence_url": "https://docs.databricks.com/aws/en/libraries/"},
    "sc-5": {"status": "Customer Responsibility", "databricks_capability": "Databricks Workflows/Jobs and Asset Bundles provide CI/CD capabilities.", "evidence_url": "https://docs.databricks.com/aws/en/dev-tools/bundles/"},
    "sc-6": {"status": "Customer Responsibility", "databricks_capability": "Databricks supports cluster-scoped and job-scoped library installation.", "evidence_url": "https://docs.databricks.com/aws/en/libraries/"},
    "sc-7": {"status": "Customer Responsibility", "databricks_capability": "Software artefact signing is outside Databricks scope.", "evidence_url": ""},
    "sc-8": {"status": "Customer Responsibility", "databricks_capability": "Signature verification managed by customer's deployment pipeline.", "evidence_url": ""},
    "sc-9": {"status": "Partially Compliant", "databricks_capability": "Databricks Repos enables code collaboration via Git. Unity Catalog governs shared assets.", "evidence_url": "https://docs.databricks.com/aws/en/repos/"},
    # ST – Security Testing
    "st-1": {"status": "Shared Responsibility", "databricks_capability": "Databricks performs vulnerability assessments on its platform. Security Analysis Tool (SAT) helps assess workspace posture.", "evidence_url": "https://www.databricks.com/trust/security-features/best-practices"},
    "st-2": {"status": "Shared Responsibility", "databricks_capability": "SAT provides CSPM for Databricks workspaces. Customers should integrate with cloud-native CSPM tools.", "evidence_url": "https://www.databricks.com/trust/security-features/best-practices"},
    "st-3": {"status": "Compliant", "databricks_capability": "Databricks operates a responsible vulnerability disclosure programme via HackerOne.", "evidence_url": "https://www.databricks.com/trust/security-features"},
    "st-4": {"status": "Shared Responsibility", "databricks_capability": "Databricks conducts regular penetration testing. Customers test their applications.", "evidence_url": "https://www.databricks.com/trust/security-features"},
    "st-5": {"status": "Shared Responsibility", "databricks_capability": "Databricks manages platform vulnerabilities (DBR patching). Customers manage their code/libraries.", "evidence_url": "https://docs.databricks.com/aws/en/release-notes/runtime/"},
    # NS – Network Security
    "ns-1": {"status": "Compliant", "databricks_capability": "Customer-managed VPC/VNet with dedicated subnets. Serverless uses isolated network infrastructure.", "evidence_url": "https://docs.databricks.com/aws/en/security/network/classic/customer-managed-vpc"},
    "ns-2": {"status": "Compliant", "databricks_capability": "VPC endpoints, Private Link, serverless egress control restrict access to CSP resources.", "evidence_url": "https://docs.databricks.com/aws/en/security/network/serverless-network-security/"},
    "ns-3": {"status": "Compliant", "databricks_capability": "IP access lists, serverless egress deny-by-default, NSGs/Security Groups.", "evidence_url": "https://docs.databricks.com/aws/en/security/network/front-end/ip-access-list"},
    "ns-4": {"status": "Compliant", "databricks_capability": "VPC/VNet peering, Transit Gateway, Private Link for inter-private network connectivity.", "evidence_url": "https://docs.databricks.com/aws/en/security/network/classic/customer-managed-vpc"},
    "ns-5": {"status": "Compliant", "databricks_capability": "NSGs, Security Groups, IP access lists, context-based ingress controls.", "evidence_url": "https://docs.databricks.com/aws/en/security/network/front-end/ip-access-list"},
    "ns-6": {"status": "Compliant", "databricks_capability": "Valid, trusted SSL/TLS certificates. TLS 1.2+ enforced.", "evidence_url": "https://docs.databricks.com/aws/en/security/keys/"},
    "ns-7": {"status": "Partially Compliant", "databricks_capability": "TLS 1.2+ for API calls. Inter-node encryption requires config on AWS/Azure; default on GCP.", "evidence_url": "https://docs.databricks.com/aws/en/security/keys/"},
    "ns-8": {"status": "Customer Responsibility", "databricks_capability": "GEN connectivity is customer/agency responsibility. Databricks supports Private Link/VPN.", "evidence_url": ""},
    "ns-9": {"status": "Partially Compliant", "databricks_capability": "Enhanced Security Monitoring (Azure). Customers can deploy IPS/IDS via network appliances.", "evidence_url": "https://learn.microsoft.com/en-us/azure/databricks/security/monitor/enhanced-security-monitoring"},
    "ns-10": {"status": "Compliant", "databricks_capability": "AWS PrivateLink, Azure Private Link, GCP Private Service Connect. Can reject all public connections.", "evidence_url": "https://docs.databricks.com/aws/en/security/network/concepts/privatelink-concepts"},
    "ns-11": {"status": "Customer Responsibility", "databricks_capability": "Firewall change alerts via cloud provider tools (CloudTrail, Azure Monitor, etc.).", "evidence_url": ""},
    # BR – Backup and Recovery
    "br-1": {"status": "Partially Compliant", "databricks_capability": "Delta Lake time travel and CLONE for backups. Customer data backup is customer responsibility.", "evidence_url": "https://docs.databricks.com/aws/en/delta/history.html"},
    "br-2": {"status": "Customer Responsibility", "databricks_capability": "Databricks provides DR patterns. Customers must implement and test recovery.", "evidence_url": "https://docs.databricks.com/aws/en/admin/disaster-recovery"},
    "br-3": {"status": "Partially Compliant", "databricks_capability": "Delta retention configurable. Audit logs retained 1 year. Broader retention is customer-managed.", "evidence_url": "https://docs.databricks.com/aws/en/delta/history.html"},
    "br-4": {"status": "Customer Responsibility", "databricks_capability": "Databricks provides DR documentation with active-passive patterns.", "evidence_url": "https://docs.databricks.com/aws/en/admin/disaster-recovery"},
    # DP – Data Protection
    "dp-1": {"status": "Compliant", "databricks_capability": "Workspaces deployed in specific regions. Data stays in chosen region. Workspace bindings restrict cross-region access.", "evidence_url": "https://docs.databricks.com/aws/en/data-governance/unity-catalog/"},
    "dp-2": {"status": "Compliant", "databricks_capability": "AES-256 default encryption. CMK/BYOK via AWS KMS, Azure Key Vault, GCP KMS. Multi-Key Protection available.", "evidence_url": "https://docs.databricks.com/aws/en/security/keys/customer-managed-keys"},
    "dp-3": {"status": "Compliant", "databricks_capability": "TLS 1.2+ for all data in transit. Inter-node encryption configurable.", "evidence_url": "https://docs.databricks.com/aws/en/security/keys/"},
    "dp-4": {"status": "Partially Compliant", "databricks_capability": "Databricks runs on GCC-eligible clouds but explicit GCC certification needs GovTech validation.", "evidence_url": "https://www.databricks.com/trust/compliance"},
    "dp-5": {"status": "Customer Responsibility", "databricks_capability": "Data sanitisation is customer responsibility. Delta VACUUM removes old files.", "evidence_url": "https://docs.databricks.com/aws/en/delta/vacuum.html"},
    "dp-6": {"status": "Customer Responsibility", "databricks_capability": "Physical storage destruction managed by cloud provider (NIST 800-88).", "evidence_url": ""},
    "dp-7": {"status": "Partially Compliant", "databricks_capability": "Serverless egress control for network-level DLP. Unity Catalog access controls. No built-in content-level DLP scanning.", "evidence_url": "https://docs.databricks.com/aws/en/security/network/serverless-network-security/"},
    # LM – Logging and Monitoring
    "lm-1": {"status": "Compliant", "databricks_capability": "Audit logs in system tables (system.access.audit), separate from user data. Streamable to external storage.", "evidence_url": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs"},
    "lm-2": {"status": "Partially Compliant", "databricks_capability": "System tables are read-only. For full tamper resistance, stream to WORM storage.", "evidence_url": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs"},
    "lm-3": {"status": "Compliant", "databricks_capability": "VPC Flow Logs / NSG Flow Logs via cloud provider integration.", "evidence_url": "https://docs.databricks.com/aws/en/security/network/"},
    "lm-4": {"status": "Compliant", "databricks_capability": "Comprehensive audit logging via system.access.audit. Covers all workspace and account events.", "evidence_url": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs"},
    "lm-5": {"status": "Compliant", "databricks_capability": "SQL query history in system tables. All database operations captured in audit logs.", "evidence_url": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs"},
    "lm-6": {"status": "Compliant", "databricks_capability": "All access events captured with user identity, timestamp, and action details.", "evidence_url": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs"},
    "lm-7": {"status": "Partially Compliant", "databricks_capability": "Enhanced Security Monitoring (Azure) provides host-level logging. Cluster logs available.", "evidence_url": "https://learn.microsoft.com/en-us/azure/databricks/security/monitor/enhanced-security-monitoring"},
    "lm-8": {"status": "Compliant", "databricks_capability": "Up to 1 year retention in system tables. Configurable streaming to long-term storage.", "evidence_url": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs"},
    "lm-9": {"status": "Partially Compliant", "databricks_capability": "SAT + SIEM integration. SQL Alerts on system tables. No built-in security alerting dashboard.", "evidence_url": "https://www.databricks.com/trust/security-features/best-practices"},
    "lm-10": {"status": "Compliant", "databricks_capability": "System tables for billing/usage. Cluster metrics and SQL Alerts for threshold-based alerting.", "evidence_url": "https://docs.databricks.com/aws/en/admin/system-tables/"},
    "lm-11": {"status": "Customer Responsibility", "databricks_capability": "SLA monitoring is customer responsibility. Databricks provides SLA guarantees.", "evidence_url": ""},
    "lm-12": {"status": "Compliant", "databricks_capability": "Centralized audit logs in system tables across all workspaces sharing a metastore.", "evidence_url": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs"},
    "lm-13": {"status": "Partially Compliant", "databricks_capability": "Audit logs capture all DB activity. Customers can build anomaly detection. No built-in anomaly tool.", "evidence_url": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs"},
    "lm-14": {"status": "Not Applicable", "databricks_capability": "Databricks is not a website hosting platform.", "evidence_url": ""},
    "lm-15": {"status": "Compliant", "databricks_capability": "JSON-structured audit logs with consistent schema.", "evidence_url": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs"},
    "lm-16": {"status": "Customer Responsibility", "databricks_capability": "Customers define and monitor key signals using SQL Alerts or external tools.", "evidence_url": ""},
    "lm-17": {"status": "Customer Responsibility", "databricks_capability": "Software delivery monitoring via Workflows job run history and system tables.", "evidence_url": ""},
    "lm-18": {"status": "Not Applicable", "databricks_capability": "WOGAA is for SG government public-facing websites. Not applicable to Databricks.", "evidence_url": ""},
    "lm-19": {"status": "Customer Responsibility", "databricks_capability": "Customers must ensure their logs don't contain sensitive data.", "evidence_url": ""},
    "lm-20": {"status": "Partially Compliant", "databricks_capability": "Audit logs support UEBA analysis. No built-in UEBA tool.", "evidence_url": ""},
    # AC – Access Control
    "ac-1": {"status": "Compliant", "databricks_capability": "Unity Catalog fine-grained RBAC and ABAC. No default access to data.", "evidence_url": "https://docs.databricks.com/aws/en/data-governance/unity-catalog/access-control"},
    "ac-2": {"status": "Compliant", "databricks_capability": "MFA via IdP integration (SAML 2.0, OIDC).", "evidence_url": "https://docs.databricks.com/aws/en/security/auth/single-sign-on/"},
    "ac-3": {"status": "Partially Compliant", "databricks_capability": "SCIM deprovisioning. PATs auto-expire. No built-in inactive account detection.", "evidence_url": "https://docs.databricks.com/aws/en/admin/users-groups/scim/"},
    "ac-4": {"status": "Partially Compliant", "databricks_capability": "Audit logs for access reviews. No built-in access review workflow.", "evidence_url": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs"},
    "ac-5": {"status": "Customer Responsibility", "databricks_capability": "Endpoint device hardening is customer responsibility. Conditional access via IdP.", "evidence_url": ""},
    "ac-6": {"status": "Compliant", "databricks_capability": "No default credentials. All accounts require explicit creation. SSO recommended.", "evidence_url": "https://docs.databricks.com/aws/en/security/auth/"},
    "ac-7": {"status": "Not Applicable", "databricks_capability": "Singpass/Corppass is for SG government external-facing apps. Customer application responsibility.", "evidence_url": ""},
    "ac-8": {"status": "Compliant", "databricks_capability": "SCIM provisioning from IdP (Okta, Azure AD, OneLogin) automates account lifecycle.", "evidence_url": "https://docs.databricks.com/aws/en/admin/users-groups/scim/"},
    "ac-9": {"status": "Customer Responsibility", "databricks_capability": "Endpoint device management is customer responsibility. Access restricted via IdP conditional access.", "evidence_url": ""},
    "ac-10": {"status": "Partially Compliant", "databricks_capability": "Identity-based via SSO. Device-based requires IdP conditional access. IP-based via IP access lists.", "evidence_url": "https://docs.databricks.com/aws/en/security/network/front-end/ip-access-list"},
    "ac-11": {"status": "Not Applicable", "databricks_capability": "Databricks is a multi-tenant SaaS platform with individual authenticated sessions.", "evidence_url": ""},
    "ac-12": {"status": "Compliant", "databricks_capability": "SSO via SAML 2.0 and OIDC. Unified login by default.", "evidence_url": "https://docs.databricks.com/aws/en/security/auth/single-sign-on/"},
    "ac-13": {"status": "Compliant", "databricks_capability": "PAT expiry configurable (max 730 days). Auto-revoke after 90 days inactivity. OAuth tokens expire in 1 hour.", "evidence_url": "https://docs.databricks.com/aws/en/admin/access-control/tokens"},
    "ac-14": {"status": "Compliant", "databricks_capability": "Admin console, SCIM API, system tables provide full account inventory.", "evidence_url": "https://docs.databricks.com/aws/en/admin/users-groups/"},
    "ac-15": {"status": "Customer Responsibility", "databricks_capability": "Validation testing of SCIM provisioning is customer responsibility.", "evidence_url": ""},
    # CS – Container Security
    "cs-1": {"status": "Not Applicable", "databricks_capability": "Databricks manages container images internally.", "evidence_url": ""},
    "cs-2": {"status": "Not Applicable", "databricks_capability": "Databricks uses minimal, hardened container images internally.", "evidence_url": ""},
    "cs-3": {"status": "Compliant", "databricks_capability": "Databricks Secret Scopes for secure runtime secret injection.", "evidence_url": "https://docs.databricks.com/aws/en/security/secrets/"},
    "cs-4": {"status": "Not Applicable", "databricks_capability": "Container user privileges managed internally by Databricks.", "evidence_url": ""},
    "cs-5": {"status": "Not Applicable", "databricks_capability": "Dockerfile management internal to Databricks engineering.", "evidence_url": ""},
    "cs-6": {"status": "Not Applicable", "databricks_capability": "Container filesystem managed internally by Databricks.", "evidence_url": ""},
    "cs-7": {"status": "Not Applicable", "databricks_capability": "Databricks scans its own container images internally.", "evidence_url": ""},
    "cs-8": {"status": "Not Applicable", "databricks_capability": "Databricks uses private container registries internally.", "evidence_url": ""},
    "cs-9": {"status": "Not Applicable", "databricks_capability": "Container orchestrator access managed internally.", "evidence_url": ""},
    "cs-10": {"status": "Compliant", "databricks_capability": "Workload isolation between customers/clusters. Serverless provides strong multi-tenant isolation.", "evidence_url": "https://docs.databricks.com/aws/en/security/"},
    "cs-11": {"status": "Not Applicable", "databricks_capability": "Container runtime security managed internally by Databricks.", "evidence_url": ""},
    # PM – Security Programme Management
    "pm-1": {"status": "Shared Responsibility", "databricks_capability": "Databricks has SIRT and incident management plan. Customers need their own.", "evidence_url": "https://www.databricks.com/trust/security-features"},
    "pm-2": {"status": "Customer Responsibility", "databricks_capability": "Risk assessment is customer responsibility. Databricks provides security docs and SOC 2 reports.", "evidence_url": "https://www.databricks.com/trust/compliance"},
    "pm-3": {"status": "Customer Responsibility", "databricks_capability": "SSP development is customer responsibility. Databricks provides security documentation.", "evidence_url": "https://www.databricks.com/trust/security-features"},
    "pm-4": {"status": "Customer Responsibility", "databricks_capability": "Residual risk approval is organizational governance.", "evidence_url": ""},
    "pm-5": {"status": "Customer Responsibility", "databricks_capability": "Central SSP submission is customer/agency responsibility.", "evidence_url": ""},
    "pm-6": {"status": "Compliant", "databricks_capability": "Comprehensive system documentation: architecture, security, API, admin guides.", "evidence_url": "https://docs.databricks.com/"},
    "pm-7": {"status": "Partially Compliant", "databricks_capability": "SOC 2, ISO 27001, ISO 27701, HIPAA, FedRAMP, CSA STAR, HITRUST, PCI-DSS. No direct MTCS certification.", "evidence_url": "https://www.databricks.com/trust/compliance"},
    "pm-8": {"status": "Customer Responsibility", "databricks_capability": "SaaS whitelisting is a GovTech governance process.", "evidence_url": ""},
    # IS – Infrastructure Security
    "is-1": {"status": "Not Applicable", "databricks_capability": "Databricks is managed SaaS/PaaS. Infrastructure agents handled internally.", "evidence_url": ""},
    "is-2": {"status": "Partially Compliant", "databricks_capability": "Databricks patches its platform and DBR. Customers manage runtime versions and libraries.", "evidence_url": "https://docs.databricks.com/aws/en/release-notes/runtime/"},
    "is-3": {"status": "Compliant", "databricks_capability": "Workspace admin and account admin roles separate and restricted. Compute policies restrict operations.", "evidence_url": "https://docs.databricks.com/aws/en/admin/"},
    "is-4": {"status": "Partially Compliant", "databricks_capability": "Serverless provides minimal environments. Classic clusters allow init scripts/custom libraries.", "evidence_url": "https://docs.databricks.com/aws/en/security/"},
    "is-5": {"status": "Compliant", "databricks_capability": "Hardened compute images (CIS benchmarks). Enhanced Security Monitoring. Serverless uses Databricks-hardened images.", "evidence_url": "https://learn.microsoft.com/en-us/azure/databricks/security/monitor/enhanced-security-monitoring"},
    "is-6": {"status": "Compliant", "databricks_capability": "Remote admin via Web UI, REST API, CLI – all with SSO/MFA and TLS.", "evidence_url": "https://docs.databricks.com/aws/en/security/auth/"},
    "is-7": {"status": "Partially Compliant", "databricks_capability": "Enhanced Security Monitoring (Azure) for malware. AWS/GCP may need additional tooling.", "evidence_url": "https://learn.microsoft.com/en-us/azure/databricks/security/monitor/enhanced-security-monitoring"},
    "is-8": {"status": "Partially Compliant", "databricks_capability": "Enhanced Security Monitoring (Azure) for EDR-like capabilities. Additional tooling may be needed.", "evidence_url": "https://learn.microsoft.com/en-us/azure/databricks/security/monitor/enhanced-security-monitoring"},
    "is-9": {"status": "Compliant", "databricks_capability": "DBR versions have defined support lifecycle with LTS releases.", "evidence_url": "https://docs.databricks.com/aws/en/release-notes/runtime/"},
    "is-10": {"status": "Compliant", "databricks_capability": "Cloud provider NTP services. All logs include consistent timestamps.", "evidence_url": ""},
    "is-11": {"status": "Customer Responsibility", "databricks_capability": "Domain name registration is organizational IT governance.", "evidence_url": ""},
    "is-12": {"status": "Customer Responsibility", "databricks_capability": "DNSSEC managed by customer's DNS provider.", "evidence_url": ""},
    "is-13": {"status": "Customer Responsibility", "databricks_capability": "Defensive domain registration is customer responsibility.", "evidence_url": ""},
    "is-14": {"status": "Not Applicable", "databricks_capability": "Databricks does not send SMS.", "evidence_url": ""},
    # SD – Secure Development
    "sd-1": {"status": "Customer Responsibility", "databricks_capability": "Push protection is a Git provider feature. Databricks Repos integrates with Git providers.", "evidence_url": "https://docs.databricks.com/aws/en/repos/"},
    "sd-2": {"status": "Customer Responsibility", "databricks_capability": "Branch permissions configured in Git provider.", "evidence_url": "https://docs.databricks.com/aws/en/repos/"},
    "sd-3": {"status": "Customer Responsibility", "databricks_capability": "CI via Databricks Workflows/Jobs triggered by Git events.", "evidence_url": "https://docs.databricks.com/aws/en/dev-tools/bundles/"},
    "sd-4": {"status": "Customer Responsibility", "databricks_capability": "Static analysis is customer responsibility in their CI/CD pipeline.", "evidence_url": ""},
    "sd-5": {"status": "Customer Responsibility", "databricks_capability": "Dependency scanning via external tools (Snyk, Dependabot).", "evidence_url": ""},
    "sd-6": {"status": "Customer Responsibility", "databricks_capability": "Secret detection is a Git provider feature.", "evidence_url": ""},
    "sd-7": {"status": "Partially Compliant", "databricks_capability": "Databricks Secret Scopes for CI/CD secrets. Secrets redacted in logs.", "evidence_url": "https://docs.databricks.com/aws/en/security/secrets/"},
    "sd-8": {"status": "Compliant", "databricks_capability": "Separate workspaces for dev/staging/prod. Unity Catalog workspace bindings. Asset Bundles multi-target.", "evidence_url": "https://docs.databricks.com/aws/en/dev-tools/bundles/"},
    # DC – Datacentre
    "dc-1": {"status": "Compliant", "databricks_capability": "Hosted on major cloud providers with separate hosting in customer-selected regions.", "evidence_url": "https://www.databricks.com/trust/security-features"},
    "dc-2": {"status": "Compliant", "databricks_capability": "Physical access managed by cloud providers (SOC 2, ISO 27001 certified).", "evidence_url": "https://www.databricks.com/trust/compliance"},
    # TP – Third Party Management
    "tp-1": {"status": "Compliant", "databricks_capability": "Enterprise SLA with uptime guarantees, support response times, service credits.", "evidence_url": "https://www.databricks.com/legal/sla"},
    "tp-2": {"status": "Compliant", "databricks_capability": "Regular third-party audits: SOC 2 Type II, ISO 27001, HIPAA, FedRAMP, HITRUST.", "evidence_url": "https://www.databricks.com/trust/compliance"},
    "tp-3": {"status": "Customer Responsibility", "databricks_capability": "Offshoring restrictions are governance decisions. Data residency controls available.", "evidence_url": ""},
    "tp-4": {"status": "Compliant", "databricks_capability": "SOC 2 and ISO 27001 reports available under NDA. FedRAMP package for government.", "evidence_url": "https://www.databricks.com/trust/compliance"},
    "tp-5": {"status": "Not Applicable", "databricks_capability": "Databricks is a SaaS platform, not a development outsourcing service.", "evidence_url": ""},
    "tp-6": {"status": "Customer Responsibility", "databricks_capability": "Supplier assessment of Databricks is customer responsibility. Compliance docs available.", "evidence_url": "https://www.databricks.com/trust/compliance"},
    # CK – Cryptography
    "ck-1": {"status": "Compliant", "databricks_capability": "CMK via AWS KMS, Azure Key Vault, GCP Cloud KMS. Multi-Key Protection.", "evidence_url": "https://docs.databricks.com/aws/en/security/keys/customer-managed-keys"},
    "ck-2": {"status": "Compliant", "databricks_capability": "Key rotation via cloud provider KMS. Databricks-managed keys rotated by Databricks.", "evidence_url": "https://docs.databricks.com/aws/en/security/keys/customer-managed-keys"},
    "ck-3": {"status": "Compliant", "databricks_capability": "Full KMS integration. Key lifecycle management via cloud provider KMS.", "evidence_url": "https://docs.databricks.com/aws/en/security/keys/customer-managed-keys"},
}

# COMMAND ----------

# MAGIC %md
# MAGIC ## 5. Build Assessment

# COMMAND ----------

# Join controls with compliance mapping and profile membership
assessment_rows = []
for ctrl in controls:
    cid = ctrl["control_id"]
    mapping = COMPLIANCE_MAP.get(cid, {
        "status": "Insufficient Information",
        "databricks_capability": "No assessment available for this control.",
        "evidence_url": "",
    })
    profile_membership = {}
    for label, ids in profiles.items():
        profile_membership[f"profile_{label}"] = cid in ids
    assessment_rows.append({
        **ctrl,
        "compliance_status": mapping["status"],
        "databricks_capability": mapping["databricks_capability"],
        "evidence_url": mapping.get("evidence_url", ""),
        **profile_membership,
    })

df = pd.DataFrame(assessment_rows)
print(f"Assessment complete: {len(df)} controls assessed")
display(df[["control_id", "control_title", "group_id", "compliance_status", "databricks_capability"]].head(20))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 6. Summary Statistics

# COMMAND ----------

print("=" * 60)
print("IM8 COMPLIANCE ASSESSMENT SUMMARY")
print("=" * 60)

status_counts = df["compliance_status"].value_counts()
for status in ["Compliant", "Partially Compliant", "Shared Responsibility", "Customer Responsibility", "Not Applicable", "Insufficient Information"]:
    count = status_counts.get(status, 0)
    pct = count / len(df) * 100
    print(f"  {status:30s}: {count:3d} ({pct:5.1f}%)")
print(f"  {'TOTAL':30s}: {len(df):3d}")

print("\n--- By Control Group ---")
group_summary = df.groupby(["group_id", "group_title"])["compliance_status"].value_counts().unstack(fill_value=0)
display(group_summary)

# COMMAND ----------

# MAGIC %md
# MAGIC ## 7. Save to Delta Table

# COMMAND ----------

catalog = spark.conf.get("spark.databricks.unityCatalog.catalog.default", "main")
schema_name = "im8_compliance"

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {catalog}.{schema_name}")

sdf = spark.createDataFrame(df)
table_name = f"{catalog}.{schema_name}.assessment_results"
sdf.write.mode("overwrite").saveAsTable(table_name)
print(f"Saved {len(df)} rows to {table_name}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 8. Export CSV

# COMMAND ----------

import io
import csv

csv_buf = io.StringIO()
fieldnames = [
    "control_id", "control_title", "group_id", "group_title",
    "compliance_status", "statement", "guidance", "risk_statement",
    "databricks_capability", "evidence_url",
    "profile_low-risk-level-0", "profile_low-risk-level-1", "profile_low-risk-level-2",
    "profile_medium-risk-level-0", "profile_medium-risk-level-1", "profile_medium-risk-level-2",
]
writer = csv.DictWriter(csv_buf, fieldnames=fieldnames, extrasaction="ignore")
writer.writeheader()
for r in assessment_rows:
    writer.writerow(r)
csv_content = csv_buf.getvalue()

# Save to DBFS for download
dbutils.fs.put("/tmp/im8_compliance_assessment.csv", csv_content, overwrite=True)
print("CSV saved to /tmp/im8_compliance_assessment.csv")
print(f"Download: /dbfs/tmp/im8_compliance_assessment.csv")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 9. Export OSCAL Assessment Results

# COMMAND ----------

def to_oscal_assessment_results(rows):
    status_map = {
        "Compliant": "satisfied",
        "Partially Compliant": "other",
        "Shared Responsibility": "other",
        "Customer Responsibility": "not-satisfied",
        "Not Applicable": "other",
        "Insufficient Information": "other",
    }
    findings = []
    observations = []
    for r in rows:
        obs_uuid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"obs-{r['control_id']}"))
        finding_uuid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"finding-{r['control_id']}"))
        oscal_status = status_map.get(r["compliance_status"], "other")
        observation = {
            "uuid": obs_uuid,
            "title": f"Assessment of {r['control_id']}: {r['control_title']}",
            "description": r["databricks_capability"],
            "methods": ["EXAMINE", "INTERVIEW"],
            "collected": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00"),
        }
        if r.get("evidence_url"):
            observation["relevant-evidence"] = [{"href": r["evidence_url"], "description": "Databricks documentation reference"}]
        observations.append(observation)
        finding = {
            "uuid": finding_uuid,
            "title": f"{r['control_id']}: {r['control_title']}",
            "description": f"IM8 Control: {r['statement']}",
            "target": {
                "type": "objective-id",
                "target-id": r["control_id"],
                "title": r["control_title"],
                "status": {"state": oscal_status},
                "props": [
                    {"name": "compliance-status", "value": r["compliance_status"]},
                    {"name": "group-id", "value": r["group_id"]},
                ],
            },
            "related-observations": [{"observation-uuid": obs_uuid}],
        }
        if r["compliance_status"] in ("Partially Compliant", "Customer Responsibility", "Insufficient Information"):
            finding["target"]["remarks"] = r["databricks_capability"]
        findings.append(finding)
    return {
        "assessment-results": {
            "uuid": str(uuid.uuid4()),
            "metadata": {
                "title": "IM8 Reform Compliance Assessment - Databricks Platform",
                "last-modified": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00"),
                "version": "1.0.0",
                "oscal-version": "1.1.2",
            },
            "import-ap": {"href": "#", "remarks": "Assessment performed against IM8 Reform catalog without formal assessment plan."},
            "results": [{
                "uuid": str(uuid.uuid4()),
                "title": "IM8 Reform Compliance Assessment Results",
                "description": "Assessment of Databricks platform against Singapore IM8 Reform security controls.",
                "start": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00"),
                "reviewed-controls": {"control-selections": [{"include-all": {}, "remarks": f"All {len(rows)} controls assessed."}]},
                "findings": findings,
                "observations": observations,
            }],
        }
    }

oscal_ar = to_oscal_assessment_results(assessment_rows)
oscal_json = json.dumps(oscal_ar, indent=2)

dbutils.fs.put("/tmp/im8_assessment_results.json", oscal_json, overwrite=True)
print("OSCAL Assessment Results saved to /tmp/im8_assessment_results.json")
print(f"Download: /dbfs/tmp/im8_assessment_results.json")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 10. Key Findings
# MAGIC
# MAGIC ### Strengths
# MAGIC - **Access Control**: Strong RBAC/ABAC via Unity Catalog, SSO/MFA, SCIM provisioning
# MAGIC - **Data Protection**: AES-256 default encryption, CMK/BYOK, TLS 1.2+, data residency controls
# MAGIC - **Logging & Monitoring**: Comprehensive audit logging via system tables
# MAGIC - **Network Security**: Private Link, customer-managed VPC/VNet, IP access lists, egress controls
# MAGIC - **Cryptography**: Full KMS integration with key rotation support
# MAGIC
# MAGIC ### Gaps & Considerations
# MAGIC - **No direct MTCS certification**: Relies on underlying cloud provider (Azure holds MTCS Level 3)
# MAGIC - **GCC compatibility**: Needs explicit validation with GovTech
# MAGIC - **Inter-node encryption**: Not default on AWS/Azure (requires explicit configuration)
# MAGIC - **DR is customer-managed**: Databricks provides patterns but no turnkey solution
# MAGIC - **Many controls are Customer Responsibility**: Reflects the shared responsibility model of cloud SaaS
# MAGIC - **Enhanced Security Monitoring**: Some features (EDR, malware protection) only available on Azure
