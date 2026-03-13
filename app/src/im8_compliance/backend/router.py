"""API routes for IM8 Compliance Assessment."""

from __future__ import annotations

import csv
import io
import json
import os
from datetime import datetime, timezone

from fastapi import HTTPException
from fastapi.responses import Response
from sqlmodel import select

from .compliance_engine import (
    STATUS_COLORS,
    build_assessment_rows,
    clone_or_pull_repo,
    to_oscal_assessment_results,
)
from .core import Dependencies, create_router
from .models import (
    AssessmentControl,
    AssessmentControlOut,
    AssessmentSummaryOut,
    AssessmentVersion,
    AssessmentVersionOut,
    ControlUpdateIn,
    GroupSummary,
    ProfileCoverage,
    StatusSummary,
    VersionOut,
)

router = create_router()


# ---------------------------------------------------------------------------
# Seed / refresh assessment data
# ---------------------------------------------------------------------------

def _seed_assessment(session, version_label: str = "v1.0.0", description: str = "Initial assessment") -> AssessmentVersion:
    """Parse OSCAL, apply compliance mapping, store in Lakebase."""
    repo = clone_or_pull_repo()
    catalog_path = os.path.join(repo, "catalogs", "im8-reform.json")
    profiles_dir = os.path.join(repo, "profiles")
    rows = build_assessment_rows(catalog_path, profiles_dir)

    # Mark existing versions as not current
    existing = session.exec(select(AssessmentVersion).where(AssessmentVersion.is_current == True)).all()
    for v in existing:
        v.is_current = False
        session.add(v)

    version = AssessmentVersion(
        version_label=version_label,
        description=description,
        is_current=True,
    )
    session.add(version)
    session.flush()

    for r in rows:
        ctrl = AssessmentControl(
            version_id=version.id,
            control_id=r["control_id"],
            control_title=r["control_title"],
            group_id=r["group_id"],
            group_title=r["group_title"],
            statement=r["statement"],
            guidance=r["guidance"],
            risk_statement=r["risk_statement"],
            compliance_status=r["compliance_status"],
            databricks_capability=r["databricks_capability"],
            evidence_url=r["evidence_url"],
            evidence_url_aws=r["evidence_url_aws"],
            evidence_url_azure=r["evidence_url_azure"],
            evidence_url_gcp=r["evidence_url_gcp"],
            cloud_note_aws=r["cloud_note_aws"],
            cloud_note_azure=r["cloud_note_azure"],
            cloud_note_gcp=r["cloud_note_gcp"],
            published=r.get("published", ""),
            last_modified_date=r.get("last_modified_date", ""),
            references=r.get("references", "[]"),
            profile_low_risk_level_0=r["profile_low_risk_level_0"],
            profile_low_risk_level_1=r["profile_low_risk_level_1"],
            profile_low_risk_level_2=r["profile_low_risk_level_2"],
            profile_medium_risk_level_0=r["profile_medium_risk_level_0"],
            profile_medium_risk_level_1=r["profile_medium_risk_level_1"],
            profile_medium_risk_level_2=r["profile_medium_risk_level_2"],
        )
        session.add(ctrl)

    session.commit()
    session.refresh(version)
    return version


def _get_current_version(session) -> AssessmentVersion | None:
    return session.exec(
        select(AssessmentVersion).where(AssessmentVersion.is_current == True)
    ).first()


def _get_version(session, version_id: int | None) -> AssessmentVersion:
    """Get a specific version by ID, or the current version if None."""
    if version_id is not None:
        ver = session.get(AssessmentVersion, version_id)
        if ver is None:
            raise HTTPException(status_code=404, detail=f"Version {version_id} not found")
        return ver
    ver = _get_current_version(session)
    if ver is None:
        ver = _seed_assessment(session)
    return ver


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("/version", response_model=VersionOut, operation_id="version")
async def version():
    return VersionOut.from_metadata()


@router.get(
    "/assessment/summary",
    response_model=AssessmentSummaryOut,
    operation_id="getAssessmentSummary",
)
def get_summary(session: Dependencies.Session, version_id: int | None = None):
    ver = _get_version(session, version_id)
    controls = session.exec(
        select(AssessmentControl).where(AssessmentControl.version_id == ver.id)
    ).all()

    # By status
    status_counts: dict[str, int] = {}
    for c in controls:
        status_counts[c.compliance_status] = status_counts.get(c.compliance_status, 0) + 1
    by_status = [
        StatusSummary(status=s, count=status_counts.get(s, 0), color=STATUS_COLORS.get(s, "#bdc3c7"))
        for s in STATUS_COLORS
    ]

    # By group
    groups: dict[str, dict] = {}
    for c in controls:
        key = c.group_id
        if key not in groups:
            groups[key] = dict(group_id=c.group_id, group_title=c.group_title, total=0,
                               compliant=0, partially_compliant=0, shared_responsibility=0,
                               customer_responsibility=0, not_applicable=0, insufficient_information=0)
        groups[key]["total"] += 1
        field = c.compliance_status.lower().replace(" ", "_")
        if field in groups[key]:
            groups[key][field] += 1
    by_group = [GroupSummary(**g) for g in groups.values()]

    # By profile
    profile_defs = [
        ("profile_low_risk_level_0", "Low L0"),
        ("profile_low_risk_level_1", "Low L1"),
        ("profile_low_risk_level_2", "Low L2"),
        ("profile_medium_risk_level_0", "Med L0"),
        ("profile_medium_risk_level_1", "Med L1"),
        ("profile_medium_risk_level_2", "Med L2"),
    ]
    by_profile = []
    for attr, label in profile_defs:
        subset = [c for c in controls if getattr(c, attr)]
        total = len(subset)
        compliant = sum(1 for c in subset if c.compliance_status == "Compliant")
        partial = sum(1 for c in subset if c.compliance_status in ("Partially Compliant", "Shared Responsibility"))
        by_profile.append(ProfileCoverage(
            profile=attr, label=label, total=total, compliant=compliant,
            partial_or_shared=partial, other=total - compliant - partial,
        ))

    return AssessmentSummaryOut(
        total_controls=len(controls), by_status=by_status,
        by_group=by_group, by_profile=by_profile,
    )


@router.get(
    "/assessment/controls",
    response_model=list[AssessmentControlOut],
    operation_id="listControls",
)
def list_controls(
    session: Dependencies.Session,
    version_id: int | None = None,
    group_id: str | None = None,
    status: str | None = None,
    search: str | None = None,
):
    ver = _get_version(session, version_id)
    stmt = select(AssessmentControl).where(AssessmentControl.version_id == ver.id)
    if group_id:
        stmt = stmt.where(AssessmentControl.group_id == group_id)
    if status:
        stmt = stmt.where(AssessmentControl.compliance_status == status)
    controls = session.exec(stmt).all()
    if search:
        s = search.lower()
        controls = [c for c in controls
                    if s in c.control_id.lower()
                    or s in c.control_title.lower()
                    or s in c.statement.lower()
                    or s in c.databricks_capability.lower()]
    return controls


@router.put(
    "/assessment/controls/{control_id}",
    response_model=AssessmentControlOut,
    operation_id="updateControl",
)
def update_control(
    control_id: str,
    update: ControlUpdateIn,
    session: Dependencies.Session,
):
    ver = _get_version(session, None)
    ctrl = session.exec(
        select(AssessmentControl)
        .where(AssessmentControl.version_id == ver.id)
        .where(AssessmentControl.control_id == control_id)
    ).first()
    if ctrl is None:
        raise HTTPException(status_code=404, detail=f"Control {control_id} not found")
    if update.compliance_status is not None:
        ctrl.compliance_status = update.compliance_status
    if update.databricks_capability is not None:
        ctrl.databricks_capability = update.databricks_capability
    if update.evidence_url is not None:
        ctrl.evidence_url = update.evidence_url
    if update.notes is not None:
        ctrl.notes = update.notes
    session.add(ctrl)
    session.commit()
    session.refresh(ctrl)
    return ctrl


# ---------------------------------------------------------------------------
# Versions
# ---------------------------------------------------------------------------

@router.get(
    "/assessment/versions",
    response_model=list[AssessmentVersionOut],
    operation_id="listVersions",
)
def list_versions(session: Dependencies.Session):
    # Ensure at least one version exists
    _get_version(session, None)
    return session.exec(
        select(AssessmentVersion).order_by(AssessmentVersion.created_at.desc())
    ).all()


@router.post(
    "/assessment/versions/{version_id}/set-current",
    response_model=AssessmentVersionOut,
    operation_id="setCurrentVersion",
)
def set_current_version(version_id: int, session: Dependencies.Session):
    target = session.get(AssessmentVersion, version_id)
    if target is None:
        raise HTTPException(status_code=404, detail=f"Version {version_id} not found")
    # Unset all current
    existing = session.exec(select(AssessmentVersion).where(AssessmentVersion.is_current == True)).all()
    for v in existing:
        v.is_current = False
        session.add(v)
    target.is_current = True
    session.add(target)
    session.commit()
    session.refresh(target)
    return target


@router.post(
    "/assessment/versions/refresh",
    response_model=AssessmentVersionOut,
    operation_id="refreshAssessment",
)
def refresh_assessment(session: Dependencies.Session):
    existing = _get_current_version(session)
    next_num = 1
    if existing:
        try:
            parts = existing.version_label.replace("v", "").split(".")
            next_num = int(parts[0]) + 1
        except (ValueError, IndexError):
            next_num = 2
    ver = _seed_assessment(session, f"v{next_num}.0.0", "Refreshed from latest OSCAL catalog")
    return ver


# ---------------------------------------------------------------------------
# Exports
# ---------------------------------------------------------------------------

@router.get("/assessment/export/csv", operation_id="exportCsv")
def export_csv(session: Dependencies.Session, version_id: int | None = None):
    ver = _get_version(session, version_id)
    controls = session.exec(
        select(AssessmentControl).where(AssessmentControl.version_id == ver.id)
    ).all()

    buf = io.StringIO()
    fieldnames = [
        "control_id", "control_title", "group_id", "group_title",
        "compliance_status", "statement", "guidance", "risk_statement",
        "databricks_capability", "evidence_url", "notes",
        "profile_low_risk_level_0", "profile_low_risk_level_1", "profile_low_risk_level_2",
        "profile_medium_risk_level_0", "profile_medium_risk_level_1", "profile_medium_risk_level_2",
    ]
    writer = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    for c in controls:
        writer.writerow({f: getattr(c, f) for f in fieldnames})

    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=im8_compliance_{ver.version_label}.csv"},
    )


@router.get("/assessment/export/oscal", operation_id="exportOscal")
def export_oscal(session: Dependencies.Session, version_id: int | None = None):
    ver = _get_version(session, version_id)
    controls = session.exec(
        select(AssessmentControl).where(AssessmentControl.version_id == ver.id)
    ).all()
    rows = [
        dict(
            control_id=c.control_id, control_title=c.control_title,
            compliance_status=c.compliance_status,
            databricks_capability=c.databricks_capability,
            evidence_url=c.evidence_url, statement=c.statement,
        )
        for c in controls
    ]
    ar = to_oscal_assessment_results(rows)
    return Response(
        content=json.dumps(ar, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": f"attachment; filename=im8_assessment_{ver.version_label}.json"},
    )
