"""Translate conversation commands and UI snapshots to the persistent claim domain."""

from uuid import UUID

from claims import contracts as claim_commands
from claims.domain import execute_intent as execute_claim_intent
from claims.models import Case, Claim, TimelineEvent, UserProfile
from claims.domain import _validate_confirmed_facts
from django.db import transaction
from claims.snapshots import case_snapshot


def active_case(case_id=None):
    return Case.objects.select_related("profile").filter(pk=case_id).first() if case_id else None


def display_snapshot(raw):
    """Keep the frontend's existing display contract while preserving domain data."""
    snapshot = {**raw, "schema_version": str(raw["schema_version"])}
    snapshot["case"] = {**raw["case"], "lifecycle_status": raw["case"]["lifecycle_status"].upper()}
    snapshot["claims"] = [
        {
            **claim,
            "eligibility_status": claim["eligibility_status"].upper(),
            "lifecycle_status": claim["lifecycle_status"].upper(),
            "blockers": [issue["id"] for issue in claim["blockers"]],
            "official_sources": [
                {"label": source.get("title", source.get("label", "EPFO")), "url": source["url"]}
                for source in claim["official_sources"]
            ],
        }
        for claim in raw["claims"]
    ]
    snapshot["documents"] = [
        {**document, "verification_status": document["verification_status"].upper()}
        for document in raw["documents"]
    ]
    snapshot["document_issues"] = [
        {
            **issue,
            "severity": issue["severity"].upper(),
            "resolution_status": issue["resolution_status"].upper(),
        }
        for issue in raw["document_issues"]
    ]
    snapshot["actions"] = [
        {
            **action,
            "status": "DONE" if action["status"] == "completed" else action["status"].upper(),
        }
        for action in raw["actions"]
    ]
    snapshot["conversation"] = raw.get("conversation") or {
        "id": None,
        "active_claim_id": None,
        "next_question": None,
        "pending_confirmation_summary": None,
        "preferred_language": raw["profile"]["preferred_language"],
    }
    return snapshot


def get_snapshot(case_id=None):
    case = active_case(case_id)
    return display_snapshot(case_snapshot(case)) if case else {}


def _claim_id(case, supplied_id, entitlement_code):
    if supplied_id:
        try:
            return UUID(str(supplied_id))
        except ValueError:
            return None
    if entitlement_code:
        hint = entitlement_code.lower()
        code = Claim.Entitlement.EPS_PENSION if "eps" in hint or "pension" in hint else Claim.Entitlement.EPF_SETTLEMENT if "epf" in hint or "provident" in hint else None
        if code:
            claim = case.claims.filter(entitlement_code=code).first()
            return claim.id if claim else None
    return None


def dispatch(*, actor, case_id, command, idempotency_key, expected_case_version):
    from api.domain_contract import DomainError, DomainOperation, DomainResult

    if command.intent == "create_case" and not case_id:
        try:
            facts = _validate_confirmed_facts(command.facts) if command.facts else {}
        except ValueError as exc:
            code, _, message = str(exc).partition(":")
            return DomainResult(outcome="rejected", operation=DomainOperation(code="CREATE_CASE"), snapshot={}, error=DomainError(code=code, message=message))
        with transaction.atomic():
            profile = UserProfile.objects.create(
                display_name=facts.get("full_name", "Applicant"),
                preferred_language=command.preferred_language,
                confirmed_facts=facts,
            )
            case = Case.objects.create(profile=profile, event_type=Case.EventType.RETIREMENT)
            TimelineEvent.objects.create(case=case, event_type="case_created", summary="Retirement case created from onboarding.", source="user_confirmed")
            execute_claim_intent(
                actor=claim_commands.ActorContext(profile_id=profile.id),
                case_id=case.id,
                command=claim_commands.DiscoverEntitlements(),
                idempotency_key=idempotency_key,
                expected_case_version=None,
            )
        snapshot = get_snapshot(case.id)
        return DomainResult(
            outcome="applied", operation=DomainOperation(code="CREATE_CASE", changed_ids=[str(case.id)]),
            snapshot=snapshot, response_facts={"claim_titles": [claim["title"] for claim in snapshot["claims"]]},
        )

    case = active_case(case_id)
    if case is None:
        return DomainResult(outcome="rejected", operation=DomainOperation(code="CASE_NOT_FOUND"), snapshot={}, error=DomainError(code="CASE_NOT_FOUND", message="That case is not available."))

    intent = command.intent
    claim_id = _claim_id(case, getattr(command, "claim_id", None), getattr(command, "entitlement_code", None))
    mapping = {
        "discover_entitlements": claim_commands.DiscoverEntitlements,
        "get_blockers": claim_commands.GetBlockers,
        "get_next_actions": claim_commands.GetNextActions,
    }
    if intent in {"answer_clarification", "discover_entitlements"}:
        facts = dict(getattr(command, "facts", {}) or {})
        if intent == "answer_clarification" and command.value is not None:
            facts[command.field] = command.value
        if facts:
            domain_command = claim_commands.UpdateConfirmedFacts(facts=facts)
        else:
            domain_command = claim_commands.DiscoverEntitlements()
    elif intent in {"get_blockers", "get_next_actions"}:
        domain_command = mapping[intent](claim_id=claim_id)
    elif intent == "resolve_action":
        try:
            domain_command = claim_commands.ResolveAction(action_id=UUID(command.action_id))
        except ValueError:
            domain_command = None
    elif intent == "explain_document_issue":
        try:
            domain_command = claim_commands.ExplainDocumentIssue(issue_id=UUID(command.issue_id or ""))
        except ValueError:
            domain_command = None
    elif intent == "get_claim_status" and claim_id:
        domain_command = claim_commands.GetClaimStatus(claim_id=claim_id)
    elif intent == "prepare_application" and claim_id:
        domain_command = claim_commands.PrepareApplication(claim_id=claim_id)
    elif intent == "report_rejection" and claim_id:
        domain_command = claim_commands.ReportRejection(claim_id=claim_id, reason=command.reason)
    elif intent == "update_claim_status" and claim_id:
        domain_command = claim_commands.UpdateClaimStatus(claim_id=claim_id, status=command.target_status.lower())
    elif intent == "navigate":
        return DomainResult(outcome="no_change", operation=DomainOperation(code="NAVIGATE"), snapshot=get_snapshot(case.id))
    else:
        domain_command = None

    if domain_command is None:
        return DomainResult(outcome="needs_clarification", operation=DomainOperation(code="CLARIFICATION_REQUIRED"), snapshot=get_snapshot(case.id), error=DomainError(code="CLARIFICATION_REQUIRED", message="Please specify which claim or action you mean."))

    result = execute_claim_intent(
        actor=claim_commands.ActorContext(profile_id=case.profile_id),
        case_id=case.id,
        command=domain_command,
        idempotency_key=idempotency_key,
        expected_case_version=expected_case_version,
    )
    operation = result.operation
    response_facts = {**result.response_facts}
    if claim_id:
        claim = case.claims.filter(pk=claim_id).first()
        if claim:
            response_facts["claim_title"] = claim.display_title
    if intent in {"create_case", "answer_clarification", "discover_entitlements"}:
        response_facts["claim_titles"] = list(case.claims.values_list("display_title", flat=True))
    if intent == "report_rejection":
        response_facts["reason"] = command.reason
    if intent == "update_claim_status":
        response_facts["lifecycle_status"] = command.target_status.upper()
    return DomainResult(
        outcome=result.outcome,
        operation=DomainOperation(
            code=intent.upper(),
            changed_ids=operation.get("changed_record_ids", []),
        ),
        snapshot=display_snapshot(result.snapshot) if result.snapshot else {},
        response_facts=response_facts,
        error=DomainError.model_validate(result.error) if result.error else None,
    )
