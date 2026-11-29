import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="ConversationSession",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("case_id", models.UUIDField(blank=True, null=True)),
                ("active_claim_id", models.UUIDField(blank=True, null=True)),
                ("preferred_language", models.CharField(default="en", max_length=16)),
                ("confirmed_facts", models.JSONField(blank=True, default=dict)),
                ("missing_field", models.CharField(blank=True, default="", max_length=128)),
                ("next_question", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"ordering": ["-updated_at"]},
        ),
        migrations.CreateModel(
            name="PendingConfirmation",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("case_id", models.UUIDField()),
                ("expected_case_version", models.IntegerField(blank=True, null=True)),
                ("command_payload", models.JSONField(default=dict)),
                ("summary", models.TextField()),
                ("expires_at", models.DateTimeField()),
                ("status", models.CharField(default="pending", max_length=16)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "session",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="pending_confirmations",
                        to="conversation.conversationsession",
                    ),
                ),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="ConversationTurn",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("client_turn_id", models.UUIDField(unique=True)),
                ("input_source", models.CharField(default="manual", max_length=16)),
                ("user_text", models.TextField(blank=True, default="")),
                ("detected_intent", models.CharField(blank=True, default="", max_length=64)),
                ("response_text", models.TextField(blank=True, default="")),
                ("response_language", models.CharField(default="en", max_length=16)),
                ("response_payload", models.JSONField(default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "session",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="turns",
                        to="conversation.conversationsession",
                    ),
                ),
            ],
            options={"ordering": ["created_at"]},
        ),
    ]
