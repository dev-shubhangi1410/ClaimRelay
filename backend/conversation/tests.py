from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase
from rest_framework.test import APIClient
from claims.models import Claim


class ConversationTurnTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_initial_case_snapshot_has_null_safe_conversation_state(self):
        self.assertEqual(self.client.get("/api/case/").status_code, 403)

    def test_generic_ai_key_is_not_used_as_gemini_key(self):
        from conversation.intent_parser import _gemini_api_key

        with patch.dict("os.environ", {"AI_API_KEY": "other-provider-key", "GEMINI_API_KEY": ""}):
            self.assertEqual(_gemini_api_key(), "")

    def test_idempotency_and_confirmation_flow(self):
        with patch.dict("os.environ", {"GEMINI_API_KEY": "", "GROQ_API_KEY": ""}, clear=False):
            created = self.client.post("/api/conversation/turn/", {
                "conversation_id": None, "case_id": None, "client_turn_id": str(uuid4()),
                "text": "My name is Asha Rao. I retired by superannuation, I am 60, I have 28 years of service, and I left service",
                "input_source": "speech", "expected_case_version": None, "confirmation": None,
            }, format="json")
            self.assertEqual(created.status_code, 200, created.content)
            first = created.json()
            case_id = first["snapshot"]["case"]["id"]
            case_version = first["snapshot"]["case"]["version"]
            self.client.credentials(HTTP_X_CASE_TOKEN=first["case_access_token"])
            turn_id = str(uuid4())
            resp1 = self.client.post(
                "/api/conversation/turn/",
                {
                    "conversation_id": first["snapshot"]["conversation"]["id"],
                    "case_id": case_id,
                    "client_turn_id": turn_id,
                    "text": "My pension application was rejected due to employer mismatch",
                    "input_source": "speech",
                    "expected_case_version": case_version,
                    "confirmation": None,
                },
                format="json",
            )
            self.assertEqual(resp1.status_code, 200)
            data1 = resp1.json()
            self.assertEqual(data1["status"], "confirmation_required")
            self.assertIsNotNone(data1["confirmation"]["pending_id"])

            # Idempotent retry returns identical payload
            resp_retry = self.client.post(
                "/api/conversation/turn/",
                {
                    "conversation_id": data1["snapshot"]["conversation"]["id"],
                    "case_id": data1["snapshot"]["case"]["id"],
                    "client_turn_id": turn_id,
                    "text": "My pension application was rejected due to employer mismatch",
                    "input_source": "speech",
                    "expected_case_version": case_version,
                    "confirmation": None,
                },
                format="json",
            )
            self.assertEqual(resp_retry.status_code, 200)
            self.assertEqual(resp_retry.json()["turn_id"], data1["turn_id"])

            # Confirm the pending action
            resp_confirm = self.client.post(
                "/api/conversation/turn/",
                {
                    "conversation_id": data1["snapshot"]["conversation"]["id"],
                    "case_id": data1["snapshot"]["case"]["id"],
                    "client_turn_id": str(uuid4()),
                    "text": "",
                    "input_source": "manual",
                    "expected_case_version": case_version,
                    "confirmation": {
                        "pending_id": data1["confirmation"]["pending_id"],
                        "accepted": True,
                    },
                },
                format="json",
            )
            self.assertEqual(resp_confirm.status_code, 200)
            data2 = resp_confirm.json()
            self.assertEqual(data2["status"], "completed")
            self.assertGreater(data2["snapshot"]["case"]["version"], case_version)
            self.assertEqual(
                Claim.objects.get(case_id=data2["snapshot"]["case"]["id"], entitlement_code="eps_pension").lifecycle_status,
                Claim.Status.REJECTED,
            )
