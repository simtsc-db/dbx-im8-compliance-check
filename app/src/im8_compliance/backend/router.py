"""API routes — read-only views joining im8_requirements + im8_evidence."""

from __future__ import annotations

import csv
import io
import json

from fastapi import HTTPException
from fastapi.responses import Response
from sqlmodel import select, text

from .core import Dependencies, create_router
from .models import (
    AssessmentSummaryOut,
    CatalogVersionOut,
    ControlOut,
    GroupSummary,
    IM8Evidence,
    IM8Requirement,
    ProfileCoverage,
    StatusSummary,
    VersionOut,
)

router = create_router()

STATUS_COLORS: dict[str, str] = {
    "Compliant": "#2ecc71",
    "Partially Compliant": "#f39c12",
    "Shared Responsibility": "#3498db",
    "Customer Responsibility": "#9b59b6",
    "Not Applicable": "#95a5a6",
    "Insufficient Information": "#e74c3c",
}

PROFILE_DEFS = [
    ("profile_low_risk_level_0", "Low L0"),
    ("profile_low_risk_level_1", "Low L1"),
    ("profile_low_risk_level_2", "Low L2"),
    ("profile_medium_risk_level_0", "Med L0"),
    ("profile_medium_risk_level_1", "Med L1"),
    ("profile_medium_risk_level_2", "Med L2"),
]


def _first_url(ev: IM8Evidence | None) -> str:
    if not ev or not ev.evidence_urls:
        return ""
    try:
        urls = json.loads(ev.evidence_urls)
        return urls[0] if urls else ""
    except (json.JSONDecodeError, IndexError):
        return ev.evidence_urls if ev.evidence_urls != "[]" else ""


def _resolve_version(session, catalog_version: str | None) -> str:
    if catalog_version:
        if not session.exec(
            select(IM8Requirement.catalog_version)
            .where(IM8Requirement.catalog_version == catalog_version)
            .limit(1)
        ).first():
            raise HTTPException(404, f"Catalog version '{catalog_version}' not found")
        return catalog_version
    latest = session.exec(
        select(IM8Requirement.catalog_version)
        .distinct()
        .order_by(IM8Requirement.catalog_version.desc())  # type: ignore[union-attr]
    ).first()
    if not latest:
        raise HTTPException(404, "No requirements data found. Run the parser notebook first.")
    return latest


def _build_controls(
    session, cv: str, *, group_id: str | None = None, status: str | None = None, search: str | None = None,
) -> list[ControlOut]:
    stmt = select(IM8Requirement).where(IM8Requirement.catalog_version == cv)
    if group_id:
        stmt = stmt.where(IM8Requirement.group_id == group_id)
    reqs = session.exec(stmt).all()

    ev_lookup: dict[tuple[str, str], IM8Evidence] = {
        (ev.requirement_id, ev.cloud): ev
        for ev in session.exec(select(IM8Evidence).where(IM8Evidence.catalog_version == cv)).all()
    }

    controls: list[ControlOut] = []
    for req in reqs:
        ev_aws = ev_lookup.get((req.id, "aws"))
        ev_azure = ev_lookup.get((req.id, "azure"))
        ev_gcp = ev_lookup.get((req.id, "gcp"))
        primary = ev_aws or ev_azure or ev_gcp

        ctrl = ControlOut(
            catalog_version=req.catalog_version,
            control_id=req.id,
            control_title=req.title,
            group_id=req.group_id or "",
            group_title=req.group_title or "",
            statement=req.statement,
            recommendations=req.recommendations,
            risk_rationale=req.risk_rationale,
            references=req.references,
            ssp_profile_level=req.ssp_profile_level,
            published=req.published,
            last_modified=req.last_modified,
            profile_low_risk_level_0=req.profile_low_risk_level_0,
            profile_low_risk_level_1=req.profile_low_risk_level_1,
            profile_low_risk_level_2=req.profile_low_risk_level_2,
            profile_medium_risk_level_0=req.profile_medium_risk_level_0,
            profile_medium_risk_level_1=req.profile_medium_risk_level_1,
            profile_medium_risk_level_2=req.profile_medium_risk_level_2,
            compliance_status=primary.compliance_status if primary and primary.compliance_status else "Insufficient Information",
            databricks_capability=primary.databricks_capability if primary else "",
            evidence_url_aws=_first_url(ev_aws),
            evidence_url_azure=_first_url(ev_azure),
            evidence_url_gcp=_first_url(ev_gcp),
            cloud_note_aws=ev_aws.cloud_notes if ev_aws else "",
            cloud_note_azure=ev_azure.cloud_notes if ev_azure else "",
            cloud_note_gcp=ev_gcp.cloud_notes if ev_gcp else "",
            assessed_at=primary.assessed_at if primary else None,
            assessed_by=primary.assessed_by if primary else None,
        )

        if status and ctrl.compliance_status != status:
            continue
        if search:
            s = search.lower()
            if not any(s in getattr(ctrl, f).lower() for f in ("control_id", "control_title", "statement", "databricks_capability")):
                continue

        controls.append(ctrl)
    return controls


# --- Routes ---

@router.get("/version", response_model=VersionOut, operation_id="version")
async def version():
    return VersionOut.from_metadata()


@router.get("/catalog-versions", response_model=list[CatalogVersionOut], operation_id="listCatalogVersions")
def list_catalog_versions(session: Dependencies.Session):
    rows = session.exec(text(
        "SELECT catalog_version, MAX(catalog_last_modified), COUNT(*) "
        "FROM im8_requirements GROUP BY catalog_version ORDER BY catalog_version DESC"
    )).all()
    return [CatalogVersionOut(catalog_version=r[0], catalog_last_modified=r[1], control_count=r[2]) for r in rows]


@router.get("/assessment/summary", response_model=AssessmentSummaryOut, operation_id="getAssessmentSummary")
def get_summary(session: Dependencies.Session, catalog_version: str | None = None):
    cv = _resolve_version(session, catalog_version)
    controls = _build_controls(session, cv)

    status_counts: dict[str, int] = {}
    for c in controls:
        status_counts[c.compliance_status] = status_counts.get(c.compliance_status, 0) + 1
    by_status = [StatusSummary(status=s, count=status_counts.get(s, 0), color=c) for s, c in STATUS_COLORS.items()]

    groups: dict[str, dict] = {}
    for c in controls:
        g = groups.setdefault(c.group_id, dict(
            group_id=c.group_id, group_title=c.group_title, total=0,
            compliant=0, partially_compliant=0, shared_responsibility=0,
            customer_responsibility=0, not_applicable=0, insufficient_information=0,
        ))
        g["total"] += 1
        field = c.compliance_status.lower().replace(" ", "_")
        if field in g:
            g[field] += 1

    by_profile = []
    for attr, label in PROFILE_DEFS:
        subset = [c for c in controls if getattr(c, attr)]
        total = len(subset)
        comp = sum(1 for c in subset if c.compliance_status == "Compliant")
        partial = sum(1 for c in subset if c.compliance_status in ("Partially Compliant", "Shared Responsibility"))
        by_profile.append(ProfileCoverage(profile=attr, label=label, total=total, compliant=comp, partial_or_shared=partial, other=total - comp - partial))

    return AssessmentSummaryOut(
        total_controls=len(controls), catalog_version=cv,
        by_status=by_status, by_group=[GroupSummary(**g) for g in groups.values()], by_profile=by_profile,
    )


@router.get("/assessment/controls", response_model=list[ControlOut], operation_id="listControls")
def list_controls(session: Dependencies.Session, catalog_version: str | None = None, group_id: str | None = None, status: str | None = None, search: str | None = None):
    return _build_controls(session, _resolve_version(session, catalog_version), group_id=group_id, status=status, search=search)


@router.get("/assessment/export/csv", operation_id="exportCsv")
def export_csv(session: Dependencies.Session, catalog_version: str | None = None):
    cv = _resolve_version(session, catalog_version)
    controls = _build_controls(session, cv)
    buf = io.StringIO()
    fields = [f for f in ControlOut.model_fields if f != "catalog_version"]
    writer = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for c in controls:
        writer.writerow(c.model_dump(exclude={"catalog_version"}))
    return Response(content=buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename=im8_compliance_{cv}.csv"})
