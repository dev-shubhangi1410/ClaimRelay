"""ConversationService: manages context, clarification, confirmation, and domain dispatch."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

from django.db import transaction
from django.utils import timezone

from claims.access import issue_case_token
from api.domain_contract import (
    ActorContext,
    AnswerClarificationCommand,
    CreateCaseCommand,
    DiscoverEntitlementsCommand,
    DomainCommand,
    DomainResult,
    ExplainDocumentIssueCommand,
    GetBlockersCommand,
    GetClaimStatusCommand,
    GetNextActionsCommand,
    NavigateCommand,
    PrepareApplicationCommand,
    ReportRejectionCommand,
    ResolveActionCommand,
    UpdateClaimStatusCommand,
    execute_intent,
    get_authoritative_snapshot,
)
from .intent_parser import IntentParserError, ParsedIntent, normalize_facts, parse_user_intent
from .models import ConversationSession, ConversationTurn, PendingConfirmation

CONSEQUENTIAL_INTENTS = {
    "report_rejection",
    "update_claim_status",
    "resolve_action",
    "prepare_application",
}

ONBOARDING_QUESTIONS = (
    ("full_name", "What is your full name?"),
    ("age_years", "How old are you?"),
    ("eps_eligible_service_years", "How many years of service did you complete? For example, 28 years."),
    ("left_service", "Have you left your covered employment?"),
    ("retirement_reason", "Did you leave through superannuation, voluntary retirement, or another reason?"),
)


def _build_domain_command(parsed: ParsedIntent, session: ConversationSession) -> DomainCommand:
    intent = parsed.intent
    if intent == "create_case":
        return CreateCaseCommand(
            facts=parsed.extracted_facts,
            preferred_language=parsed.preferred_language,
        )
    if intent == "answer_clarification":
        field = session.missing_field or parsed.clarification_field or "details"
        value = parsed.extracted_facts.get(field)
        if value is None and parsed.extracted_facts:
            value = next(iter(parsed.extracted_facts.values()))
        return AnswerClarificationCommand(
            field=field,
            value=value,
            facts=parsed.extracted_facts,
        )
    if intent == "discover_entitlements":
        return DiscoverEntitlementsCommand(facts=parsed.extracted_facts)
    if intent == "get_claim_status":
        return GetClaimStatusCommand(
            claim_id=parsed.claim_id,
            entitlement_code=parsed.entitlement_hint,
        )
    if intent == "explain_document_issue":
        return ExplainDocumentIssueCommand(
            issue_id=parsed.issue_id,
            claim_id=parsed.claim_id,
        )
    if intent == "get_blockers":
        return GetBlockersCommand(claim_id=parsed.claim_id)
    if intent == "get_next_actions":
        return GetNextActionsCommand(claim_id=parsed.claim_id)
    if intent == "resolve_action":
        return ResolveActionCommand(action_id=parsed.action_id or "")
    if intent == "prepare_application":
        return PrepareApplicationCommand(
            claim_id=parsed.claim_id,
            entitlement_code=parsed.entitlement_hint,
        )
    if intent == "report_rejection":
        return ReportRejectionCommand(
            claim_id=parsed.claim_id,
            entitlement_code=parsed.entitlement_hint,
            reason=parsed.reason or "Institutional rejection reported by user",
        )
    if intent == "update_claim_status":
        return UpdateClaimStatusCommand(
            claim_id=parsed.claim_id,
            target_status=parsed.target_status or "UNDER_REVIEW",
        )
    if intent == "navigate":
        return NavigateCommand(
            target_view=parsed.target_view or "overview",
            claim_id=parsed.claim_id,
        )
    return GetNextActionsCommand(claim_id=parsed.claim_id)


def _command_from_payload(payload: dict[str, Any]) -> DomainCommand:
    intent = payload.get("intent")
    mapping = {
        "create_case": CreateCaseCommand,
        "answer_clarification": AnswerClarificationCommand,
        "discover_entitlements": DiscoverEntitlementsCommand,
        "get_claim_status": GetClaimStatusCommand,
        "explain_document_issue": ExplainDocumentIssueCommand,
        "get_blockers": GetBlockersCommand,
        "get_next_actions": GetNextActionsCommand,
        "resolve_action": ResolveActionCommand,
        "prepare_application": PrepareApplicationCommand,
        "report_rejection": ReportRejectionCommand,
        "update_claim_status": UpdateClaimStatusCommand,
        "navigate": NavigateCommand,
    }
    cls = mapping.get(intent, GetNextActionsCommand)
    return cls.model_validate(payload)


def _format_response_text(result: DomainResult, parsed: ParsedIntent | None = None) -> str:
    """Generate spoken text strictly from committed DomainResult and snapshot."""
    if result.error:
        return result.error.message

    op = result.operation.code
    facts = result.response_facts
    snapshot = result.snapshot
    claims = snapshot.get("claims") or []
    actions = snapshot.get("actions") or []
    issues = [i for i in (snapshot.get("document_issues") or []) if i.get("resolution_status") == "OPEN"]
    if parsed and parsed.claim_id:
        actions = [action for action in actions if parsed.claim_id in action.get("affected_claim_ids", [])]
        issues = [issue for issue in issues if parsed.claim_id in issue.get("affected_claim_ids", [])]

    if op in ("CREATE_CASE", "DISCOVER_ENTITLEMENTS", "ANSWER_CLARIFICATION"):
        titles = facts.get("claim_titles") or [c.get("title") for c in claims]
        if titles:
            joined = " and ".join(titles[:2])
            if issues:
                return f"I updated your case and found {len(titles)} potential claims: {joined}. There is an open document issue to resolve first."
            return f"I updated your case and found {len(titles)} potential claims: {joined}."
        return "I recorded your details in the case."

    if op == "PREPARE_APPLICATION":
        title = facts.get("claim_title") or "your claim"
        return f"I prepared the downloadable application draft for {title}. You can review and export it from the claim workspace."

    if op == "REPORT_REJECTION":
        title = facts.get("claim_title") or "your claim"
        reason = facts.get("reason") or "the stated reason"
        return f"I recorded the simulated rejection for {title} ({reason}) and added a corrective action to your plan."

    if op == "RESOLVE_ACTION":
        return "I marked that action complete and recalculated your dependent claims and blockers."

    if op == "UPDATE_CLAIM_STATUS":
        title = facts.get("claim_title") or "your claim"
        status_val = facts.get("lifecycle_status") or "updated"
        return f"Updated {title} status to {status_val}."

    if op == "EXPLAIN_DOCUMENT_ISSUE":
        if issues:
            return f"There is an open document discrepancy: {issues[0].get('summary', 'Name mismatch across documents.')} Open Documents to review and correct it."
        return "All uploaded documents are currently consistent with no open discrepancies."

    if op == "GET_BLOCKERS":
        if issues:
            return f"Your claims are currently blocked by: {issues[0].get('summary', 'an open document discrepancy.')} Open Documents to correct it."
        pending = next((a for a in actions if a.get("status") == "AVAILABLE"), None) or next((a for a in actions if a.get("status") == "BLOCKED"), None)
        if pending:
            return f"Your next blocker to clear is: {pending.get('title')}. {pending.get('description', '')}"
        return "You have no blocking issues right now."

    if op == "GET_NEXT_ACTIONS":
        pending = [a for a in actions if a.get("status") != "DONE"]
        next_action = next((a for a in pending if a.get("status") == "AVAILABLE"), None) or (pending[0] if pending else None)
        if next_action:
            destination = " Open Documents to do this." if next_action.get("type") in {"verify_required_document", "resolve_document_issue"} else " Open Action plan to continue."
            return f"You have {len(pending)} pending actions. Next: {next_action.get('title')}. {next_action.get('description', '')}{destination}"
        return "All actions in your plan are complete."

    if op == "NAVIGATE" and parsed and parsed.target_view:
        return f"Opening {parsed.target_view}."

    # GET_CLAIM_STATUS or default
    if claims:
        parts = [f"{c.get('title')} is {c.get('lifecycle_status')}" for c in claims[:2]]
        return "Current status: " + "; ".join(parts) + "."
    return "Your workspace is up to date."


def _allowlisted_ui_action(parsed: ParsedIntent | None, result: DomainResult) -> dict[str, Any] | None:
    if parsed is None:
        return None
    if parsed.intent == "navigate" and parsed.target_view:
        return {"type": "open_view", "view": parsed.target_view}
    if parsed.intent in ("prepare_application", "report_rejection") and result.outcome == "applied":
        changed = result.operation.changed_ids
        if changed:
            return {"type": "open_claim", "claim_id": changed[0]}
    if parsed.intent == "explain_document_issue":
        return {"type": "open_view", "view": "documents"}
    return None


def _attach_conversation_to_snapshot(
    snapshot: dict[str, Any],
    session: ConversationSession,
    pending_summary: str | None = None,
) -> dict[str, Any] | None:
    if not snapshot.get("case"):
        return None
    updated = dict(snapshot)
    updated["conversation"] = {
        "id": str(session.id),
        "active_claim_id": str(session.active_claim_id) if session.active_claim_id else None,
        "next_question": session.next_question or None,
        "pending_confirmation_summary": pending_summary,
        "preferred_language": session.preferred_language,
    }
    return updated


@transaction.atomic
def handle_conversation_turn(
    *,
    conversation_id: str | None,
    case_id: str | None,
    client_turn_id: str,
    text: str,
    input_source: str,
    expected_case_version: int | None,
    confirmation: dict[str, Any] | None,
) -> tuple[dict[str, Any], int]:
    """Process one conversation turn with idempotency, clarification, and confirmation."""
    turn_uuid = UUID(client_turn_id)

    # 1. Idempotency check
    existing_turn = ConversationTurn.objects.filter(client_turn_id=turn_uuid).first()
    if existing_turn is not None:
        return existing_turn.response_payload, 200

    resolved_case_id = UUID(case_id) if case_id else None

    # 2. Load or create session
    session = None
    if conversation_id:
        session = ConversationSession.objects.filter(id=UUID(conversation_id)).first()
        if session and session.case_id != resolved_case_id:
            raise ValueError("Conversation does not belong to this case.")
    if session is None:
        session = ConversationSession.objects.create(case_id=resolved_case_id)
    elif session.case_id is None:
        session.case_id = resolved_case_id
        session.save(update_fields=["case_id", "updated_at"])

    actor = ActorContext(preferred_language=session.preferred_language or "en")  # type: ignore[arg-type]
    snapshot = get_authoritative_snapshot(resolved_case_id) if resolved_case_id else {}

    # 3. Handle confirmation response if provided
    if confirmation is not None:
        pending_id = confirmation.get("pending_id")
        accepted = bool(confirmation.get("accepted"))
        pending = PendingConfirmation.objects.filter(id=UUID(pending_id), session=session).first() if pending_id else None

        if pending is None or pending.status != PendingConfirmation.STATUS_PENDING:
            payload = {
                "turn_id": str(uuid4()),
                "status": "error",
                "response_text": "That confirmation request is no longer active.",
                "response_language": session.preferred_language,
                "snapshot": _attach_conversation_to_snapshot(snapshot, session),
                "ui_action": None,
                "confirmation": None,
                "error": {"code": "INVALID_CONFIRMATION", "message": "Confirmation not found or already handled."},
            }
            return payload, 400

        if timezone.now() > pending.expires_at:
            pending.status = PendingConfirmation.STATUS_EXPIRED
            pending.save(update_fields=["status"])
            payload = {
                "turn_id": str(uuid4()),
                "status": "error",
                "response_text": "That confirmation expired. Please repeat your request.",
                "response_language": session.preferred_language,
                "snapshot": _attach_conversation_to_snapshot(snapshot, session),
                "ui_action": None,
                "confirmation": None,
                "error": {"code": "CONFIRMATION_EXPIRED", "message": "Confirmation expired."},
            }
            return payload, 409

        if not accepted:
            pending.status = PendingConfirmation.STATUS_DECLINED
            pending.save(update_fields=["status"])
            payload = {
                "turn_id": str(uuid4()),
                "status": "completed",
                "response_text": "Okay, I cancelled that action. Nothing was changed.",
                "response_language": session.preferred_language,
                "snapshot": _attach_conversation_to_snapshot(snapshot, session),
                "ui_action": None,
                "confirmation": None,
                "error": None,
            }
            ConversationTurn.objects.create(
                session=session,
                client_turn_id=turn_uuid,
                input_source=input_source,
                user_text=text or "Declined confirmation",
                detected_intent="confirm_action",
                response_text=payload["response_text"],
                response_language=session.preferred_language,
                response_payload=payload,
            )
            return payload, 200

        command = _command_from_payload(pending.command_payload)
        domain_result = execute_intent(
            actor=actor,
            case_id=pending.case_id,
            command=command,
            idempotency_key=turn_uuid,
            expected_case_version=expected_case_version if expected_case_version is not None else pending.expected_case_version,
        )
        if not domain_result.error:
            pending.status = PendingConfirmation.STATUS_ACCEPTED
            pending.save(update_fields=["status"])

        response_text = _format_response_text(domain_result)
        final_snapshot = _attach_conversation_to_snapshot(domain_result.snapshot, session)
        status_str = "error" if domain_result.error else "completed"
        http_code = 409 if (domain_result.error and domain_result.error.code == "STALE_CASE_VERSION") else 200

        payload = {
            "turn_id": str(uuid4()),
            "status": status_str,
            "response_text": response_text,
            "response_language": session.preferred_language,
            "snapshot": final_snapshot,
            "ui_action": None,
            "confirmation": None,
            "error": domain_result.error.model_dump() if domain_result.error else None,
        }
        ConversationTurn.objects.create(
            session=session,
            client_turn_id=turn_uuid,
            input_source=input_source,
            user_text=text or "Confirmed action",
            detected_intent=command.intent,
            response_text=response_text,
            response_language=session.preferred_language,
            response_payload=payload,
        )
        return payload, http_code

    # 4. Normal text/speech turn
    cleaned_text = (text or "").strip()
    if not cleaned_text:
        return {
            "turn_id": str(uuid4()),
            "status": "error",
            "response_text": "Please speak or type a message first.",
            "response_language": session.preferred_language,
            "snapshot": _attach_conversation_to_snapshot(snapshot, session),
            "ui_action": None,
            "confirmation": None,
            "error": {"code": "EMPTY_INPUT", "message": "Text is required."},
        }, 400

    recent_turns = [
        {"user": t.user_text, "intent": t.detected_intent, "response": t.response_text}
        for t in session.turns.order_by("-created_at")[:4]
    ]
    recent_turns.reverse()

    context = {
        "active_claim_id": str(session.active_claim_id) if session.active_claim_id else None,
        "preferred_language": session.preferred_language,
        "confirmed_facts": session.confirmed_facts,
        "missing_field": session.missing_field,
        "next_question": session.next_question,
        "recent_turns": recent_turns,
    }

    try:
        parsed = parse_user_intent(text=cleaned_text, context=context, snapshot=snapshot)
    except IntentParserError as exc:
        return {
            "turn_id": str(uuid4()),
            "status": "error",
            "response_text": "I couldn't process that right now. You can use the workspace controls directly or try again.",
            "response_language": session.preferred_language,
            "snapshot": _attach_conversation_to_snapshot(snapshot, session),
            "ui_action": None,
            "confirmation": None,
            "error": {"code": exc.code, "message": exc.message},
        }, 503

    parsed.extracted_facts = normalize_facts(parsed.extracted_facts)
    if parsed.intent == "answer_clarification" and session.missing_field in {"age_years", "eligible_service_years", "eps_eligible_service_years"} and session.missing_field not in parsed.extracted_facts:
        parsed.needs_clarification = True
        parsed.clarification_field = session.missing_field
        parsed.clarification_question = "Please give a whole number, for example 28 years. You can type it if the transcript is wrong."
    if not parsed.claim_id and parsed.entitlement_hint:
        hint = parsed.entitlement_hint.lower()
        code = "eps_pension" if "eps" in hint or "pension" in hint else "epf_settlement" if "epf" in hint or "provident" in hint else None
        if code:
            parsed.claim_id = next((claim["id"] for claim in snapshot.get("claims", []) if claim.get("entitlement_code") == code), None)
    if resolved_case_id is None and parsed.intent != "create_case":
        return {
            "turn_id": str(uuid4()), "status": "error",
            "response_text": "Start by telling me about your retirement to create your case.",
            "response_language": session.preferred_language, "snapshot": None,
            "ui_action": None, "confirmation": None,
            "error": {"code": "CASE_REQUIRED", "message": "Start retirement onboarding first."},
        }, 400
    if resolved_case_id is not None and parsed.intent == "create_case":
        parsed.intent = "discover_entitlements"
    if parsed.intent == "create_case":
        parsed.needs_clarification = False

    # Update session language; facts are stored only after a successful domain write.
    session.preferred_language = parsed.preferred_language
    if parsed.claim_id:
        try:
            session.active_claim_id = UUID(parsed.claim_id)
        except ValueError:
            pass

    # 5. Clarification required (one question at a time, no mutation)
    if parsed.needs_clarification and parsed.clarification_question:
        session.missing_field = parsed.clarification_field or "details"
        session.next_question = parsed.clarification_question
        session.save()

        payload = {
            "turn_id": str(uuid4()),
            "status": "clarification_required",
            "response_text": parsed.clarification_question,
            "response_language": session.preferred_language,
            "snapshot": _attach_conversation_to_snapshot(snapshot, session),
            "ui_action": None,
            "confirmation": None,
            "error": None,
        }
        ConversationTurn.objects.create(
            session=session,
            client_turn_id=turn_uuid,
            input_source=input_source,
            user_text=cleaned_text,
            detected_intent=parsed.intent,
            response_text=parsed.clarification_question,
            response_language=session.preferred_language,
            response_payload=payload,
        )
        return payload, 200

    # Clear pending clarification since we have enough info
    session.missing_field = ""
    session.next_question = ""
    session.save()

    command = _build_domain_command(parsed, session)

    # 6. Confirmation required for consequential mutations
    if parsed.requires_confirmation or parsed.intent in CONSEQUENTIAL_INTENTS:
        summary = parsed.confirmation_summary or f"Proceed with {parsed.intent.replace('_', ' ')}?"
        expires_at = timezone.now() + timedelta(minutes=10)
        pending = PendingConfirmation.objects.create(
            session=session,
            case_id=resolved_case_id,
            expected_case_version=expected_case_version,
            command_payload=command.model_dump(),
            summary=summary,
            expires_at=expires_at,
        )
        response_text = f"Please confirm: {summary}"
        payload = {
            "turn_id": str(uuid4()),
            "status": "confirmation_required",
            "response_text": response_text,
            "response_language": session.preferred_language,
            "snapshot": _attach_conversation_to_snapshot(snapshot, session, pending_summary=summary),
            "ui_action": None,
            "confirmation": {
                "pending_id": str(pending.id),
                "summary": summary,
                "expires_at": expires_at.isoformat(),
            },
            "error": None,
        }
        ConversationTurn.objects.create(
            session=session,
            client_turn_id=turn_uuid,
            input_source=input_source,
            user_text=cleaned_text,
            detected_intent=parsed.intent,
            response_text=response_text,
            response_language=session.preferred_language,
            response_payload=payload,
        )
        return payload, 200

    # 7. Dispatch through execute_intent
    domain_result = execute_intent(
        actor=actor,
        case_id=resolved_case_id,
        command=command,
        idempotency_key=turn_uuid,
        expected_case_version=expected_case_version,
    )

    access_token = None
    if parsed.intent == "create_case" and not domain_result.error:
        resolved_case_id = UUID(domain_result.snapshot["case"]["id"])
        session.case_id = resolved_case_id
        access_token = issue_case_token(resolved_case_id)
    if not domain_result.error and parsed.extracted_facts:
        session.confirmed_facts = {**session.confirmed_facts, **parsed.extracted_facts}
    session.save()

    response_text = _format_response_text(domain_result, parsed=parsed)
    if not domain_result.error and parsed.intent in {"create_case", "discover_entitlements", "answer_clarification"}:
        confirmed = domain_result.snapshot.get("profile", {}).get("confirmed_facts", {})
        upcoming = next(((field, question) for field, question in ONBOARDING_QUESTIONS if field not in confirmed), None)
        if upcoming:
            session.missing_field, session.next_question = upcoming
            response_text = f"{response_text} {session.next_question}"
        else:
            session.missing_field = ""
            session.next_question = ""
            document_steps = [action.get("title", "").lower() for action in domain_result.snapshot.get("actions", []) if action.get("type") == "verify_required_document" and action.get("status") != "DONE"]
            if document_steps:
                response_text = f"{response_text} Next, open Documents to {' and '.join(document_steps)}."
            elif any(action.get("status") != "DONE" for action in domain_result.snapshot.get("actions", [])):
                response_text = f"{response_text} Open Action plan to see your next step."
        session.save(update_fields=["missing_field", "next_question", "updated_at"])
    ui_action = _allowlisted_ui_action(parsed, domain_result)
    final_snapshot = _attach_conversation_to_snapshot(domain_result.snapshot, session)

    payload = {
        "turn_id": str(uuid4()),
        "status": "error" if domain_result.error else "completed",
        "response_text": response_text,
        "response_language": session.preferred_language,
        "snapshot": final_snapshot,
        "ui_action": ui_action,
        "confirmation": None,
        "error": domain_result.error.model_dump() if domain_result.error else None,
    }
    if access_token:
        payload["case_access_token"] = access_token
    ConversationTurn.objects.create(
        session=session,
        client_turn_id=turn_uuid,
        input_source=input_source,
        user_text=cleaned_text,
        detected_intent=parsed.intent,
        response_text=response_text,
        response_language=session.preferred_language,
        response_payload=payload,
    )
    http_code = 409 if (domain_result.error and domain_result.error.code == "STALE_CASE_VERSION") else 200
    return payload, http_code
