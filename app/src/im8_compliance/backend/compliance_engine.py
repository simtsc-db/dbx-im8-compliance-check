"""
OSCAL Assessment Results export utility.

The hardcoded compliance mapping has been removed — compliance data now comes
from the im8_evidence table, populated by the evidence agent notebook.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone


STATUS_COLORS: dict[str, str] = {
    "Compliant": "#2ecc71",
    "Partially Compliant": "#f39c12",
    "Shared Responsibility": "#3498db",
    "Customer Responsibility": "#9b59b6",
    "Not Applicable": "#95a5a6",
    "Insufficient Information": "#e74c3c",
}


def to_oscal_assessment_results(controls: list[dict]) -> dict:
    """Generate OSCAL Assessment Results JSON from a list of control dicts."""
    status_map = {
        "Compliant": "satisfied",
        "Partially Compliant": "other",
        "Shared Responsibility": "other",
        "Customer Responsibility": "not-satisfied",
        "Not Applicable": "other",
        "Insufficient Information": "other",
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
        if r.get("evidence_url_aws"):
            observation["relevant-evidence"] = [{"href": r["evidence_url_aws"], "description": "Databricks documentation"}]
        observations.append(observation)
        finding = dict(
            uuid=finding_uuid,
            title=f"{r['control_id']}: {r['control_title']}",
            description=f"IM8 Control: {r.get('statement', '')}",
            target=dict(
                type="objective-id",
                **{"target-id": r["control_id"]},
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
                "version": "1.0.0",
                "oscal-version": "1.1.2",
            },
            "import-ap": {"href": "#", "remarks": "Assessment without formal assessment plan."},
            "results": [{
                "uuid": str(uuid.uuid4()),
                "title": "IM8 Reform Compliance Assessment Results",
                "description": "Databricks platform vs Singapore IM8 Reform security controls.",
                "start": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00"),
                "reviewed-controls": {"control-selections": [{"include-all": {}}]},
                "findings": findings,
                "observations": observations,
            }],
        }
    }
