"""Contract boundary between Conversation/Voice and Claim/Document/Planning domains.

Follows FE BE contract.md:
- Conversation interprets what the user wants.
- Domain services decide what is allowed and mutate the case via `execute_intent`.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal, Union
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class ActorContext(BaseModel):
    user_id: str = "demo-user"
    display_name: str = "Arjun Kumar"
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


def _try_teammate_executor():
    """Import teammate's domain executor if merged into api/."""
    for module_path in ("api.domain.executor", "api.services.domain", "api.domain_service"):
        try:
            mod = __import__(module_path, fromlist=["execute_intent"])
            fn = getattr(mod, "execute_intent", None)
            if callable(fn):
                return fn
        except ImportError:
            continue
    return None


def _try_teammate_snapshot_getter():
    """Import teammate's snapshot getter if merged into api/."""
    for module_path in ("api.domain.executor", "api.services.domain", "api.domain_service"):
        try:
            mod = __import__(module_path, fromlist=["get_case_snapshot"])
            fn = getattr(mod, "get_case_snapshot", None)
            if callable(fn):
                return fn
        except ImportError:
            continue
    return None


# --- Contract-compliant preview fallback when teammate's domain module is not yet merged ---

DEFAULT_CASE_ID = "11111111-1111-4111-8111-111111111111"
EPF_CLAIM_ID = "22222222-2222-4222-8222-222222222221"
EPS_CLAIM_ID = "22222222-2222-4222-8222-222222222222"
SHARED_ACTION_ID = "33333333-3333-4333-8333-333333333331"
EPF_PREP_ACTION_ID = "33333333-3333-4333-8333-333333333332"
EPS_PREP_ACTION_ID = "33333333-3333-4333-8333-333333333333"
DOC_ISSUE_ID = "44444444-4444-4444-8444-444444444441"

_PREVIEW_STATE: dict[str, dict[str, Any]] = {}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _initial_preview_snapshot(case_id: str) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "is_contract_preview": True,
        "case": {
            "id": case_id,
            "lifecycle_status": "ACTIVE",
            "version": 1,
            "updated_at": _now_iso(),
        },
        "profile": {
            "display_name": "Arjun Kumar",
            "preferred_language": "en",
            "confirmed_facts": {
                "life_event": "retirement",
                "service_years": 28,
                "name_mismatch_reported": True,
            },
        },
        "claims": [
            {
                "id": EPF_CLAIM_ID,
                "entitlement_code": "EPF_SETTLEMENT",
                "title": "EPF Final Settlement (Form 19)",
                "institution": "Employees' Provident Fund Organisation (EPFO)",
                "eligibility_status": "POTENTIALLY_ELIGIBLE",
                "lifecycle_status": "BLOCKED",
                "blockers": [SHARED_ACTION_ID],
                "next_action_ids": [SHARED_ACTION_ID, EPF_PREP_ACTION_ID],
                "official_sources": [
                    {
                        "label": "EPFO Member Claim Portal",
                        "url": "https://unifiedportal-mem.epfindia.gov.in/memberinterface/",
                    }
                ],
            },
            {
                "id": EPS_CLAIM_ID,
                "entitlement_code": "EPS_PENSION",
                "title": "EPS Monthly Pension (Form 10D)",
                "institution": "Employees' Provident Fund Organisation (EPFO)",
                "eligibility_status": "POTENTIALLY_ELIGIBLE",
                "lifecycle_status": "BLOCKED",
                "blockers": [SHARED_ACTION_ID],
                "next_action_ids": [SHARED_ACTION_ID, EPS_PREP_ACTION_ID],
                "official_sources": [
                    {
                        "label": "EPFO Pensioners' Portal",
                        "url": "https://www.epfindia.gov.in/site_en/For_Employees.php",
                    }
                ],
            },
        ],
        "documents": [
            {
                "id": "55555555-5555-4555-8555-555555555551",
                "type": "AADHAAR_CARD",
                "verification_status": "VERIFIED",
                "extracted_field_summaries": [
                    {"field": "full_name", "value": "Arjun Kumar", "confidence": 0.98},
                    {"field": "dob", "value": "1966-05-14", "confidence": 0.96},
                ],
            },
            {
                "id": "55555555-5555-4555-8555-555555555552",
                "type": "EPF_SERVICE_RECORD",
                "verification_status": "DISCREPANCY_DETECTED",
                "extracted_field_summaries": [
                    {"field": "full_name", "value": "Arjun K. Sharma", "confidence": 0.93},
                    {"field": "uan", "value": "100987654321", "confidence": 0.95},
                ],
            },
        ],
        "document_issues": [
            {
                "id": DOC_ISSUE_ID,
                "field": "full_name",
                "severity": "BLOCKING",
                "summary": "Name on Aadhaar ('Arjun Kumar') differs from EPF service record ('Arjun K. Sharma').",
                "affected_claim_ids": [EPF_CLAIM_ID, EPS_CLAIM_ID],
                "resolution_status": "OPEN",
            }
        ],
        "actions": [
            {
                "id": SHARED_ACTION_ID,
                "type": "RESOLVE_NAME_DISCREPANCY",
                "title": "Resolve name mismatch across Aadhaar and EPF record",
                "description": "Upload corrected joint declaration or updated service record to unblock both EPF and EPS claims.",
                "status": "PENDING",
                "priority": 1,
                "prerequisite_action_ids": [],
                "affected_claim_ids": [EPF_CLAIM_ID, EPS_CLAIM_ID],
            },
            {
                "id": EPF_PREP_ACTION_ID,
                "type": "PREPARE_APPLICATION",
                "title": "Prepare EPF Form 19 settlement draft",
                "description": "Generate downloadable application package once name discrepancy is resolved.",
                "status": "BLOCKED",
                "priority": 2,
                "prerequisite_action_ids": [SHARED_ACTION_ID],
                "affected_claim_ids": [EPF_CLAIM_ID],
            },
            {
                "id": EPS_PREP_ACTION_ID,
                "type": "PREPARE_APPLICATION",
                "title": "Prepare EPS Form 10D pension draft",
                "description": "Generate downloadable pension application draft once name discrepancy is resolved.",
                "status": "BLOCKED",
                "priority": 3,
                "prerequisite_action_ids": [SHARED_ACTION_ID],
                "affected_claim_ids": [EPS_CLAIM_ID],
            },
        ],
        "timeline": [
            {
                "id": "66666666-6666-4666-8666-666666666661",
                "claim_id": EPF_CLAIM_ID,
                "event_type": "DISCREPANCY_DETECTED",
                "summary": "Detected name mismatch between Aadhaar and EPF service record.",
                "occurred_at": _now_iso(),
            }
        ],
        "conversation": {
            "id": None,
            "active_claim_id": EPF_CLAIM_ID,
            "next_question": None,
            "pending_confirmation_summary": None,
            "preferred_language": "en",
        },
    }


def get_authoritative_snapshot(case_id: str | UUID | None = None) -> dict[str, Any]:
    cid = str(case_id or DEFAULT_CASE_ID)
    teammate_getter = _try_teammate_snapshot_getter()
    if teammate_getter is not None:
        return teammate_getter(case_id=UUID(cid))

    if cid not in _PREVIEW_STATE:
        _PREVIEW_STATE[cid] = _initial_preview_snapshot(cid)
    return _PREVIEW_STATE[cid]


def execute_intent(
    *,
    actor: ActorContext,
    case_id: UUID,
    command: DomainCommand,
    idempotency_key: UUID,
    expected_case_version: int | None,
) -> DomainResult:
    """Execute a validated DomainCommand via teammate's domain service or preview adapter."""
    teammate_fn = _try_teammate_executor()
    if teammate_fn is not None:
        raw_result = teammate_fn(
            actor=actor,
            case_id=case_id,
            command=command,
            idempotency_key=idempotency_key,
            expected_case_version=expected_case_version,
        )
        if isinstance(raw_result, DomainResult):
            return raw_result
        return DomainResult.model_validate(raw_result)

    # Preview fallback when teammate's domain service is not yet merged.
    cid = str(case_id)
    snapshot = get_authoritative_snapshot(cid)
    current_version = snapshot["case"]["version"]

    if expected_case_version is not None and expected_case_version != current_version:
        return DomainResult(
            outcome="rejected",
            operation=DomainOperation(code="STALE_VERSION", changed_ids=[]),
            snapshot=snapshot,
            response_facts={"expected": expected_case_version, "actual": current_version},
            error=DomainError(
                code="STALE_CASE_VERSION",
                message="The case was updated elsewhere. Please refresh and try again.",
            ),
        )

    def _bump_version() -> None:
        snapshot["case"]["version"] += 1
        snapshot["case"]["updated_at"] = _now_iso()

    def _find_claim(claim_id: str | None, entitlement_code: str | None = None) -> dict[str, Any] | None:
        for c in snapshot["claims"]:
            if claim_id and c["id"] == claim_id:
                return c
            if entitlement_code and entitlement_code.upper() in c["entitlement_code"].upper():
                return c
        return snapshot["claims"][0] if snapshot["claims"] else None

    intent = command.intent

    if intent in ("create_case", "discover_entitlements", "answer_clarification"):
        facts = getattr(command, "facts", {}) or {}
        if intent == "answer_clarification":
            facts = {**facts, command.field: command.value}
        snapshot["profile"]["confirmed_facts"].update(facts)
        if getattr(command, "preferred_language", None):
            snapshot["profile"]["preferred_language"] = command.preferred_language
        _bump_version()
        return DomainResult(
            outcome="applied",
            operation=DomainOperation(code=intent.upper(), changed_ids=[cid]),
            snapshot=snapshot,
            response_facts={
                "claim_count": len(snapshot["claims"]),
                "claim_titles": [c["title"] for c in snapshot["claims"]],
                "confirmed_facts": snapshot["profile"]["confirmed_facts"],
            },
        )

    if intent in ("get_claim_status", "get_blockers", "get_next_actions", "explain_document_issue", "navigate"):
        open_issues = [i for i in snapshot["document_issues"] if i["resolution_status"] == "OPEN"]
        pending_actions = [a for a in snapshot["actions"] if a["status"] != "DONE"]
        return DomainResult(
            outcome="no_change",
            operation=DomainOperation(code=intent.upper(), changed_ids=[]),
            snapshot=snapshot,
            response_facts={
                "claims": [
                    {
                        "id": c["id"],
                        "title": c["title"],
                        "lifecycle_status": c["lifecycle_status"],
                        "eligibility_status": c["eligibility_status"],
                    }
                    for c in snapshot["claims"]
                ],
                "open_issues": [i["summary"] for i in open_issues],
                "pending_actions": [a["title"] for a in pending_actions],
            },
        )

    if intent == "resolve_action":
        changed = []
        for action in snapshot["actions"]:
            if action["id"] == command.action_id:
                action["status"] = "DONE"
                changed.append(action["id"])
        for action in snapshot["actions"]:
            if command.action_id in action.get("prerequisite_action_ids", []) and action["status"] == "BLOCKED":
                action["status"] = "PENDING"
        for issue in snapshot["document_issues"]:
            if issue["resolution_status"] == "OPEN":
                issue["resolution_status"] = "RESOLVED"
        for claim in snapshot["claims"]:
            if command.action_id in claim.get("blockers", []):
                claim["blockers"] = [b for b in claim["blockers"] if b != command.action_id]
                if not claim["blockers"] and claim["lifecycle_status"] == "BLOCKED":
                    claim["lifecycle_status"] = "READY"
                    changed.append(claim["id"])
        snapshot["timeline"].insert(
            0,
            {
                "id": str(uuid4()),
                "claim_id": EPF_CLAIM_ID,
                "event_type": "PREREQUISITE_RESOLVED",
                "summary": "Shared prerequisite resolved; dependent claims updated.",
                "occurred_at": _now_iso(),
            },
        )
        _bump_version()
        return DomainResult(
            outcome="applied",
            operation=DomainOperation(code="RESOLVE_ACTION", changed_ids=changed),
            snapshot=snapshot,
            response_facts={"resolved_action_id": command.action_id, "unblocked_claims": changed},
        )

    if intent == "prepare_application":
        claim = _find_claim(command.claim_id, command.entitlement_code)
        if not claim:
            return DomainResult(
                outcome="rejected",
                operation=DomainOperation(code="PREPARE_APPLICATION", changed_ids=[]),
                snapshot=snapshot,
                error=DomainError(code="INVALID_TRANSITION", message="No matching claim found."),
            )
        if claim["blockers"]:
            return DomainResult(
                outcome="rejected",
                operation=DomainOperation(code="PREPARE_APPLICATION", changed_ids=[]),
                snapshot=snapshot,
                response_facts={"claim_title": claim["title"], "blockers": claim["blockers"]},
                error=DomainError(
                    code="INVALID_TRANSITION",
                    message=f"{claim['title']} still has open blockers that must be resolved first.",
                ),
            )
        claim["lifecycle_status"] = "APPLICATION_PREPARED"
        snapshot["timeline"].insert(
            0,
            {
                "id": str(uuid4()),
                "claim_id": claim["id"],
                "event_type": "APPLICATION_PREPARED",
                "summary": f"Prepared downloadable draft for {claim['title']}.",
                "occurred_at": _now_iso(),
            },
        )
        _bump_version()
        return DomainResult(
            outcome="applied",
            operation=DomainOperation(code="PREPARE_APPLICATION", changed_ids=[claim["id"]]),
            snapshot=snapshot,
            response_facts={"claim_title": claim["title"], "claim_id": claim["id"]},
        )

    if intent == "report_rejection":
        claim = _find_claim(command.claim_id, command.entitlement_code)
        if not claim:
            return DomainResult(
                outcome="rejected",
                operation=DomainOperation(code="REPORT_REJECTION", changed_ids=[]),
                snapshot=snapshot,
                error=DomainError(code="INVALID_TRANSITION", message="No matching claim found."),
            )
        claim["lifecycle_status"] = "REJECTED"
        recovery_action_id = str(uuid4())
        snapshot["actions"].insert(
            0,
            {
                "id": recovery_action_id,
                "type": "REJECTION_RECOVERY",
                "title": f"Address rejection for {claim['title']}: {command.reason}",
                "description": "Simulated institutional rejection recovery step: verify employer/office update and resubmit.",
                "status": "PENDING",
                "priority": 1,
                "prerequisite_action_ids": [],
                "affected_claim_ids": [claim["id"]],
            },
        )
        claim["next_action_ids"].insert(0, recovery_action_id)
        snapshot["timeline"].insert(
            0,
            {
                "id": str(uuid4()),
                "claim_id": claim["id"],
                "event_type": "REJECTION_RECORDED",
                "summary": f"Simulated institutional rejection recorded: {command.reason}",
                "occurred_at": _now_iso(),
            },
        )
        _bump_version()
        return DomainResult(
            outcome="applied",
            operation=DomainOperation(code="REPORT_REJECTION", changed_ids=[claim["id"], recovery_action_id]),
            snapshot=snapshot,
            response_facts={
                "claim_title": claim["title"],
                "reason": command.reason,
                "recovery_action_id": recovery_action_id,
            },
        )

    if intent == "update_claim_status":
        claim = _find_claim(command.claim_id)
        if not claim:
            return DomainResult(
                outcome="rejected",
                operation=DomainOperation(code="UPDATE_CLAIM_STATUS", changed_ids=[]),
                snapshot=snapshot,
                error=DomainError(code="INVALID_TRANSITION", message="No matching claim found."),
            )
        claim["lifecycle_status"] = command.target_status
        snapshot["timeline"].insert(
            0,
            {
                "id": str(uuid4()),
                "claim_id": claim["id"],
                "event_type": "STATUS_UPDATED",
                "summary": command.note or f"Claim status updated to {command.target_status}.",
                "occurred_at": _now_iso(),
            },
        )
        _bump_version()
        return DomainResult(
            outcome="applied",
            operation=DomainOperation(code="UPDATE_CLAIM_STATUS", changed_ids=[claim["id"]]),
            snapshot=snapshot,
            response_facts={"claim_title": claim["title"], "lifecycle_status": command.target_status},
        )

    return DomainResult(
        outcome="no_change",
        operation=DomainOperation(code="NO_OP", changed_ids=[]),
        snapshot=snapshot,
    )
