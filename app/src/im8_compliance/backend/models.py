from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel
from sqlmodel import Field, SQLModel

from .. import __version__


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class ComplianceStatus(str, Enum):
    COMPLIANT = "Compliant"
    PARTIALLY_COMPLIANT = "Partially Compliant"
    SHARED_RESPONSIBILITY = "Shared Responsibility"
    CUSTOMER_RESPONSIBILITY = "Customer Responsibility"
    NOT_APPLICABLE = "Not Applicable"
    INSUFFICIENT_INFORMATION = "Insufficient Information"


# ---------------------------------------------------------------------------
# Database models (SQLModel)
# ---------------------------------------------------------------------------

class AssessmentVersion(SQLModel, table=True):
    __tablename__ = "assessment_versions"

    id: int | None = Field(default=None, primary_key=True)
    version_label: str = Field(index=True)
    description: str = ""
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    is_current: bool = Field(default=True)


class AssessmentControl(SQLModel, table=True):
    __tablename__ = "assessment_controls"

    id: int | None = Field(default=None, primary_key=True)
    version_id: int = Field(foreign_key="assessment_versions.id", index=True)
    control_id: str = Field(index=True)
    control_title: str
    group_id: str = Field(index=True)
    group_title: str
    statement: str = ""
    guidance: str = ""
    risk_statement: str = ""
    published: str = ""
    last_modified_date: str = ""
    references: str = ""
    compliance_status: str
    databricks_capability: str = ""
    evidence_url: str = ""
    evidence_url_aws: str = ""
    evidence_url_azure: str = ""
    evidence_url_gcp: str = ""
    cloud_note_aws: str = ""
    cloud_note_azure: str = ""
    cloud_note_gcp: str = ""
    notes: str = ""
    profile_low_risk_level_0: bool = False
    profile_low_risk_level_1: bool = False
    profile_low_risk_level_2: bool = False
    profile_medium_risk_level_0: bool = False
    profile_medium_risk_level_1: bool = False
    profile_medium_risk_level_2: bool = False


# ---------------------------------------------------------------------------
# API output models
# ---------------------------------------------------------------------------

class VersionOut(BaseModel):
    version: str

    @classmethod
    def from_metadata(cls):
        return cls(version=__version__)


class AssessmentVersionOut(BaseModel):
    id: int
    version_label: str
    description: str
    created_at: datetime
    is_current: bool


class AssessmentControlOut(BaseModel):
    id: int
    version_id: int
    control_id: str
    control_title: str
    group_id: str
    group_title: str
    statement: str
    guidance: str
    risk_statement: str
    published: str
    last_modified_date: str
    references: str
    compliance_status: str
    databricks_capability: str
    evidence_url: str
    evidence_url_aws: str
    evidence_url_azure: str
    evidence_url_gcp: str
    cloud_note_aws: str
    cloud_note_azure: str
    cloud_note_gcp: str
    notes: str
    profile_low_risk_level_0: bool
    profile_low_risk_level_1: bool
    profile_low_risk_level_2: bool
    profile_medium_risk_level_0: bool
    profile_medium_risk_level_1: bool
    profile_medium_risk_level_2: bool


class StatusSummary(BaseModel):
    status: str
    count: int
    color: str


class GroupSummary(BaseModel):
    group_id: str
    group_title: str
    total: int
    compliant: int
    partially_compliant: int
    shared_responsibility: int
    customer_responsibility: int
    not_applicable: int
    insufficient_information: int


class ProfileCoverage(BaseModel):
    profile: str
    label: str
    total: int
    compliant: int
    partial_or_shared: int
    other: int


class AssessmentSummaryOut(BaseModel):
    total_controls: int
    by_status: list[StatusSummary]
    by_group: list[GroupSummary]
    by_profile: list[ProfileCoverage]


class ControlUpdateIn(BaseModel):
    compliance_status: str | None = None
    databricks_capability: str | None = None
    evidence_url: str | None = None
    notes: str | None = None
