import uuid

from django.db import models


class ConversationSession(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case_id = models.UUIDField(null=True, blank=True)
    active_claim_id = models.UUIDField(null=True, blank=True)
    preferred_language = models.CharField(max_length=16, default="en")
    confirmed_facts = models.JSONField(default=dict, blank=True)
    missing_field = models.CharField(max_length=128, blank=True, default="")
    next_question = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]


class ConversationTurn(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(
        ConversationSession, on_delete=models.CASCADE, related_name="turns"
    )
    client_turn_id = models.UUIDField(unique=True)
    input_source = models.CharField(max_length=16, default="manual")
    user_text = models.TextField(blank=True, default="")
    detected_intent = models.CharField(max_length=64, blank=True, default="")
    response_text = models.TextField(blank=True, default="")
    response_language = models.CharField(max_length=16, default="en")
    response_payload = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


class PendingConfirmation(models.Model):
    STATUS_PENDING = "pending"
    STATUS_ACCEPTED = "accepted"
    STATUS_DECLINED = "declined"
    STATUS_EXPIRED = "expired"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(
        ConversationSession, on_delete=models.CASCADE, related_name="pending_confirmations"
    )
    case_id = models.UUIDField()
    expected_case_version = models.IntegerField(null=True, blank=True)
    command_payload = models.JSONField(default=dict)
    summary = models.TextField()
    expires_at = models.DateTimeField()
    status = models.CharField(max_length=16, default=STATUS_PENDING)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
