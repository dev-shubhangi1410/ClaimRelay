"""Contract boundary between Conversation/Voice and Claim/Document/Planning domains.

Follows FE BE contract.md:
- Conversation interprets what the user wants.
- Domain services decide what is allowed and mutate the case via `execute_intent`.
"""

from __future__ import annotations

from typing import Any, Literal, Union
from uuid import UUID

from pydantic import BaseModel, Field


class ActorContext(BaseModel):
    user_id: str | None = None
    display_name: str | None = None
    preferred_language: Literal["en", "hi", "hinglish"] = "en"


# --- Validated, typed DomainCommand union (FE BE contract.md + MVP.md) ---


class CreateCaseCommand(BaseModel):
    intent: Literal["create_case"] = "create_case"
    life_event: str = "retirement"
    facts: dict[str, Any] = Field(default_factory=dict)
    preferred_language: Literal["en", "hi", "hinglish"] = "en"


class AnswerClarificationCommand(BaseModel):
    intent: Literal["answer_clarification"] = "answer_clarification"
    field: str
    value: Any
    facts: dict[str, Any] = Field(default_factory=dict)


class DiscoverEntitlementsCommand(BaseModel):
    intent: Literal["discover_entitlements"] = "discover_entitlements"
    facts: dict[str, Any] = Field(default_factory=dict)


class GetClaimStatusCommand(BaseModel):
    intent: Literal["get_claim_status"] = "get_claim_status"
    claim_id: str | None = None
    entitlement_code: str | None = None


class ExplainDocumentIssueCommand(BaseModel):
    intent: Literal["explain_document_issue"] = "explain_document_issue"
    issue_id: str | None = None
    claim_id: str | None = None


class GetBlockersCommand(BaseModel):
    intent: Literal["get_blockers"] = "get_blockers"
    claim_id: str | None = None


class GetNextActionsCommand(BaseModel):
    intent: Literal["get_next_actions"] = "get_next_actions"
    claim_id: str | None = None


class ResolveActionCommand(BaseModel):
    intent: Literal["resolve_action"] = "resolve_action"
    action_id: str


class PrepareApplicationCommand(BaseModel):
    intent: Literal["prepare_application"] = "prepare_application"
    claim_id: str | None = None
    entitlement_code: str | None = None


class ReportRejectionCommand(BaseModel):
    intent: Literal["report_rejection"] = "report_rejection"
    claim_id: str | None = None
    entitlement_code: str | None = None
    reason: str
    office_note: str | None = None


class UpdateClaimStatusCommand(BaseModel):
    intent: Literal["update_claim_status"] = "update_claim_status"
    claim_id: str | None = None
    target_status: str
    note: str | None = None


class ConfirmActionCommand(BaseModel):
    intent: Literal["confirm_action"] = "confirm_action"
    pending_id: str
    accepted: bool


class NavigateCommand(BaseModel):
    intent: Literal["navigate"] = "navigate"
    target_view: Literal["overview", "claims", "actions", "documents", "timeline", "workspace"]
    claim_id: str | None = None


DomainCommand = Union[
    CreateCaseCommand,
    AnswerClarificationCommand,
    DiscoverEntitlementsCommand,
    GetClaimStatusCommand,
    ExplainDocumentIssueCommand,
    GetBlockersCommand,
    GetNextActionsCommand,
    ResolveActionCommand,
    PrepareApplicationCommand,
    ReportRejectionCommand,
    UpdateClaimStatusCommand,
    ConfirmActionCommand,
    NavigateCommand,
]


class DomainOperation(BaseModel):
    code: str
    changed_ids: list[str] = Field(default_factory=list)


class DomainError(BaseModel):
    code: str
    message: str


class DomainResult(BaseModel):
    outcome: Literal["applied", "no_change", "needs_clarification", "needs_confirmation", "rejected"]
    operation: DomainOperation
    snapshot: dict[str, Any]
    response_facts: dict[str, Any] = Field(default_factory=dict)
    error: DomainError | None = None



def get_authoritative_snapshot(case_id: str | UUID | None = None) -> dict[str, Any]:
    from .claim_adapter import get_snapshot

    return get_snapshot(case_id)


def execute_intent(
    *,
    actor: ActorContext,
    case_id: UUID | None,
    command: DomainCommand,
    idempotency_key: UUID,
    expected_case_version: int | None,
) -> DomainResult:
    from .claim_adapter import dispatch

    return dispatch(
        actor=actor,
        case_id=case_id,
        command=command,
        idempotency_key=idempotency_key,
        expected_case_version=expected_case_version,
    )
