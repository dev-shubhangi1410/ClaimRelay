import hashlib
import json
from dataclasses import asdict, is_dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from .contracts import (
    ActorContext,
    DiscoverEntitlements,
    DomainCommand,
    DomainResult,
    ExplainDocumentIssue,
    GetBlockers,
    GetClaimStatus,
    GetNextActions,
    PrepareApplication,
    ReportRejection,
    ResolveAction,
    UpdateClaimStatus,
    UpdateConfirmedFacts,
)
from .eligibility import EPF_FORM_19, EPS_SCHEME, evaluate_entitlement
from .models import Action, ApplicationDraft, Case, Claim, Document, DocumentIssue, DomainOperation, TimelineEvent
from .planning import ordered_action_graph, recompute_case
from .snapshots import case_snapshot


ALLOWED_TRANSITIONS = {
    Claim.Status.DISCOVERED: {Claim.Status.BLOCKED, Claim.Status.READY, Claim.Status.INELIGIBLE, Claim.Status.WITHDRAWN, Claim.Status.REJECTED},
    Claim.Status.BLOCKED: {Claim.Status.READY, Claim.Status.INELIGIBLE, Claim.Status.WITHDRAWN, Claim.Status.REJECTED},
    Claim.Status.READY: {Claim.Status.BLOCKED, Claim.Status.APPLICATION_PREPARED, Claim.Status.SUBMITTED, Claim.Status.REJECTED, Claim.Status.WITHDRAWN},
    Claim.Status.APPLICATION_PREPARED: {Claim.Status.READY, Claim.Status.SUBMITTED, Claim.Status.REJECTED, Claim.Status.WITHDRAWN},
    Claim.Status.SUBMITTED: {Claim.Status.UNDER_REVIEW, Claim.Status.RESOLVED, Claim.Status.REJECTED},
    Claim.Status.UNDER_REVIEW: {Claim.Status.RESOLVED, Claim.Status.REJECTED},
    Claim.Status.REJECTED: {Claim.Status.BLOCKED, Claim.Status.WITHDRAWN},
    Claim.Status.INELIGIBLE: {Claim.Status.DISCOVERED, Claim.Status.WITHDRAWN},
    Claim.Status.RESOLVED: set(),
    Claim.Status.WITHDRAWN: set(),
}


def _canonical(value: Any):
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if is_dataclass(value):
        return _canonical(asdict(value))
    if isinstance(value, dict):
        return {str(key): _canonical(item) for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))}
    if isinstance(value, (list, tuple)):
        return [_canonical(item) for item in value]
    return value


def _command_hash(command: DomainCommand) -> str:
    payload = json.dumps(_canonical(command), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _result_from_payload(payload: dict) -> DomainResult:
    return DomainResult(
        outcome=payload["outcome"],
        operation=payload["operation"],
        snapshot=payload["snapshot"],
        response_facts=payload.get("response_facts", {}),
        error=payload.get("error"),
    )


def _failure(case: Case, code: str, message: str, outcome: str = "rejected") -> DomainResult:
    return DomainResult(
        outcome=outcome,
        operation={"code": "no_operation", "changed_record_ids": []},
        snapshot=case_snapshot(case),
        response_facts={},
        error={"code": code, "message": message},
    )


def _get_claim(case: Case, claim_id: UUID) -> Claim | None:
    return case.claims.filter(pk=claim_id).first()


def _get_or_create_claim(case: Case, code: str, title: str, sources: list[dict]) -> tuple[Claim, bool]:
    return Claim.objects.get_or_create(
        case=case,
        entitlement_code=code,
        defaults={
            "display_title": title,
            "official_sources": sources,
            "eligibility_status": Claim.Eligibility.NEEDS_INFO,
            "lifecycle_status": Claim.Status.DISCOVERED,
        },
    )


def _validate_confirmed_facts(raw: dict) -> dict:
    if not isinstance(raw, dict) or not raw:
        raise ValueError("INVALID_FACTS:Provide one or more confirmed facts.")
    allowed = {
        "full_name",
        "age_years",
        "eligible_service_years",
        "eps_eligible_service_years",
        "retirement_date",
        "retirement_reason",
        "left_service",
    }
    if set(raw) - allowed:
        raise ValueError("INVALID_FACTS:One or more fact fields are not supported.")
    validated = {}
    for key, value in raw.items():
        if key == "full_name":
            if not isinstance(value, str) or not value.strip() or len(value.strip()) > 160:
                raise ValueError("INVALID_FACTS:Confirm a valid full name.")
            validated[key] = value.strip()
        elif key in {"age_years", "eligible_service_years", "eps_eligible_service_years"}:
            if isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > 100:
                raise ValueError("INVALID_FACTS:Age and service facts must be whole numbers from 0 to 100.")
            validated[key] = value
        elif key == "retirement_date":
            if not isinstance(value, str):
                raise ValueError("INVALID_FACTS:Use an ISO retirement date.")
            try:
                validated[key] = datetime.fromisoformat(value).date().isoformat()
            except ValueError as exc:
                raise ValueError("INVALID_FACTS:Use an ISO retirement date.") from exc
        elif key == "retirement_reason":
            if value not in {"superannuation", "voluntary_retirement", "permanent_total_disability", "other"}:
                raise ValueError("INVALID_FACTS:Choose a supported retirement reason.")
            validated[key] = value
        elif key == "left_service":
            if not isinstance(value, bool):
                raise ValueError("INVALID_FACTS:Confirm whether covered employment has ended.")
            validated[key] = value
    return validated


def _prepare_application(case: Case, claim: Claim) -> tuple[ApplicationDraft | None, bool]:
    recompute_case(case)
    claim.refresh_from_db()
    if claim.lifecycle_status == Claim.Status.INELIGIBLE:
        return None, False
    if claim.lifecycle_status not in {Claim.Status.READY, Claim.Status.APPLICATION_PREPARED}:
        return None, False
    if claim.eligibility_status != Claim.Eligibility.POTENTIAL:
        return None, False
    if claim.document_issues.filter(status=DocumentIssue.Status.OPEN, severity=DocumentIssue.Severity.BLOCKING).exists():
        return None, False

    latest = claim.application_drafts.first()
    if latest and claim.lifecycle_status == Claim.Status.APPLICATION_PREPARED:
        return latest, False

    facts = case.profile.confirmed_facts or {}
    verified_documents = list(
        case.documents.filter(status=Document.Status.VERIFIED).values_list("document_type", flat=True).distinct()
    )
    content = {
        "draft_label": "SIMULATED APPLICATION DRAFT — NOT SUBMITTED",
        "claim_title": claim.display_title,
        "entitlement_code": claim.entitlement_code,
        "applicant_name": case.profile.display_name,
        "retirement_date": facts.get("retirement_date"),
        "eligible_service_years": facts.get("eligible_service_years"),
        "eps_eligible_service_years": facts.get("eps_eligible_service_years"),
        "age_years": facts.get("age_years"),
        "eligibility_status": claim.eligibility_status,
        "eligibility_reason": claim.eligibility_reason,
        "verified_document_types": verified_documents,
        "missing_review": [
            "Review all personal details and official EPFO requirements before filing.",
            "Institutional eligibility and settlement remain subject to EPFO verification.",
        ],
        "official_sources": claim.official_sources,
        "generated_at": timezone.now().isoformat(),
    }
    revision = (latest.revision + 1) if latest else 1
    draft = ApplicationDraft.objects.create(claim=claim, revision=revision, content=content)
    claim.lifecycle_status = Claim.Status.APPLICATION_PREPARED
    claim.save(update_fields=["lifecycle_status", "updated_at"])
    Action.objects.filter(case=case, code=f"prepare:{claim.entitlement_code}").update(
        status=Action.Status.COMPLETED,
        updated_at=timezone.now(),
    )
    TimelineEvent.objects.create(
        case=case,
        claim=claim,
        event_type="application_draft_prepared",
        summary="A simulated application draft was prepared for user review; no institutional submission was made.",
        source="application_export",
        metadata={"draft_id": str(draft.id), "revision": revision},
    )
    return draft, True


def _execute(case: Case, command: DomainCommand) -> tuple[str, dict, bool]:
    if isinstance(command, DiscoverEntitlements):
        created_claims = []
        for code, title, source in [
            (Claim.Entitlement.EPF_SETTLEMENT, "EPF final settlement", EPF_FORM_19),
            (Claim.Entitlement.EPS_PENSION, "EPS monthly pension", EPS_SCHEME),
        ]:
            claim, created = _get_or_create_claim(case, code, title, [source])
            if created:
                created_claims.append(str(claim.id))
                TimelineEvent.objects.create(
                    case=case,
                    claim=claim,
                    event_type="entitlement_discovered",
                    summary=f"{claim.display_title} was added for eligibility review.",
                    source="eligibility_engine",
                )
        recompute_case(case)
        changed = bool(created_claims)
        return "entitlements_discovered", {"claim_ids": created_claims}, changed

    if isinstance(command, UpdateConfirmedFacts):
        updates = _validate_confirmed_facts(command.facts)
        facts = dict(case.profile.confirmed_facts or {})
        changed_keys = [key for key, value in updates.items() if facts.get(key) != value]
        if not changed_keys:
            return "confirmed_facts_unchanged", {"fact_fields": []}, False
        facts.update(updates)
        case.profile.confirmed_facts = facts
        if "full_name" in updates:
            case.profile.display_name = updates["full_name"]
        fields = ["confirmed_facts"] + (["display_name"] if "full_name" in updates else [])
        case.profile.save(update_fields=fields)
        recompute_case(case)
        TimelineEvent.objects.create(
            case=case,
            event_type="confirmed_facts_updated",
            summary="The user confirmed additional retirement facts; eligibility and the action plan were recalculated.",
            source="user_confirmed",
            metadata={"fact_fields": changed_keys},
        )
        return "confirmed_facts_updated", {"fact_fields": changed_keys}, True

    if isinstance(command, ReportRejection):
        reason = " ".join(command.reason.split())[:300]
        if not reason:
            raise ValueError("CLARIFICATION_REQUIRED:Please tell me the reason shown in the rejection notice.")
        claim = _get_claim(case, command.claim_id)
        if claim is None:
            raise ValueError("CLAIM_NOT_FOUND:That claim is not part of this case.")
        if claim.lifecycle_status in {Claim.Status.RESOLVED, Claim.Status.WITHDRAWN, Claim.Status.INELIGIBLE}:
            raise ValueError("INVALID_TRANSITION:This claim cannot be moved to rejected from its current state.")
        claim.lifecycle_status = Claim.Status.REJECTED
        claim.rejection_reason = reason
        claim.save(update_fields=["lifecycle_status", "rejection_reason", "updated_at"])
        recovery, _ = Action.objects.get_or_create(
            case=case,
            code=f"rejection-review:{claim.id.hex}",
            defaults={
                "action_type": "rejection_follow_up",
                "title": f"Review the rejection and prepare a correction for {claim.display_title}",
                "description": reason,
                "priority": 1,
                "status": Action.Status.AVAILABLE,
            },
        )
        if recovery.status != Action.Status.AVAILABLE or recovery.description != reason:
            recovery.status = Action.Status.AVAILABLE
            recovery.description = reason
            recovery.save(update_fields=["status", "description", "updated_at"])
        recovery.affected_claims.add(claim)
        TimelineEvent.objects.create(
            case=case,
            claim=claim,
            event_type="simulated_rejection_reported",
            summary=f"User reported a simulated rejection: {reason}",
            source="user_report",
            metadata={"action_id": str(recovery.id), "simulated": True},
        )
        recompute_case(case)
        return "simulated_rejection_recorded", {"claim_id": str(claim.id), "recovery_action_id": str(recovery.id)}, True

    if isinstance(command, ResolveAction):
        action = case.actions.filter(pk=command.action_id).first()
        if action is None:
            raise ValueError("ACTION_NOT_FOUND:That action is not part of this case.")
        if action.status == Action.Status.COMPLETED:
            return "action_already_completed", {"action_id": str(action.id)}, False
        if action.action_type == "resolve_document_issue":
            issue = action.source_issue
            doc = Document.objects.filter(pk=command.document_id, case=case).first() if command.document_id else None
            if issue is None or issue.status != DocumentIssue.Status.RESOLVED or doc is None or doc.status != Document.Status.VERIFIED:
                raise ValueError("DOCUMENT_VALIDATION_REQUIRED:Upload and confirm a corrected service record before resolving this shared blocker.")
        elif action.action_type == "prepare_application":
            raise ValueError("INVALID_ACTION:Use prepare_application to complete this action.")
        elif action.action_type == "verify_required_document":
            raise ValueError("DOCUMENT_VALIDATION_REQUIRED:Upload and confirm the required document to complete this action.")

        action.status = Action.Status.COMPLETED
        action.save(update_fields=["status", "updated_at"])
        if action.action_type == "rejection_follow_up":
            for claim in action.affected_claims.all():
                has_blocker = claim.document_issues.filter(status=DocumentIssue.Status.OPEN, severity=DocumentIssue.Severity.BLOCKING).exists()
                if not has_blocker and claim.eligibility_status == Claim.Eligibility.POTENTIAL:
                    claim.lifecycle_status = Claim.Status.READY
                    claim.save(update_fields=["lifecycle_status", "updated_at"])
        TimelineEvent.objects.create(
            case=case,
            event_type="action_completed",
            summary=f"The user completed the action: {action.title}.",
            source="user_confirmed",
            metadata={"action_id": str(action.id)},
        )
        recompute_case(case)
        return "action_resolved", {"action_id": str(action.id)}, True

    if isinstance(command, PrepareApplication):
        claim = _get_claim(case, command.claim_id)
        if claim is None:
            raise ValueError("CLAIM_NOT_FOUND:That claim is not part of this case.")
        if claim.lifecycle_status == Claim.Status.REJECTED:
            raise ValueError("REJECTION_RECOVERY_REQUIRED:Review the rejection follow-up action before preparing another draft.")
        draft, created = _prepare_application(case, claim)
        if draft is None:
            if claim.lifecycle_status == Claim.Status.INELIGIBLE:
                raise ValueError("CLAIM_INELIGIBLE:This claim did not pass the configured eligibility screen.")
            if claim.document_issues.filter(status=DocumentIssue.Status.OPEN, severity=DocumentIssue.Severity.BLOCKING).exists():
                raise ValueError("CLAIM_BLOCKED:Resolve the shared document blocker before preparing this draft.")
            if case.actions.filter(action_type="verify_required_document", affected_claims=claim).exclude(status=Action.Status.COMPLETED).exists():
                raise ValueError("CLAIM_BLOCKED:Upload and confirm the required identity and service documents before preparing this draft.")
            raise ValueError("ADDITIONAL_INFORMATION_REQUIRED:Confirm the missing eligibility information before preparing this draft.")
        return "application_draft_prepared", {"claim_id": str(claim.id), "draft_id": str(draft.id), "revision": draft.revision}, created

    if isinstance(command, UpdateClaimStatus):
        claim = _get_claim(case, command.claim_id)
        if claim is None:
            raise ValueError("CLAIM_NOT_FOUND:That claim is not part of this case.")
        valid_statuses = {value for value, _label in Claim.Status.choices}
        if command.status not in valid_statuses:
            raise ValueError("INVALID_STATUS:Choose a supported claim status.")
        if command.status == Claim.Status.REJECTED:
            raise ValueError("USE_REPORT_REJECTION:Use report_rejection so the rejection reason and recovery action are recorded together.")
        if command.status not in ALLOWED_TRANSITIONS.get(claim.lifecycle_status, set()):
            raise ValueError("INVALID_TRANSITION:That claim status change is not allowed.")
        claim.lifecycle_status = command.status
        claim.save(update_fields=["lifecycle_status", "updated_at"])
        TimelineEvent.objects.create(
            case=case,
            claim=claim,
            event_type="claim_status_updated",
            summary=f"User reported claim status as {claim.get_lifecycle_status_display()}; this is not an institutional confirmation.",
            source="user_report",
        )
        recompute_case(case)
        return "claim_status_updated", {"claim_id": str(claim.id), "status": claim.lifecycle_status}, True

    if isinstance(command, GetClaimStatus):
        claim = _get_claim(case, command.claim_id)
        if claim is None:
            raise ValueError("CLAIM_NOT_FOUND:That claim is not part of this case.")
        return "claim_status_read", {"claim_id": str(claim.id), "status": claim.lifecycle_status}, False

    if isinstance(command, GetBlockers):
        claims = case.claims.filter(pk=command.claim_id) if command.claim_id else case.claims.all()
        blockers = list(
            DocumentIssue.objects.filter(
                case=case,
                status=DocumentIssue.Status.OPEN,
                severity=DocumentIssue.Severity.BLOCKING,
                affected_claims__in=claims,
            ).distinct().values("id", "field_name", "description")
        )
        for action in case.actions.filter(action_type="verify_required_document").exclude(status=Action.Status.COMPLETED):
            if command.claim_id and not action.affected_claims.filter(pk=command.claim_id).exists():
                continue
            blockers.append({"id": action.id, "field_name": action.code, "description": action.title})
        return "blockers_read", {"blockers": [{**item, "id": str(item["id"])} for item in blockers]}, False

    if isinstance(command, GetNextActions):
        all_actions = list(case.actions.prefetch_related("prerequisite_actions", "affected_claims"))
        ordered_actions, _cyclic_ids = ordered_action_graph(all_actions)
        actions = [action for action in ordered_actions if action.status == Action.Status.AVAILABLE]
        if command.claim_id:
            actions = [action for action in actions if action.affected_claims.filter(pk=command.claim_id).exists()]
        payload = [
            {"id": str(action.id), "title": action.title, "description": action.description, "priority": action.priority}
            for action in actions
        ]
        return "next_actions_read", {"actions": payload}, False

    if isinstance(command, ExplainDocumentIssue):
        issue = case.document_issues.filter(pk=command.issue_id).first()
        if issue is None:
            raise ValueError("ISSUE_NOT_FOUND:That document issue is not part of this case.")
        return "document_issue_explained", {
            "issue_id": str(issue.id),
            "field": issue.field_name,
            "summary": issue.description,
            "resolution_status": issue.status,
            "detected_values": issue.detected_values,
            "affected_claim_ids": [str(item.id) for item in issue.affected_claims.all()],
        }, False

    raise ValueError("UNSUPPORTED_COMMAND:This action is not supported by the claim domain.")


@transaction.atomic
def execute_intent(
    *,
    actor: ActorContext,
    case_id: UUID,
    command: DomainCommand,
    idempotency_key: UUID,
    expected_case_version: int | None,
) -> DomainResult:
    """The only write entry point for voice/conversation commands."""
    case = Case.objects.select_for_update().filter(pk=case_id).select_related("profile").first()
    if case is None:
        return DomainResult(
            "rejected",
            {"code": "no_operation", "changed_record_ids": []},
            {},
            {},
            {"code": "CASE_NOT_FOUND", "message": "That case is not available."},
        )
    if actor.profile_id and actor.profile_id != case.profile_id:
        return _failure(case, "CASE_NOT_FOUND", "That case is not available.")

    command_digest = _command_hash(command)
    prior = DomainOperation.objects.filter(case=case, idempotency_key=idempotency_key).first()
    if prior:
        if prior.command_hash != command_digest:
            return _failure(case, "IDEMPOTENCY_KEY_REUSED", "This request identifier was already used for another action.")
        return _result_from_payload(prior.result)

    if expected_case_version is not None and expected_case_version != case.version:
        return _failure(case, "STALE_CASE_VERSION", "The case changed since this request was prepared. Refresh the case and try again.")

    try:
        operation_code, operation_data, changed = _execute(case, command)
    except ValueError as exc:
        code, _, message = str(exc).partition(":")
        outcome = "needs_clarification" if code == "CLARIFICATION_REQUIRED" else "rejected"
        return _failure(case, code or "INVALID_COMMAND", message or "This action could not be applied.", outcome)

    if changed:
        case.version += 1
        case.save(update_fields=["version", "updated_at"])
    snapshot = case_snapshot(case)
    changed_ids = [value for value in operation_data.values() if isinstance(value, str) and _looks_like_uuid(value)]
    result = DomainResult(
        outcome="applied" if changed else "no_change",
        operation={"code": operation_code, "changed_record_ids": changed_ids, **operation_data},
        snapshot=snapshot,
        response_facts={"operation": operation_code, **operation_data},
        error=None,
    )
    DomainOperation.objects.create(
        case=case,
        idempotency_key=idempotency_key,
        command_hash=command_digest,
        result=result.as_dict(),
    )
    return result


def _looks_like_uuid(value: str) -> bool:
    try:
        UUID(value)
        return True
    except (TypeError, ValueError):
        return False
