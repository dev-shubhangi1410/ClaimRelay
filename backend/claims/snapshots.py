from .models import Action, Case, Claim, Document, DocumentIssue
from .eligibility import evaluate_entitlement
from .planning import REQUIRED_DOCUMENTS, ordered_action_graph, preparation_guidance


PUBLIC_FACTS = {
    "full_name",
    "age_years",
    "eligible_service_years",
    "eps_eligible_service_years",
    "retirement_date",
    "retirement_reason",
    "left_service",
}


def _iso(value):
    return value.isoformat() if value else None


def _document_fields(document: Document) -> list[dict]:
    result = []
    for field_name, evidence in (document.extracted_fields or {}).items():
        if not isinstance(evidence, dict):
            continue
        result.append(
            {
                "field": field_name,
                "value": evidence.get("value"),
                "source_document_id": str(document.id),
                "page": evidence.get("page"),
                "evidence_quote": evidence.get("evidence_quote"),
                "confidence": evidence.get("confidence"),
                "source": evidence.get("source"),
            }
        )
    return result


def case_snapshot(case: Case) -> dict:
    claims = list(case.claims.prefetch_related("document_issues", "actions").order_by("created_at"))
    issues = list(case.document_issues.prefetch_related("documents", "affected_claims").order_by("created_at"))
    actions = list(case.actions.prefetch_related("prerequisite_actions", "affected_claims"))
    documents = list(case.documents.order_by("created_at"))

    claim_payloads = []
    for claim in claims:
        blockers = [
            {
                "id": str(issue.id),
                "field": issue.field_name,
                "severity": issue.severity,
                "summary": issue.description,
            }
            for issue in issues
            if issue.status == DocumentIssue.Status.OPEN
            and issue.severity == DocumentIssue.Severity.BLOCKING
            and issue.affected_claims.filter(pk=claim.pk).exists()
        ]
        blockers.extend(
            {
                "id": str(action.id),
                "field": action.code,
                "severity": "blocking",
                "summary": action.title,
            }
            for action in actions
            if action.action_type == "verify_required_document"
            and action.status != Action.Status.COMPLETED
            and action.affected_claims.filter(pk=claim.pk).exists()
        )
        claim_actions = [
            action for action in actions if action.affected_claims.filter(pk=claim.pk).exists()
        ]
        claim_payloads.append(
            {
                "id": str(claim.id),
                "entitlement_code": claim.entitlement_code,
                "title": claim.display_title,
                "institution": claim.institution,
                "eligibility_status": claim.eligibility_status,
                "eligibility_reason": claim.eligibility_reason,
                "lifecycle_status": claim.lifecycle_status,
                "blockers": blockers,
                "next_action_ids": [
                    str(action.id)
                    for action in claim_actions
                    if action.status == Action.Status.AVAILABLE
                ],
                "official_sources": claim.official_sources,
                "updated_at": _iso(claim.updated_at),
            }
        )

    document_payloads = [
        {
            "id": str(document.id),
            "type": document.document_type,
            "original_filename": document.original_filename,
            "mime_type": document.mime_type,
            "verification_status": document.status,
            "extraction_provider": document.extraction_provider or None,
            "extraction_error": document.extraction_error or None,
            "extracted_field_summaries": _document_fields(document),
            "created_at": _iso(document.created_at),
        }
        for document in documents
    ]

    issue_payloads = [
        {
            "id": str(issue.id),
            "field": issue.field_name,
            "severity": issue.severity,
            "resolution_status": issue.status,
            "summary": issue.description,
            "detected_values": issue.detected_values,
            "document_ids": [str(document.id) for document in issue.documents.all()],
            "affected_claim_ids": [str(claim.id) for claim in issue.affected_claims.all()],
            "resolution_document_id": str(issue.resolution_document_id) if issue.resolution_document_id else None,
            "created_at": _iso(issue.created_at),
            "resolved_at": _iso(issue.resolved_at),
        }
        for issue in issues
    ]

    ordered_actions, cyclic_action_ids = ordered_action_graph(actions)
    verified_types = {doc.document_type for doc in documents if doc.status == Document.Status.VERIFIED}
    missing_documents = any(document_type not in verified_types for document_type, _ in REQUIRED_DOCUMENTS)
    action_payloads = [
        {
            "id": str(action.id),
            "code": action.code,
            "type": action.action_type,
            "title": action.title,
            "description": preparation_guidance(
                case, claim, evaluate_entitlement(claim.entitlement_code, case.profile.confirmed_facts or {}),
                case.profile.confirmed_facts or {},
                any(issue.status == DocumentIssue.Status.OPEN and issue.severity == DocumentIssue.Severity.BLOCKING and issue.affected_claims.filter(pk=claim.pk).exists() for issue in issues),
                missing_documents,
            ) if action.action_type == "prepare_application" and (claim := action.affected_claims.first()) else action.description,
            "status": action.status,
            "priority": action.priority,
            "deadline": action.deadline.isoformat() if action.deadline else None,
            "prerequisite_action_ids": [str(item.id) for item in action.prerequisite_actions.all()],
            "affected_claim_ids": [str(item.id) for item in action.affected_claims.all()],
            "source_issue_id": str(action.source_issue_id) if action.source_issue_id else None,
        }
        for action in ordered_actions
    ]

    timeline_payloads = [
        {
            "id": str(event.id),
            "claim_id": str(event.claim_id) if event.claim_id else None,
            "event_type": event.event_type,
            "summary": event.summary,
            "source": event.source,
            "occurred_at": _iso(event.occurred_at),
        }
        for event in case.timeline.select_related("claim").all()
    ]

    profile = case.profile
    confirmed_facts = {
        key: value
        for key, value in (profile.confirmed_facts or {}).items()
        if key in PUBLIC_FACTS
    }
    return {
        "schema_version": 1,
        "case": {
            "id": str(case.id),
            "is_demo": bool(case.demo_key),
            "event_type": case.event_type,
            "lifecycle_status": case.lifecycle_status,
            "version": case.version,
            "created_at": _iso(case.created_at),
            "updated_at": _iso(case.updated_at),
        },
        "profile": {
            "display_name": profile.display_name,
            "preferred_language": profile.preferred_language,
            "confirmed_facts": confirmed_facts,
        },
        "claims": claim_payloads,
        "documents": document_payloads,
        "document_issues": issue_payloads,
        "actions": action_payloads,
        "planning_errors": ([{"code": "DEPENDENCY_CYCLE", "action_ids": cyclic_action_ids}] if cyclic_action_ids else []),
        "timeline": timeline_payloads,
        # Conversation state is owned by the voice/conversation module.
        "conversation": None,
    }
