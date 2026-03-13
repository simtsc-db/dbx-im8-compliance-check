"""
IM8 Compliance Engine — OSCAL parsing + Databricks compliance mapping.
"""

from __future__ import annotations

import json
import os
import subprocess
import uuid
from datetime import datetime, timezone


# ---------------------------------------------------------------------------
# OSCAL Parser
# ---------------------------------------------------------------------------

def _load_json(path: str) -> dict:
    with open(path) as f:
        return json.load(f)


import re


def _resolve_params(prose: str, params: dict[str, dict]) -> str:
    """Resolve OSCAL {{ insert: param, <id> }} references to human-readable text."""
    def _replacer(match: re.Match) -> str:
        param_id = match.group(1).strip()
        p = params.get(param_id, {})
        label = p.get("label", param_id)
        # If param has select choices, show them
        select = p.get("select", {})
        choices = select.get("choice", [])
        if choices:
            return f"[{' / '.join(choices)}]"
        return f"[{label}]"
    return re.sub(r"\{\{\s*insert:\s*param,\s*([^}]+)\s*\}\}", _replacer, prose)


def parse_catalog(catalog_path: str) -> list[dict]:
    data = _load_json(catalog_path)
    catalog = data.get("catalog", data)
    controls: list[dict] = []
    for group in catalog.get("groups", []):
        group_id = group["id"]
        group_title = group["title"]
        for ctrl in group.get("controls", []):
            # Build param lookup for this control
            params: dict[str, dict] = {}
            for p in ctrl.get("params", []):
                params[p["id"]] = p

            statement = guidance = risk_statement = ""
            for part in ctrl.get("parts", []):
                if part.get("name") == "statement":
                    statement = _resolve_params(part.get("prose", ""), params)
                elif part.get("name") == "guidance":
                    guidance = _resolve_params(part.get("prose", ""), params)
            for prop in ctrl.get("props", []):
                if prop.get("name") == "risk-statement":
                    risk_statement = prop.get("value", "")
            controls.append(dict(
                control_id=ctrl["id"], control_title=ctrl["title"],
                group_id=group_id, group_title=group_title,
                statement=statement, guidance=guidance,
                risk_statement=risk_statement,
            ))
    return controls


def resolve_profiles(profiles_dir: str) -> dict[str, set[str]]:
    files = [
        "low-risk-level-0.json", "low-risk-level-1.json", "low-risk-level-2.json",
        "medium-risk-level-0.json", "medium-risk-level-1.json", "medium-risk-level-2.json",
    ]
    raw: dict[str, dict] = {}
    for pf in files:
        path = os.path.join(profiles_dir, pf)
        if not os.path.exists(path):
            continue
        data = _load_json(path)
        profile = data.get("profile", data)
        meta = profile.get("metadata", {})
        label = next((p["value"] for p in meta.get("props", []) if p["name"] == "label"), pf)
        ids: set[str] = set()
        imports_profiles: list[str] = []
        for imp in profile.get("imports", []):
            if "include-all" in imp:
                imports_profiles.append(imp["href"])
            for ic in imp.get("include-controls", []):
                ids.update(ic.get("with-ids", []))
        raw[pf] = dict(label=label, control_ids=ids, imports_profiles=imports_profiles)

    resolved: dict[str, set[str]] = {}

    def _resolve(filename: str) -> set[str]:
        if filename in resolved:
            return resolved[filename]
        p = raw.get(filename, {})
        ids = set(p.get("control_ids", set()))
        for href in p.get("imports_profiles", []):
            ids |= _resolve(href.split("/")[-1])
        resolved[filename] = ids
        return ids

    result: dict[str, set[str]] = {}
    for pf in files:
        if pf in raw:
            _resolve(pf)
            result[raw[pf]["label"]] = resolved[pf]
    return result


def clone_or_pull_repo(target: str = "/tmp/tech-standards") -> str:
    if not os.path.exists(target):
        subprocess.run(
            ["git", "clone", "https://github.com/GovTechSG/tech-standards.git", target],
            check=True, capture_output=True,
        )
    else:
        subprocess.run(["git", "-C", target, "pull"], capture_output=True)
    return target


# ---------------------------------------------------------------------------
# Compliance Mapping  (137 controls)
# ---------------------------------------------------------------------------

# Cloud-specific evidence URLs: { control_id: { "aws": url, "azure": url, "gcp": url } }
# Only controls with genuinely different URLs per cloud are listed here.
CLOUD_URLS: dict[str, dict[str, str]] = {
    "ns-1": {
        "aws": "https://docs.databricks.com/aws/en/security/network/classic/customer-managed-vpc",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/security/network/classic/vnet-inject",
        "gcp": "https://docs.databricks.com/gcp/en/security/network/classic/customer-managed-vpc",
    },
    "ns-2": {
        "aws": "https://docs.databricks.com/aws/en/security/network/serverless-network-security/",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/security/network/serverless-network-security",
        "gcp": "https://docs.databricks.com/gcp/en/security/network/serverless-network-security/",
    },
    "ns-3": {
        "aws": "https://docs.databricks.com/aws/en/security/network/front-end/ip-access-list",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/security/network/front-end/ip-access-list",
        "gcp": "https://docs.databricks.com/gcp/en/security/network/front-end/ip-access-list",
    },
    "ns-5": {
        "aws": "https://docs.databricks.com/aws/en/security/network/front-end/ip-access-list",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/security/network/front-end/ip-access-list",
        "gcp": "https://docs.databricks.com/gcp/en/security/network/front-end/ip-access-list",
    },
    "ns-7": {
        "aws": "https://docs.databricks.com/aws/en/security/keys/encrypt-otw",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/security/keys/encrypt-otw",
        "gcp": "https://docs.databricks.com/gcp/en/security/keys/encrypt-otw",
    },
    "ns-10": {
        "aws": "https://docs.databricks.com/aws/en/security/network/classic/privatelink",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/security/network/front-end/front-end-private-connect",
        "gcp": "https://docs.databricks.com/gcp/en/security/network/classic/private-service-connect",
    },
    "dp-2": {
        "aws": "https://docs.databricks.com/aws/en/security/keys/customer-managed-keys",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/security/keys/customer-managed-keys",
        "gcp": "https://docs.databricks.com/gcp/en/security/keys/customer-managed-keys",
    },
    "dp-3": {
        "aws": "https://docs.databricks.com/aws/en/security/keys/encrypt-otw",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/security/keys/encrypt-otw",
        "gcp": "https://docs.databricks.com/gcp/en/security/keys/encrypt-otw",
    },
    "lm-4": {
        "aws": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/admin/system-tables/audit-logs",
        "gcp": "https://docs.databricks.com/gcp/en/admin/system-tables/audit-logs",
    },
    "lm-1": {
        "aws": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/admin/system-tables/audit-logs",
        "gcp": "https://docs.databricks.com/gcp/en/admin/system-tables/audit-logs",
    },
    "lm-5": {
        "aws": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/admin/system-tables/audit-logs",
        "gcp": "https://docs.databricks.com/gcp/en/admin/system-tables/audit-logs",
    },
    "lm-6": {
        "aws": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/admin/system-tables/audit-logs",
        "gcp": "https://docs.databricks.com/gcp/en/admin/system-tables/audit-logs",
    },
    "lm-12": {
        "aws": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/admin/system-tables/audit-logs",
        "gcp": "https://docs.databricks.com/gcp/en/admin/system-tables/audit-logs",
    },
    "lm-7": {
        "aws": "https://docs.databricks.com/aws/en/compute/configure#cluster-log-delivery",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/security/privacy/enhanced-security-monitoring",
        "gcp": "https://docs.databricks.com/gcp/en/compute/configure#cluster-log-delivery",
    },
    "is-5": {
        "aws": "https://docs.databricks.com/aws/en/security/",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/security/privacy/enhanced-security-monitoring",
        "gcp": "https://docs.databricks.com/gcp/en/security/",
    },
    "is-7": {
        "aws": "https://docs.databricks.com/aws/en/security/",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/security/privacy/enhanced-security-monitoring",
        "gcp": "https://docs.databricks.com/gcp/en/security/",
    },
    "is-8": {
        "aws": "https://docs.databricks.com/aws/en/security/",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/security/privacy/enhanced-security-monitoring",
        "gcp": "https://docs.databricks.com/gcp/en/security/",
    },
    "ac-1": {
        "aws": "https://docs.databricks.com/aws/en/data-governance/unity-catalog/access-control",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/data-governance/unity-catalog/access-control",
        "gcp": "https://docs.databricks.com/gcp/en/data-governance/unity-catalog/access-control",
    },
    "ac-2": {
        "aws": "https://docs.databricks.com/aws/en/security/auth/single-sign-on/",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/security/auth/single-sign-on/",
        "gcp": "https://docs.databricks.com/gcp/en/security/auth/single-sign-on/",
    },
    "ac-8": {
        "aws": "https://docs.databricks.com/aws/en/admin/users-groups/scim/",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/admin/users-groups/scim/",
        "gcp": "https://docs.databricks.com/gcp/en/admin/users-groups/scim/",
    },
    "ac-12": {
        "aws": "https://docs.databricks.com/aws/en/security/auth/single-sign-on/",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/security/auth/single-sign-on/",
        "gcp": "https://docs.databricks.com/gcp/en/security/auth/single-sign-on/",
    },
    "as-8": {
        "aws": "https://docs.databricks.com/aws/en/security/secrets/",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/security/secrets/",
        "gcp": "https://docs.databricks.com/gcp/en/security/secrets/",
    },
    "ck-1": {
        "aws": "https://docs.databricks.com/aws/en/security/keys/customer-managed-keys",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/security/keys/customer-managed-keys",
        "gcp": "https://docs.databricks.com/gcp/en/security/keys/customer-managed-keys",
    },
    "ck-2": {
        "aws": "https://docs.databricks.com/aws/en/security/keys/customer-managed-keys",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/security/keys/customer-managed-keys",
        "gcp": "https://docs.databricks.com/gcp/en/security/keys/customer-managed-keys",
    },
    "ck-3": {
        "aws": "https://docs.databricks.com/aws/en/security/keys/customer-managed-keys",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/security/keys/customer-managed-keys",
        "gcp": "https://docs.databricks.com/gcp/en/security/keys/customer-managed-keys",
    },
    "sd-8": {
        "aws": "https://docs.databricks.com/aws/en/dev-tools/bundles/",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/dev-tools/bundles/",
        "gcp": "https://docs.databricks.com/gcp/en/dev-tools/bundles/",
    },
    "dp-1": {
        "aws": "https://docs.databricks.com/aws/en/data-governance/unity-catalog/",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/data-governance/unity-catalog/",
        "gcp": "https://docs.databricks.com/gcp/en/data-governance/unity-catalog/",
    },
    "br-1": {
        "aws": "https://docs.databricks.com/aws/en/delta/history",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/delta/history",
        "gcp": "https://docs.databricks.com/gcp/en/delta/history",
    },
    "br-4": {
        "aws": "https://docs.databricks.com/aws/en/admin/disaster-recovery",
        "azure": "https://learn.microsoft.com/en-us/azure/databricks/admin/disaster-recovery",
        "gcp": "https://docs.databricks.com/gcp/en/admin/disaster-recovery",
    },
}

# Cloud-specific compliance notes (where status differs per cloud)
CLOUD_NOTES: dict[str, dict[str, str]] = {
    "ns-7": {
        "aws": "Requires explicit init-script configuration for inter-node encryption (AES-128 over TLS 1.3).",
        "azure": "Requires explicit configuration for inter-node encryption.",
        "gcp": "Inter-node traffic encrypted by default via Google Cloud infrastructure.",
    },
    "ns-9": {
        "aws": "Use AWS Network Firewall or third-party IPS/IDS appliances in customer VPC.",
        "azure": "Enhanced Security Monitoring provides host-level IDS. Azure Firewall for network IPS.",
        "gcp": "Use GCP Cloud IDS or third-party IPS/IDS in customer VPC.",
    },
    "is-5": {
        "aws": "Databricks-hardened AMIs. CIS benchmarks applied to compute images.",
        "azure": "Enhanced Security Monitoring includes file integrity monitoring and CIS-hardened images.",
        "gcp": "Databricks-hardened images on GCE instances.",
    },
    "is-7": {
        "aws": "No built-in malware protection on classic compute. Customer adds endpoint security.",
        "azure": "Enhanced Security Monitoring provides antivirus/malware monitoring.",
        "gcp": "No built-in malware protection on classic compute. Customer adds endpoint security.",
    },
    "is-8": {
        "aws": "No built-in EDR. Customer deploys endpoint security solutions.",
        "azure": "Enhanced Security Monitoring provides EDR-like capabilities.",
        "gcp": "No built-in EDR. Customer deploys endpoint security solutions.",
    },
    "lm-7": {
        "aws": "Cluster driver/executor logs available. No built-in host security event logging.",
        "azure": "Enhanced Security Monitoring provides host-level security event logging with file integrity monitoring.",
        "gcp": "Cluster logs available. No built-in host security event logging.",
    },
    "dp-3": {
        "aws": "TLS 1.2+ for all connections. Inter-node encryption requires explicit configuration.",
        "azure": "TLS 1.2+ for all connections. Inter-node encryption requires explicit configuration.",
        "gcp": "TLS 1.2+ for all connections. Inter-node encryption is default.",
    },
}


COMPLIANCE_MAP: dict[str, dict[str, str]] = {
    # AS – Application Security
    "as-1": {"status": "Customer Responsibility", "capability": "Customers must validate inputs in their own applications/notebooks. Databricks uses parameterized SQL internally.", "url": "https://docs.databricks.com/aws/en/security/"},
    "as-2": {"status": "Customer Responsibility", "capability": "Customers should use parameterized queries. Unity Catalog enforces SQL permissions.", "url": "https://docs.databricks.com/aws/en/sql/language-manual/sql-ref-syntax-qry-select.html"},
    "as-3": {"status": "Customer Responsibility", "capability": "Customers must sanitize outputs in their own Databricks Apps.", "url": ""},
    "as-4": {"status": "Compliant", "capability": "Databricks enforces rate limiting on authentication endpoints and API calls.", "url": "https://docs.databricks.com/aws/en/resources/limits.html"},
    "as-5": {"status": "Compliant", "capability": "SSO via IdP enforces password policies. Databricks-managed passwords (deprecated) enforced complexity.", "url": "https://docs.databricks.com/aws/en/security/auth/single-sign-on/"},
    "as-6": {"status": "Compliant", "capability": "Password hashing/salting handled internally. With SSO, delegated to IdP.", "url": "https://docs.databricks.com/aws/en/security/auth/single-sign-on/"},
    "as-7": {"status": "Compliant", "capability": "Unity Catalog enforces access control checks on every data access. All permissions evaluated server-side.", "url": "https://docs.databricks.com/aws/en/data-governance/unity-catalog/access-control"},
    "as-8": {"status": "Compliant", "capability": "Databricks Secret Scopes (Databricks-backed or Azure Key Vault / AWS Secrets Manager / HashiCorp Vault).", "url": "https://docs.databricks.com/aws/en/security/secrets/"},
    "as-9": {"status": "Customer Responsibility", "capability": "CSP headers relevant for customer-built Databricks Apps. Platform UI sets appropriate headers.", "url": ""},
    "as-10": {"status": "Compliant", "capability": "Databricks platform enforces HSTS on all web endpoints.", "url": "https://www.databricks.com/trust/security-features"},
    "as-11": {"status": "Compliant", "capability": "Configurable session timeouts. Tokens securely generated and invalidated on logout.", "url": "https://docs.databricks.com/aws/en/security/auth/"},
    "as-12": {"status": "Not Applicable", "capability": "Databricks is a data analytics platform, not a file-upload web application.", "url": ""},
    "as-13": {"status": "Compliant", "capability": "Databricks does not expose internal system details to end users. Error messages sanitized.", "url": "https://www.databricks.com/trust/security-features"},
    "as-14": {"status": "Compliant", "capability": "Industry-standard cryptographic libraries (TLS 1.2+, AES-256).", "url": "https://docs.databricks.com/aws/en/security/keys/"},
    # SC – Software Supply Chain
    "sc-1": {"status": "Customer Responsibility", "capability": "Databricks Repos provides Git integration. Customers manage their own repositories.", "url": "https://docs.databricks.com/aws/en/repos/"},
    "sc-2": {"status": "Customer Responsibility", "capability": "Commit signing is a Git-provider feature.", "url": "https://docs.databricks.com/aws/en/repos/"},
    "sc-3": {"status": "Customer Responsibility", "capability": "Peer review via Git workflow. Databricks Repos supports PR workflows.", "url": "https://docs.databricks.com/aws/en/repos/"},
    "sc-4": {"status": "Customer Responsibility", "capability": "Customers manage dependency versions in requirements.txt or cluster libraries.", "url": "https://docs.databricks.com/aws/en/libraries/"},
    "sc-5": {"status": "Customer Responsibility", "capability": "Databricks Workflows/Jobs and Asset Bundles provide CI/CD capabilities.", "url": "https://docs.databricks.com/aws/en/dev-tools/bundles/"},
    "sc-6": {"status": "Customer Responsibility", "capability": "Databricks supports cluster-scoped and job-scoped library installation.", "url": "https://docs.databricks.com/aws/en/libraries/"},
    "sc-7": {"status": "Customer Responsibility", "capability": "Software artefact signing is outside Databricks scope.", "url": ""},
    "sc-8": {"status": "Customer Responsibility", "capability": "Signature verification managed by customer's deployment pipeline.", "url": ""},
    "sc-9": {"status": "Partially Compliant", "capability": "Databricks Repos enables code collaboration via Git. Unity Catalog governs shared assets.", "url": "https://docs.databricks.com/aws/en/repos/"},
    # ST – Security Testing
    "st-1": {"status": "Shared Responsibility", "capability": "Databricks performs vulnerability assessments on its platform. SAT helps assess workspace posture.", "url": "https://www.databricks.com/trust/security-features/best-practices"},
    "st-2": {"status": "Shared Responsibility", "capability": "SAT provides CSPM for Databricks workspaces. Customers integrate with cloud-native CSPM.", "url": "https://www.databricks.com/trust/security-features/best-practices"},
    "st-3": {"status": "Compliant", "capability": "Databricks operates a responsible vulnerability disclosure programme via HackerOne.", "url": "https://www.databricks.com/trust/security-features"},
    "st-4": {"status": "Shared Responsibility", "capability": "Databricks conducts regular penetration testing. Customers test their own applications.", "url": "https://www.databricks.com/trust/security-features"},
    "st-5": {"status": "Shared Responsibility", "capability": "Databricks manages platform vulnerabilities (DBR patching). Customers manage their code/libraries.", "url": "https://docs.databricks.com/aws/en/release-notes/runtime/"},
    # NS – Network Security
    "ns-1": {"status": "Compliant", "capability": "Customer-managed VPC/VNet with dedicated subnets. Serverless uses isolated infrastructure.", "url": "https://docs.databricks.com/aws/en/security/network/classic/customer-managed-vpc"},
    "ns-2": {"status": "Compliant", "capability": "VPC endpoints, Private Link, serverless egress control restrict access to CSP resources.", "url": "https://docs.databricks.com/aws/en/security/network/serverless-network-security/"},
    "ns-3": {"status": "Compliant", "capability": "IP access lists, serverless egress deny-by-default, NSGs/Security Groups.", "url": "https://docs.databricks.com/aws/en/security/network/front-end/ip-access-list"},
    "ns-4": {"status": "Compliant", "capability": "VPC/VNet peering, Transit Gateway, Private Link for inter-network connectivity.", "url": "https://docs.databricks.com/aws/en/security/network/classic/customer-managed-vpc"},
    "ns-5": {"status": "Compliant", "capability": "NSGs, Security Groups, IP access lists, context-based ingress controls.", "url": "https://docs.databricks.com/aws/en/security/network/front-end/ip-access-list"},
    "ns-6": {"status": "Compliant", "capability": "Valid, trusted SSL/TLS certificates. TLS 1.2+ enforced.", "url": "https://docs.databricks.com/aws/en/security/keys/"},
    "ns-7": {"status": "Partially Compliant", "capability": "TLS 1.2+ for API calls. Inter-node encryption requires config on AWS/Azure; default on GCP.", "url": "https://docs.databricks.com/aws/en/security/keys/"},
    "ns-8": {"status": "Customer Responsibility", "capability": "GEN connectivity is customer/agency responsibility. Databricks supports Private Link/VPN.", "url": ""},
    "ns-9": {"status": "Partially Compliant", "capability": "Enhanced Security Monitoring (Azure). Customers can deploy IPS/IDS via network appliances.", "url": "https://learn.microsoft.com/en-us/azure/databricks/security/privacy/enhanced-security-monitoring"},
    "ns-10": {"status": "Compliant", "capability": "AWS PrivateLink, Azure Private Link, GCP Private Service Connect. Can reject all public connections.", "url": "https://docs.databricks.com/aws/en/security/network/concepts/privatelink-concepts"},
    "ns-11": {"status": "Customer Responsibility", "capability": "Firewall change alerts via cloud provider tools (CloudTrail, Azure Monitor, etc.).", "url": ""},
    # BR – Backup and Recovery
    "br-1": {"status": "Partially Compliant", "capability": "Delta Lake time travel and CLONE for backups. Customer data backup is customer responsibility.", "url": "https://docs.databricks.com/aws/en/delta/history.html"},
    "br-2": {"status": "Customer Responsibility", "capability": "Databricks provides DR patterns. Customers must implement and test recovery.", "url": "https://docs.databricks.com/aws/en/admin/disaster-recovery"},
    "br-3": {"status": "Partially Compliant", "capability": "Delta retention configurable. Audit logs retained 1 year. Broader retention customer-managed.", "url": "https://docs.databricks.com/aws/en/delta/history.html"},
    "br-4": {"status": "Customer Responsibility", "capability": "Databricks provides DR documentation with active-passive patterns.", "url": "https://docs.databricks.com/aws/en/admin/disaster-recovery"},
    # DP – Data Protection
    "dp-1": {"status": "Compliant", "capability": "Workspaces deployed in specific regions. Data stays in chosen region.", "url": "https://docs.databricks.com/aws/en/data-governance/unity-catalog/"},
    "dp-2": {"status": "Compliant", "capability": "AES-256 default encryption. CMK/BYOK via AWS KMS, Azure Key Vault, GCP KMS.", "url": "https://docs.databricks.com/aws/en/security/keys/customer-managed-keys"},
    "dp-3": {"status": "Compliant", "capability": "TLS 1.2+ for all data in transit. Inter-node encryption configurable.", "url": "https://docs.databricks.com/aws/en/security/keys/"},
    "dp-4": {"status": "Partially Compliant", "capability": "Databricks runs on GCC-eligible clouds but explicit GCC certification needs GovTech validation.", "url": "https://www.databricks.com/trust/compliance"},
    "dp-5": {"status": "Customer Responsibility", "capability": "Data sanitisation is customer responsibility. Delta VACUUM removes old files.", "url": "https://docs.databricks.com/aws/en/delta/vacuum.html"},
    "dp-6": {"status": "Customer Responsibility", "capability": "Physical storage destruction managed by cloud provider (NIST 800-88).", "url": ""},
    "dp-7": {"status": "Partially Compliant", "capability": "Serverless egress control for network-level DLP. No built-in content-level DLP scanning.", "url": "https://docs.databricks.com/aws/en/security/network/serverless-network-security/"},
    # LM – Logging and Monitoring
    "lm-1": {"status": "Compliant", "capability": "Audit logs in system tables (system.access.audit), separate from user data.", "url": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs"},
    "lm-2": {"status": "Partially Compliant", "capability": "System tables are read-only. For full tamper resistance, stream to WORM storage.", "url": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs"},
    "lm-3": {"status": "Compliant", "capability": "VPC Flow Logs / NSG Flow Logs via cloud provider integration.", "url": "https://docs.databricks.com/aws/en/security/network/"},
    "lm-4": {"status": "Compliant", "capability": "Comprehensive audit logging via system.access.audit. Covers all events.", "url": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs"},
    "lm-5": {"status": "Compliant", "capability": "SQL query history in system tables. All database operations in audit logs.", "url": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs"},
    "lm-6": {"status": "Compliant", "capability": "All access events captured with user identity, timestamp, and action.", "url": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs"},
    "lm-7": {"status": "Partially Compliant", "capability": "Enhanced Security Monitoring (Azure) provides host-level logging. Cluster logs available.", "url": "https://learn.microsoft.com/en-us/azure/databricks/security/privacy/enhanced-security-monitoring"},
    "lm-8": {"status": "Compliant", "capability": "Up to 1 year retention in system tables. Configurable streaming to long-term storage.", "url": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs"},
    "lm-9": {"status": "Partially Compliant", "capability": "SAT + SIEM integration. SQL Alerts on system tables. No built-in security alerting.", "url": "https://www.databricks.com/trust/security-features/best-practices"},
    "lm-10": {"status": "Compliant", "capability": "System tables for billing/usage. Cluster metrics and SQL Alerts.", "url": "https://docs.databricks.com/aws/en/admin/system-tables/"},
    "lm-11": {"status": "Customer Responsibility", "capability": "SLA monitoring is customer responsibility.", "url": ""},
    "lm-12": {"status": "Compliant", "capability": "Centralized audit logs in system tables across all workspaces sharing a metastore.", "url": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs"},
    "lm-13": {"status": "Partially Compliant", "capability": "Audit logs capture all DB activity. Customers build anomaly detection. No built-in tool.", "url": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs"},
    "lm-14": {"status": "Not Applicable", "capability": "Databricks is not a website hosting platform.", "url": ""},
    "lm-15": {"status": "Compliant", "capability": "JSON-structured audit logs with consistent schema.", "url": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs"},
    "lm-16": {"status": "Customer Responsibility", "capability": "Customers define and monitor key signals using SQL Alerts or external tools.", "url": ""},
    "lm-17": {"status": "Customer Responsibility", "capability": "Software delivery monitoring via Workflows job run history.", "url": ""},
    "lm-18": {"status": "Not Applicable", "capability": "WOGAA is for SG government public-facing websites.", "url": ""},
    "lm-19": {"status": "Customer Responsibility", "capability": "Customers must ensure their logs don't contain sensitive data.", "url": ""},
    "lm-20": {"status": "Partially Compliant", "capability": "Audit logs support UEBA analysis. No built-in UEBA tool.", "url": ""},
    # AC – Access Control
    "ac-1": {"status": "Compliant", "capability": "Unity Catalog fine-grained RBAC and ABAC. No default access to data.", "url": "https://docs.databricks.com/aws/en/data-governance/unity-catalog/access-control"},
    "ac-2": {"status": "Compliant", "capability": "MFA via IdP integration (SAML 2.0, OIDC).", "url": "https://docs.databricks.com/aws/en/security/auth/single-sign-on/"},
    "ac-3": {"status": "Partially Compliant", "capability": "SCIM deprovisioning. PATs auto-expire. No built-in inactive account detection.", "url": "https://docs.databricks.com/aws/en/admin/users-groups/scim/"},
    "ac-4": {"status": "Partially Compliant", "capability": "Audit logs for access reviews. No built-in access review workflow.", "url": "https://docs.databricks.com/aws/en/admin/system-tables/audit-logs"},
    "ac-5": {"status": "Customer Responsibility", "capability": "Endpoint device hardening is customer responsibility.", "url": ""},
    "ac-6": {"status": "Compliant", "capability": "No default credentials. All accounts require explicit creation. SSO recommended.", "url": "https://docs.databricks.com/aws/en/security/auth/"},
    "ac-7": {"status": "Not Applicable", "capability": "Singpass/Corppass is for SG government external-facing apps.", "url": ""},
    "ac-8": {"status": "Compliant", "capability": "SCIM provisioning from IdP automates account lifecycle.", "url": "https://docs.databricks.com/aws/en/admin/users-groups/scim/"},
    "ac-9": {"status": "Customer Responsibility", "capability": "Endpoint device management is customer responsibility.", "url": ""},
    "ac-10": {"status": "Partially Compliant", "capability": "Identity-based via SSO. Device-based requires IdP conditional access.", "url": "https://docs.databricks.com/aws/en/security/network/front-end/ip-access-list"},
    "ac-11": {"status": "Not Applicable", "capability": "Databricks is a multi-tenant SaaS platform.", "url": ""},
    "ac-12": {"status": "Compliant", "capability": "SSO via SAML 2.0 and OIDC. Unified login by default.", "url": "https://docs.databricks.com/aws/en/security/auth/single-sign-on/"},
    "ac-13": {"status": "Compliant", "capability": "PAT expiry configurable (max 730 days). Auto-revoke after 90 days inactivity.", "url": "https://docs.databricks.com/aws/en/admin/access-control/tokens"},
    "ac-14": {"status": "Compliant", "capability": "Admin console, SCIM API, system tables provide full account inventory.", "url": "https://docs.databricks.com/aws/en/admin/users-groups/"},
    "ac-15": {"status": "Customer Responsibility", "capability": "Validation testing of SCIM provisioning is customer responsibility.", "url": ""},
    # CS – Container Security
    "cs-1": {"status": "Not Applicable", "capability": "Databricks manages container images internally.", "url": ""},
    "cs-2": {"status": "Not Applicable", "capability": "Databricks uses minimal, hardened container images internally.", "url": ""},
    "cs-3": {"status": "Compliant", "capability": "Databricks Secret Scopes for secure runtime secret injection.", "url": "https://docs.databricks.com/aws/en/security/secrets/"},
    "cs-4": {"status": "Not Applicable", "capability": "Container user privileges managed internally.", "url": ""},
    "cs-5": {"status": "Not Applicable", "capability": "Dockerfile management internal to Databricks.", "url": ""},
    "cs-6": {"status": "Not Applicable", "capability": "Container filesystem managed internally.", "url": ""},
    "cs-7": {"status": "Not Applicable", "capability": "Databricks scans its own container images.", "url": ""},
    "cs-8": {"status": "Not Applicable", "capability": "Databricks uses private container registries internally.", "url": ""},
    "cs-9": {"status": "Not Applicable", "capability": "Container orchestrator access managed internally.", "url": ""},
    "cs-10": {"status": "Compliant", "capability": "Workload isolation between customers/clusters. Serverless multi-tenant isolation.", "url": "https://docs.databricks.com/aws/en/security/"},
    "cs-11": {"status": "Not Applicable", "capability": "Container runtime security managed internally.", "url": ""},
    # PM – Security Programme Management
    "pm-1": {"status": "Shared Responsibility", "capability": "Databricks has SIRT and incident management. Customers need their own plan.", "url": "https://www.databricks.com/trust/security-features"},
    "pm-2": {"status": "Customer Responsibility", "capability": "Risk assessment is customer responsibility. Databricks provides SOC 2 reports.", "url": "https://www.databricks.com/trust/compliance"},
    "pm-3": {"status": "Customer Responsibility", "capability": "SSP development is customer responsibility.", "url": "https://www.databricks.com/trust/security-features"},
    "pm-4": {"status": "Customer Responsibility", "capability": "Residual risk approval is organizational governance.", "url": ""},
    "pm-5": {"status": "Customer Responsibility", "capability": "Central SSP submission is customer/agency responsibility.", "url": ""},
    "pm-6": {"status": "Compliant", "capability": "Comprehensive system documentation: architecture, security, API, admin guides.", "url": "https://docs.databricks.com/"},
    "pm-7": {"status": "Partially Compliant", "capability": "SOC 2, ISO 27001, ISO 27701, HIPAA, FedRAMP, CSA STAR, HITRUST, PCI-DSS. No direct MTCS.", "url": "https://www.databricks.com/trust/compliance"},
    "pm-8": {"status": "Customer Responsibility", "capability": "SaaS whitelisting is a GovTech governance process.", "url": ""},
    # IS – Infrastructure Security
    "is-1": {"status": "Not Applicable", "capability": "Databricks is managed SaaS/PaaS. Infrastructure agents handled internally.", "url": ""},
    "is-2": {"status": "Partially Compliant", "capability": "Databricks patches its platform. Customers manage runtime versions and libraries.", "url": "https://docs.databricks.com/aws/en/release-notes/runtime/"},
    "is-3": {"status": "Compliant", "capability": "Workspace/account admin roles separate and restricted. Compute policies restrict operations.", "url": "https://docs.databricks.com/aws/en/admin/"},
    "is-4": {"status": "Partially Compliant", "capability": "Serverless provides minimal environments. Classic clusters allow custom libraries.", "url": "https://docs.databricks.com/aws/en/security/"},
    "is-5": {"status": "Compliant", "capability": "Hardened compute images (CIS). Enhanced Security Monitoring. Serverless hardened images.", "url": "https://learn.microsoft.com/en-us/azure/databricks/security/privacy/enhanced-security-monitoring"},
    "is-6": {"status": "Compliant", "capability": "Remote admin via Web UI, REST API, CLI — all with SSO/MFA and TLS.", "url": "https://docs.databricks.com/aws/en/security/auth/"},
    "is-7": {"status": "Partially Compliant", "capability": "Enhanced Security Monitoring (Azure) for malware. AWS/GCP may need additional tooling.", "url": "https://learn.microsoft.com/en-us/azure/databricks/security/privacy/enhanced-security-monitoring"},
    "is-8": {"status": "Partially Compliant", "capability": "Enhanced Security Monitoring (Azure) for EDR-like capabilities.", "url": "https://learn.microsoft.com/en-us/azure/databricks/security/privacy/enhanced-security-monitoring"},
    "is-9": {"status": "Compliant", "capability": "DBR versions have defined support lifecycle with LTS releases.", "url": "https://docs.databricks.com/aws/en/release-notes/runtime/"},
    "is-10": {"status": "Compliant", "capability": "Cloud provider NTP services. All logs include consistent timestamps.", "url": ""},
    "is-11": {"status": "Customer Responsibility", "capability": "Domain name registration is organizational IT governance.", "url": ""},
    "is-12": {"status": "Customer Responsibility", "capability": "DNSSEC managed by customer's DNS provider.", "url": ""},
    "is-13": {"status": "Customer Responsibility", "capability": "Defensive domain registration is customer responsibility.", "url": ""},
    "is-14": {"status": "Not Applicable", "capability": "Databricks does not send SMS.", "url": ""},
    # SD – Secure Development
    "sd-1": {"status": "Customer Responsibility", "capability": "Push protection is a Git provider feature.", "url": "https://docs.databricks.com/aws/en/repos/"},
    "sd-2": {"status": "Customer Responsibility", "capability": "Branch permissions configured in Git provider.", "url": "https://docs.databricks.com/aws/en/repos/"},
    "sd-3": {"status": "Customer Responsibility", "capability": "CI via Databricks Workflows/Jobs triggered by Git events.", "url": "https://docs.databricks.com/aws/en/dev-tools/bundles/"},
    "sd-4": {"status": "Customer Responsibility", "capability": "Static analysis is customer responsibility.", "url": ""},
    "sd-5": {"status": "Customer Responsibility", "capability": "Dependency scanning via external tools (Snyk, Dependabot).", "url": ""},
    "sd-6": {"status": "Customer Responsibility", "capability": "Secret detection is a Git provider feature.", "url": ""},
    "sd-7": {"status": "Partially Compliant", "capability": "Databricks Secret Scopes for CI/CD secrets. Secrets redacted in logs.", "url": "https://docs.databricks.com/aws/en/security/secrets/"},
    "sd-8": {"status": "Compliant", "capability": "Separate workspaces for dev/staging/prod. Asset Bundles multi-target.", "url": "https://docs.databricks.com/aws/en/dev-tools/bundles/"},
    # DC – Datacentre
    "dc-1": {"status": "Compliant", "capability": "Hosted on major cloud providers in customer-selected regions.", "url": "https://www.databricks.com/trust/security-features"},
    "dc-2": {"status": "Compliant", "capability": "Physical access managed by cloud providers (SOC 2, ISO 27001 certified).", "url": "https://www.databricks.com/trust/compliance"},
    # TP – Third Party Management
    "tp-1": {"status": "Compliant", "capability": "Enterprise SLA with uptime guarantees, support response times.", "url": "https://www.databricks.com/legal/sla"},
    "tp-2": {"status": "Compliant", "capability": "Regular third-party audits: SOC 2, ISO 27001, HIPAA, FedRAMP, HITRUST.", "url": "https://www.databricks.com/trust/compliance"},
    "tp-3": {"status": "Customer Responsibility", "capability": "Offshoring restrictions are governance decisions. Data residency controls available.", "url": ""},
    "tp-4": {"status": "Compliant", "capability": "SOC 2 and ISO 27001 reports available under NDA.", "url": "https://www.databricks.com/trust/compliance"},
    "tp-5": {"status": "Not Applicable", "capability": "Databricks is a SaaS platform, not a development outsourcing service.", "url": ""},
    "tp-6": {"status": "Customer Responsibility", "capability": "Supplier assessment of Databricks is customer responsibility.", "url": "https://www.databricks.com/trust/compliance"},
    # CK – Cryptography
    "ck-1": {"status": "Compliant", "capability": "CMK via AWS KMS, Azure Key Vault, GCP Cloud KMS. Multi-Key Protection.", "url": "https://docs.databricks.com/aws/en/security/keys/customer-managed-keys"},
    "ck-2": {"status": "Compliant", "capability": "Key rotation via cloud provider KMS.", "url": "https://docs.databricks.com/aws/en/security/keys/customer-managed-keys"},
    "ck-3": {"status": "Compliant", "capability": "Full KMS integration. Key lifecycle via cloud provider KMS.", "url": "https://docs.databricks.com/aws/en/security/keys/customer-managed-keys"},
}

STATUS_COLORS: dict[str, str] = {
    "Compliant": "#2ecc71",
    "Partially Compliant": "#f39c12",
    "Shared Responsibility": "#3498db",
    "Customer Responsibility": "#9b59b6",
    "Not Applicable": "#95a5a6",
    "Insufficient Information": "#e74c3c",
}


# ---------------------------------------------------------------------------
# Build full assessment rows (for seeding into database)
# ---------------------------------------------------------------------------

def build_assessment_rows(
    catalog_path: str, profiles_dir: str
) -> list[dict]:
    controls = parse_catalog(catalog_path)
    profiles = resolve_profiles(profiles_dir)
    rows = []
    for ctrl in controls:
        cid = ctrl["control_id"]
        m = COMPLIANCE_MAP.get(cid, {"status": "Insufficient Information", "capability": "No assessment available.", "url": ""})
        default_url = m["url"]
        cloud_urls = CLOUD_URLS.get(cid, {})
        cloud_notes = CLOUD_NOTES.get(cid, {})
        rows.append(dict(
            **ctrl,
            compliance_status=m["status"],
            databricks_capability=m["capability"],
            evidence_url=default_url,
            evidence_url_aws=cloud_urls.get("aws", default_url),
            evidence_url_azure=cloud_urls.get("azure", default_url),
            evidence_url_gcp=cloud_urls.get("gcp", default_url),
            cloud_note_aws=cloud_notes.get("aws", ""),
            cloud_note_azure=cloud_notes.get("azure", ""),
            cloud_note_gcp=cloud_notes.get("gcp", ""),
            profile_low_risk_level_0=cid in profiles.get("low-risk-level-0", set()),
            profile_low_risk_level_1=cid in profiles.get("low-risk-level-1", set()),
            profile_low_risk_level_2=cid in profiles.get("low-risk-level-2", set()),
            profile_medium_risk_level_0=cid in profiles.get("medium-risk-level-0", set()),
            profile_medium_risk_level_1=cid in profiles.get("medium-risk-level-1", set()),
            profile_medium_risk_level_2=cid in profiles.get("medium-risk-level-2", set()),
        ))
    return rows


# ---------------------------------------------------------------------------
# OSCAL Assessment Results export
# ---------------------------------------------------------------------------

def to_oscal_assessment_results(controls: list[dict]) -> dict:
    status_map = {
        "Compliant": "satisfied", "Partially Compliant": "other",
        "Shared Responsibility": "other", "Customer Responsibility": "not-satisfied",
        "Not Applicable": "other", "Insufficient Information": "other",
    }
    findings, observations = [], []
    for r in controls:
        obs_uuid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"obs-{r['control_id']}"))
        finding_uuid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"finding-{r['control_id']}"))
        observation = dict(
            uuid=obs_uuid,
            title=f"Assessment of {r['control_id']}: {r['control_title']}",
            description=r.get("databricks_capability", ""),
            methods=["EXAMINE", "INTERVIEW"],
            collected=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00"),
        )
        if r.get("evidence_url"):
            observation["relevant-evidence"] = [{"href": r["evidence_url"], "description": "Databricks documentation"}]
        observations.append(observation)
        finding = dict(
            uuid=finding_uuid,
            title=f"{r['control_id']}: {r['control_title']}",
            description=f"IM8 Control: {r.get('statement', '')}",
            target=dict(
                type="objective-id", **{"target-id": r["control_id"]},
                title=r["control_title"],
                status={"state": status_map.get(r.get("compliance_status", ""), "other")},
                props=[{"name": "compliance-status", "value": r.get("compliance_status", "")}],
            ),
            **{"related-observations": [{"observation-uuid": obs_uuid}]},
        )
        findings.append(finding)
    return {
        "assessment-results": {
            "uuid": str(uuid.uuid4()),
            "metadata": {
                "title": "IM8 Reform Compliance Assessment - Databricks Platform",
                "last-modified": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00"),
                "version": "1.0.0", "oscal-version": "1.1.2",
            },
            "import-ap": {"href": "#", "remarks": "Assessment without formal assessment plan."},
            "results": [{
                "uuid": str(uuid.uuid4()),
                "title": "IM8 Reform Compliance Assessment Results",
                "description": "Databricks platform vs Singapore IM8 Reform security controls.",
                "start": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00"),
                "reviewed-controls": {"control-selections": [{"include-all": {}}]},
                "findings": findings, "observations": observations,
            }],
        }
    }
