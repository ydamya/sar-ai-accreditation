from __future__ import annotations
from enum import Enum
from pydantic import BaseModel, Field
from typing import Any


class WorkflowState(str, Enum):
    DRAFT = "draft"
    UNDER_REVIEW = "under_review"
    APPROVED = "approved"
    REJECTED = "rejected"


# ---------- Reference data ----------

class Institution(BaseModel):
    """One Bulgarian HEI as listed in the NACID ВУ registry."""
    id_vu: int | None = None
    id_vu_par: int | None = None
    name: str
    abbreviation: str = ""


class QIndicator(BaseModel):
    code: str                      # e.g. "Q1.1.1"
    description: str
    weight: float | None = None
    norm_weight: float | None = None


class Criterion(BaseModel):
    criterion: str                 # e.g. "1.1", "5.2"
    description: str
    coefficient: float | None = None
    q_indicators: list[QIndicator] = Field(default_factory=list)
    n_indicator_codes: list[str] = Field(default_factory=list)


class Standard(BaseModel):
    standard: str                  # e.g. "1" .. "10"
    title: str
    title_bg: str | None = None
    title_en: str | None = None
    criteria: list[Criterion] = Field(default_factory=list)


class NIndicator(BaseModel):
    indicator: str                 # e.g. "N5.1.1"
    standard: str
    criterion: str
    description: str
    unit: str = ""
    source: str = "erp"
    weight: float | None = None
    norm_weight: float | None = None


# ---------- Per-run dataset (user uploads) ----------

class ProjectDataset(BaseModel):
    primary_data: list[dict[str, Any]] | None = None
    standards: list[dict[str, Any]] | None = None
    q_scores: dict[str, dict[str, Any]] | None = None   # code → {score, justification}
    evidence_text: str | None = None
    time_series: dict[str, Any] | None = None
    employment_outcomes: dict[str, Any] | None = None


class ProjectConfig(BaseModel):
    programme_name: str = Field(default="Съвременни философски учения")
    institution: str = Field(default="ИФС-БАН", description="Institution name (will be resolved against NACID registry if possible)")
    institution_id_vu: int | None = Field(default=None, description="NACID idВУ; preferred over institution name when set")
    field_code: str = Field(default="2.3 Philosophy")
    period: str = Field(default="2018–2023")
    dataset: ProjectDataset | None = None
    template_path: str | None = Field(default=None, description="Path to an approved DOCX template")
    xlsx_template_path: str | None = Field(default=None, description="Path to the official Form-DP-10 XLSX template")
    language: str = Field(default="en", description="Report output language: 'en' or 'bg'")
    model: str | None = Field(default=None, description="Ollama generation model for this run; None ⇒ server default OLLAMA_MODEL")


class ProjectCreate(ProjectConfig):
    pass


# ---------- Output payload ----------

class Citation(BaseModel):
    id: str
    standard: str
    criterion: str | None = None
    q_code: str | None = None
    source_type: str
    source_label: str
    excerpt: str
    url: str | None = None


class ActionItem(BaseModel):
    id: str
    standard: str
    criterion: str | None = None
    q_code: str | None = None
    issue: str
    action: str
    owner: str
    deadline: str
    kpi: str
    priority: str


class ValidationIssue(BaseModel):
    severity: str
    indicator: str | None = None
    message: str


class RunResponse(BaseModel):
    run_id: str
    project_id: int
    generated_at: str
    steps: list[dict[str, Any]]
    metrics: dict[str, Any]
    rows: list[dict[str, Any]]
    sections: list[dict[str, Any]]
    swot: dict[str, list[str]]
    report_url: str
    xlsx_url: str | None = None
    evidence_index: list[dict[str, Any]]
    implementation_mode: str = "full local system"
    citations: list[dict[str, Any]] = Field(default_factory=list)
    action_plan: list[dict[str, Any]] = Field(default_factory=list)
    validation_issues: list[dict[str, Any]] = Field(default_factory=list)
    time_series: dict[str, Any] = Field(default_factory=dict)
    employment_outcomes: dict[str, Any] = Field(default_factory=dict)
    workflow_state: str = WorkflowState.DRAFT.value
    language: str = "en"
    schema_version: int = 3
    score_suggestions: dict[str, dict[str, Any]] = Field(default_factory=dict)
    insights: list[dict[str, Any]] = Field(default_factory=list)


class WorkflowTransition(BaseModel):
    new_state: WorkflowState
    actor: str = Field(default="system")
    comment: str | None = None
