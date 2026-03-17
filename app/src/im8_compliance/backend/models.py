from __future__ import annotations

from datetime import date, datetime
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
# Database models (SQLModel) — read-only, populated by notebook pipelines
# ---------------------------------------------------------------------------

class IM8Requirement(SQLModel, table=True):
    __tablename__ = "im8_requirements"

    catalog_version: str = Field(primary_key=True)
    id: str = Field(primary_key=True)
    title: str
    statement: str = ""
    recommendations: str = ""
    risk_rationale: str = ""
    references: str = ""
    ssp_profile_level: str = ""
    last_modified: date | None = None
    catalog_last_modified: datetime | None = None
    group_id: str | None = None
    group_title: str | None = None
    published: date | None = None
    profile_low_risk_level_0: bool = False
    profile_low_risk_level_1: bool = False
    profile_low_risk_level_2: bool = False
    profile_medium_risk_level_0: bool = False
    profile_medium_risk_level_1: bool = False
    profile_medium_risk_level_2: bool = False
    ingested_at: datetime | None = None


class IM8Evidence(SQLModel, table=True):
    __tablename__ = "im8_evidence"

    requirement_id: str = Field(primary_key=True)
    cloud: str = Field(primary_key=True)
    catalog_version: str = Field(primary_key=True)
    compliance_status: str | None = None
    databricks_capability: str = ""
    evidence_urls: str = "[]"
    cloud_notes: str = ""
    assessed_by: str | None = None
    assessed_at: datetime | None = None


# ---------------------------------------------------------------------------
# API output models
# ---------------------------------------------------------------------------

class VersionOut(BaseModel):
    version: str

    @classmethod
    def from_metadata(cls):
        return cls(version=__version__)


class CatalogVersionOut(BaseModel):
    catalog_version: str
    catalog_last_modified: datetime | None
    control_count: int


class ControlOut(BaseModel):
    catalog_version: str
    control_id: str
    control_title: str
    group_id: str
    group_title: str
    statement: str
    recommendations: str
    risk_rationale: str
    references: str
    ssp_profile_level: str
    published: date | None
    last_modified: date | None
    profile_low_risk_level_0: bool
    profile_low_risk_level_1: bool
    profile_low_risk_level_2: bool
    profile_medium_risk_level_0: bool
    profile_medium_risk_level_1: bool
    profile_medium_risk_level_2: bool
    # Evidence (joined from im8_evidence, per cloud)
    compliance_status: str
    databricks_capability: str
    evidence_url_aws: str
    evidence_url_azure: str
    evidence_url_gcp: str
    cloud_note_aws: str
    cloud_note_azure: str
    cloud_note_gcp: str
    assessed_at: datetime | None
    assessed_by: str | None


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
    catalog_version: str
    by_status: list[StatusSummary]
    by_group: list[GroupSummary]
    by_profile: list[ProfileCoverage]
