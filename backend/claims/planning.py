from datetime import date

from django.db import transaction

from .eligibility import eligibility_next_step, evaluate_entitlement
from .models import Action, Case, Claim, Document, DocumentIssue


PREP_ACTION_TYPE = "prepare_application"
REQUIRED_DOCUMENTS = (
    (Document.DocumentType.IDENTITY_PROOF, "identity proof"),
    (Document.DocumentType.SERVICE_RECORD, "employment service record"),
)


def preparation_guidance(case: Case, claim: Claim, result, facts: dict, has_issue: bool, missing_documents: bool) -> str:
    if result.status != Claim.Eligibility.POTENTIAL:
        description = eligibility_next_step(claim.entitlement_code, facts, result.reason)
        if claim.entitlement_code == Claim.Entitlement.EPS_PENSION and facts.get("eps_eligible_service_years") is None:
            service_record = case.documents.filter(document_type=Document.DocumentType.SERVICE_RECORD, status=Document.Status.VERIFIED).order_by("-created_at").first()
            evidence = (service_record.extracted_fields or {}).get("eps_eligible_service_years") if service_record else None
            value = str(evidence.get("value", "")).strip() if isinstance(evidence, dict) else ""
            if value.isdigit() and int(value) <= 100:
                description += f" Your verified service record shows {value} years of EPS service; confirm that value with ClaimRelay for screening."
        return description
    if has_issue:
        return "Resolve the open document discrepancy before preparing this draft."
    if missing_documents:
        return "Upload and confirm the required identity and service documents before preparing this draft."
    return "Open this claim and export the application draft for your review. Nothing is submitted automatically."


def ordered_action_graph(actions: list[Action]) -> tuple[list[Action], list[str]]:
    """Topologically order actions; return cyclic action IDs instead of hiding a cycle."""
    by_id = {action.id: action for action in actions}
    prerequisites = {
        action.id: {item.id for item in action.prerequisite_actions.all() if item.id in by_id}
        for action in actions
    }
    dependents = {action_id: set() for action_id in by_id}
    for action_id, prerequisite_ids in prerequisites.items():
        for prerequisite_id in prerequisite_ids:
            dependents[prerequisite_id].add(action_id)

    def rank(action: Action):
        return (
            action.status != Action.Status.AVAILABLE,
            action.priority,
            action.deadline or date.max,
            -action.affected_claims.count(),
            action.created_at,
            str(action.id),
        )

    in_degree = {action_id: len(items) for action_id, items in prerequisites.items()}
    ready = sorted((by_id[key] for key, degree in in_degree.items() if degree == 0), key=rank)
    ordered = []
    while ready:
        current = ready.pop(0)
        ordered.append(current)
        for dependent_id in dependents[current.id]:
            in_degree[dependent_id] -= 1
            if in_degree[dependent_id] == 0:
                ready.append(by_id[dependent_id])
                ready.sort(key=rank)
    cyclic_ids = [str(action_id) for action_id, degree in in_degree.items() if degree > 0]
    if cyclic_ids:
        ordered.extend(sorted((by_id[key] for key, degree in in_degree.items() if degree > 0), key=rank))
    return ordered, cyclic_ids


@transaction.atomic
def recompute_case(case: Case) -> None:
    """Re-evaluate claim readiness and unblock one action shared by affected claims."""
    claims = list(case.claims.select_for_update().order_by("created_at"))

    open_issues = list(
        case.document_issues.filter(
            status=DocumentIssue.Status.OPEN,
            severity=DocumentIssue.Severity.BLOCKING,
        ).prefetch_related("affected_claims")
    )
    issue_actions: dict[str, Action] = {}
    for issue in open_issues:
        action, _ = Action.objects.get_or_create(
            case=case,
            code=f"resolve:{issue.field_name}",
            defaults={
                "action_type": "resolve_document_issue",
                "title": "Align the name on identity and employment records",
                "description": "Upload a corrected employment service record that matches the confirmed identity name. One correction unblocks EPF settlement and EPS pension.",
                "priority": 1,
                "status": Action.Status.AVAILABLE,
                "source_issue": issue,
            },
        )
        action.source_issue = issue
        action.status = Action.Status.AVAILABLE
        action.save(update_fields=["source_issue", "status", "updated_at"])
        action.affected_claims.set(issue.affected_claims.all())
        issue_actions[issue.field_name] = action

    for action in case.actions.filter(action_type="resolve_document_issue"):
        if action.source_issue_id and action.source_issue.status == DocumentIssue.Status.RESOLVED:
            action.status = Action.Status.COMPLETED
            action.save(update_fields=["status", "updated_at"])

    document_actions: list[Action] = []
    document_instruction = "Upload this document, review its details, then confirm it."
    for document_type, label in REQUIRED_DOCUMENTS:
        verified = case.documents.filter(document_type=document_type, status=Document.Status.VERIFIED).exists()
        action, _ = Action.objects.get_or_create(
            case=case,
            code=f"document:{document_type}",
            defaults={
                "action_type": "verify_required_document",
                "title": f"Upload and confirm {label}",
                "description": document_instruction,
                "priority": 1,
            },
        )
        desired = Action.Status.COMPLETED if verified else Action.Status.AVAILABLE
        if action.description != document_instruction:
            action.description = document_instruction
            action.save(update_fields=["description", "updated_at"])
        if action.status != desired:
            action.status = desired
            action.save(update_fields=["status", "updated_at"])
        action.affected_claims.set(claims)
        document_actions.append(action)

    missing_documents = any(action.status != Action.Status.COMPLETED for action in document_actions)

    for claim in claims:
        previous_status = claim.lifecycle_status
        profile_facts = case.profile.confirmed_facts or {}
        result = evaluate_entitlement(claim.entitlement_code, profile_facts)
        claim.eligibility_status = result.status
        claim.eligibility_reason = result.reason
        claim.official_sources = result.sources
        blockers = list(claim.document_issues.filter(status=DocumentIssue.Status.OPEN, severity=DocumentIssue.Severity.BLOCKING))

        prep, _ = Action.objects.get_or_create(
            case=case,
            code=f"prepare:{claim.entitlement_code}",
            defaults={
                "action_type": PREP_ACTION_TYPE,
                "title": f"Prepare {claim.get_entitlement_code_display()} application draft",
                "description": "Generate a draft using confirmed case facts and documents.",
                "priority": 2,
                "status": Action.Status.AVAILABLE,
            },
        )
        prep.affected_claims.add(claim)
        description = preparation_guidance(case, claim, result, profile_facts, bool(blockers), missing_documents)
        if prep.description != description:
            prep.description = description
            prep.save(update_fields=["description", "updated_at"])
        prerequisite_actions = document_actions + [
            action for action in issue_actions.values() if action.affected_claims.filter(pk=claim.pk).exists()
        ]
        prep.prerequisite_actions.set(prerequisite_actions)

        if result.status == Claim.Eligibility.NOT_ELIGIBLE:
            if claim.lifecycle_status not in {Claim.Status.RESOLVED, Claim.Status.WITHDRAWN}:
                claim.lifecycle_status = Claim.Status.INELIGIBLE
        elif blockers or missing_documents:
            if claim.lifecycle_status != Claim.Status.REJECTED:
                claim.lifecycle_status = Claim.Status.BLOCKED
        elif result.status == Claim.Eligibility.POTENTIAL:
            if claim.lifecycle_status == Claim.Status.REJECTED:
                pending_recovery = case.actions.filter(
                    action_type="rejection_follow_up",
                    affected_claims=claim,
                ).exclude(status=Action.Status.COMPLETED).exists()
                if not pending_recovery:
                    claim.lifecycle_status = Claim.Status.READY
            elif claim.lifecycle_status in {
                Claim.Status.DISCOVERED,
                Claim.Status.BLOCKED,
                Claim.Status.INELIGIBLE,
            }:
                claim.lifecycle_status = Claim.Status.READY
        else:
            if claim.lifecycle_status in {Claim.Status.BLOCKED, Claim.Status.INELIGIBLE}:
                claim.lifecycle_status = Claim.Status.DISCOVERED

        if previous_status == Claim.Status.REJECTED and claim.lifecycle_status == Claim.Status.READY and prep.status == Action.Status.COMPLETED:
            prep.status = Action.Status.BLOCKED
            prep.save(update_fields=["status", "updated_at"])

        claim.save(
            update_fields=[
                "eligibility_status",
                "eligibility_reason",
                "official_sources",
                "lifecycle_status",
                "updated_at",
            ]
        )

    # Compute availability only after all prerequisites have been refreshed.
    actions = list(case.actions.prefetch_related("prerequisite_actions"))
    for action in actions:
        if action.status in {Action.Status.COMPLETED, Action.Status.DISMISSED}:
            continue
        waiting = action.prerequisite_actions.exclude(status=Action.Status.COMPLETED).exists()
        if action.action_type == PREP_ACTION_TYPE:
            claim = action.affected_claims.first()
            unavailable_claim = not claim or claim.eligibility_status != Claim.Eligibility.POTENTIAL or claim.lifecycle_status in {
                Claim.Status.REJECTED,
                Claim.Status.INELIGIBLE,
                Claim.Status.RESOLVED,
                Claim.Status.WITHDRAWN,
            }
            waiting = waiting or unavailable_claim
        next_status = Action.Status.BLOCKED if waiting else Action.Status.AVAILABLE
        if action.status != next_status:
            action.status = next_status
            action.save(update_fields=["status", "updated_at"])

    _, cyclic_ids = ordered_action_graph(list(case.actions.prefetch_related("prerequisite_actions")))
    if cyclic_ids:
        Action.objects.filter(pk__in=cyclic_ids).exclude(
            status__in=[Action.Status.COMPLETED, Action.Status.DISMISSED]
        ).update(status=Action.Status.BLOCKED)
