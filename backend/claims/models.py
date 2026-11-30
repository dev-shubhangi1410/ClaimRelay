import secrets
import uuid

from django.db import models


def generate_case_access_token() -> str:
    return secrets.token_urlsafe(32)


class UserProfile(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    display_name = models.CharField(max_length=160)
    preferred_language = models.CharField(max_length=12, default="en")
    confirmed_facts = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Case(models.Model):
    class EventType(models.TextChoices):
        RETIREMENT = "retirement", "Retirement"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        COMPLETE = "complete", "Complete"
        ARCHIVED = "archived", "Archived"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    access_token = models.CharField(max_length=64, default=generate_case_access_token, unique=True, editable=False)
    demo_key = models.CharField(max_length=32, unique=True, null=True, blank=True, editable=False)
    profile = models.ForeignKey(UserProfile, on_delete=models.CASCADE, related_name="cases")
    event_type = models.CharField(max_length=32, choices=EventType.choices)
    lifecycle_status = models.CharField(max_length=24, choices=Status.choices, default=Status.OPEN)
    facts = models.JSONField(default=dict, blank=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class Claim(models.Model):
    class Entitlement(models.TextChoices):
        EPF_SETTLEMENT = "epf_settlement", "EPF final settlement"
        EPS_PENSION = "eps_pension", "EPS monthly pension"

    class Eligibility(models.TextChoices):
        POTENTIAL = "potentially_eligible", "Potentially eligible"
        NEEDS_INFO = "additional_information_required", "Additional information required"
        NOT_ELIGIBLE = "ineligible", "Ineligible"

    class Status(models.TextChoices):
        DISCOVERED = "discovered", "Discovered"
        BLOCKED = "blocked", "Blocked"
        READY = "ready", "Ready"
        APPLICATION_PREPARED = "application_prepared", "Application prepared"
        SUBMITTED = "submitted", "Submitted"
        UNDER_REVIEW = "under_review", "Under review"
        RESOLVED = "resolved", "Resolved"
        REJECTED = "rejected", "Rejected"
        INELIGIBLE = "ineligible", "Ineligible"
        WITHDRAWN = "withdrawn", "Withdrawn"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="claims")
    entitlement_code = models.CharField(max_length=40, choices=Entitlement.choices)
    eligibility_status = models.CharField(max_length=40, choices=Eligibility.choices, default=Eligibility.NEEDS_INFO)
    lifecycle_status = models.CharField(max_length=32, choices=Status.choices, default=Status.DISCOVERED)
    display_title = models.CharField(max_length=160)
    institution = models.CharField(max_length=160, default="Employees' Provident Fund Organisation")
    eligibility_reason = models.TextField(blank=True)
    official_sources = models.JSONField(default=list, blank=True)
    rejection_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["case", "entitlement_code"], name="unique_case_entitlement")]


class Document(models.Model):
    class DocumentType(models.TextChoices):
        IDENTITY_PROOF = "identity_proof", "Identity proof"
        SERVICE_RECORD = "service_record", "Employment service record"
        RETIREMENT_ORDER = "retirement_order", "Retirement order"
        CORRECTION_PROOF = "correction_proof", "Correction proof"

    class Status(models.TextChoices):
        UPLOADED = "uploaded", "Uploaded"
        AWAITING_REVIEW = "awaiting_review", "Awaiting review"
        VERIFIED = "verified", "Verified by user"
        EXTRACTION_FAILED = "extraction_failed", "Extraction failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="documents")
    document_type = models.CharField(max_length=32, choices=DocumentType.choices)
    original_filename = models.CharField(max_length=255)
    file = models.FileField(upload_to="claims/%Y/%m/")
    mime_type = models.CharField(max_length=100)
    size_bytes = models.PositiveIntegerField()
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.UPLOADED)
    extraction_provider = models.CharField(max_length=32, blank=True)
    extraction_error = models.CharField(max_length=80, blank=True)
    extracted_fields = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class DocumentIssue(models.Model):
    class Severity(models.TextChoices):
        BLOCKING = "blocking", "Blocking"
        REVIEW = "review", "Review"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        RESOLVED = "resolved", "Resolved"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="document_issues")
    field_name = models.CharField(max_length=64)
    severity = models.CharField(max_length=16, choices=Severity.choices)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OPEN)
    description = models.CharField(max_length=300)
    detected_values = models.JSONField(default=dict, blank=True)
    documents = models.ManyToManyField(Document, related_name="issues", blank=True)
    affected_claims = models.ManyToManyField(Claim, related_name="document_issues", blank=True)
    resolution_document = models.ForeignKey(Document, null=True, blank=True, on_delete=models.SET_NULL, related_name="resolved_issues")
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["case", "field_name", "status"], condition=models.Q(status="open"), name="unique_open_issue_per_case_field")]


class Action(models.Model):
    class Status(models.TextChoices):
        BLOCKED = "blocked", "Blocked"
        AVAILABLE = "available", "Available"
        COMPLETED = "completed", "Completed"
        DISMISSED = "dismissed", "Dismissed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="actions")
    code = models.CharField(max_length=80)
    action_type = models.CharField(max_length=48)
    title = models.CharField(max_length=180)
    description = models.CharField(max_length=400, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.AVAILABLE)
    priority = models.PositiveSmallIntegerField(default=3)
    deadline = models.DateField(null=True, blank=True)
    prerequisite_actions = models.ManyToManyField("self", symmetrical=False, blank=True, related_name="dependent_actions")
    affected_claims = models.ManyToManyField(Claim, related_name="actions", blank=True)
    source_issue = models.ForeignKey(DocumentIssue, null=True, blank=True, on_delete=models.SET_NULL, related_name="actions")
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["case", "code"], name="unique_case_action_code")]


class ApplicationDraft(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    claim = models.ForeignKey(Claim, on_delete=models.CASCADE, related_name="application_drafts")
    revision = models.PositiveSmallIntegerField(default=1)
    content = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-revision"]
        constraints = [models.UniqueConstraint(fields=["claim", "revision"], name="unique_claim_draft_revision")]


class TimelineEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="timeline")
    claim = models.ForeignKey(Claim, null=True, blank=True, on_delete=models.SET_NULL, related_name="timeline")
    event_type = models.CharField(max_length=64)
    summary = models.CharField(max_length=400)
    source = models.CharField(max_length=32, default="system")
    metadata = models.JSONField(default=dict, blank=True)
    occurred_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["occurred_at", "id"]


class DomainOperation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="domain_operations")
    idempotency_key = models.UUIDField()
    command_hash = models.CharField(max_length=64)
    result = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["case", "idempotency_key"], name="unique_case_idempotency_key")]
