import os
from io import StringIO
from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

from claims.models import Case, Claim, Document
from claims.planning import recompute_case


class DemoModeTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def create_real_case(self, text):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "", "GROQ_API_KEY": ""}):
            response = self.client.post("/api/conversation/turn/", {
                "conversation_id": None, "case_id": None,
                "client_turn_id": str(uuid4()), "text": text,
                "input_source": "manual", "expected_case_version": None,
                "confirmation": None,
            }, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    @patch.dict(os.environ, {"GEMINI_API_KEY": "", "GROQ_API_KEY": "", "SARVAM_API_KEY": ""})
    def test_seed_is_idempotent_and_reset_preserves_real_case(self):
        first = self.client.post("/api/demo/start/")
        self.assertEqual(first.status_code, 200, first.content)
        data = first.json()
        demo_id = data["snapshot"]["case"]["id"]
        self.assertTrue(data["snapshot"]["case"]["is_demo"])
        self.assertEqual(len(data["snapshot"]["claims"]), 2)
        self.assertEqual(len(data["snapshot"]["documents"]), 3)
        self.assertEqual(len([i for i in data["snapshot"]["document_issues"] if i["resolution_status"] == "OPEN"]), 1)
        self.assertGreaterEqual(len(data["snapshot"]["timeline"]), 2)

        other_demo = self.client.post("/api/demo/start/").json()
        other_demo_id = other_demo["snapshot"]["case"]["id"]
        self.assertNotEqual(other_demo_id, demo_id)
        self.assertEqual(len([i for i in other_demo["snapshot"]["document_issues"] if i["resolution_status"] == "OPEN"]), 1)

        output = StringIO()
        call_command("seed_demo", stdout=output)
        seeded_id = str(Case.objects.get(demo_key="retirement").id)
        call_command("seed_demo", stdout=StringIO())
        self.assertEqual(Case.objects.filter(demo_key="retirement").count(), 1)
        self.assertEqual(str(Case.objects.get(demo_key="retirement").id), seeded_id)
        self.assertNotIn(seeded_id, {demo_id, other_demo_id})

        real = self.create_real_case("My name is Asha Rao. I retired by superannuation, I am 60, I have 28 years of service, and I left service")
        real_id = real["snapshot"]["case"]["id"]
        self.assertNotEqual(real_id, demo_id)
        self.assertFalse(real["snapshot"]["case"]["is_demo"])
        self.client.credentials(HTTP_X_CASE_TOKEN=data["case_access_token"])
        correction = self.client.post("/api/demo/correct-service/")
        self.assertEqual(correction.status_code, 200, correction.content)
        corrected = correction.json()["snapshot"]
        self.assertTrue(all(i["resolution_status"] == "RESOLVED" for i in corrected["document_issues"]))
        self.assertTrue(all(c["lifecycle_status"] == "READY" for c in corrected["claims"]))
        self.assertEqual(Case.objects.get(pk=other_demo_id).version, other_demo["snapshot"]["case"]["version"])
        self.assertEqual(len([i for i in self.client.post("/api/demo/start/").json()["snapshot"]["document_issues"] if i["resolution_status"] == "OPEN"]), 1)
        call_command("seed_demo", stdout=StringIO())
        self.assertEqual(Case.objects.get(pk=demo_id).version, corrected["case"]["version"])
        self.assertEqual(self.client.get(f"/api/claims/{corrected['claims'][0]['id']}/export/").status_code, 200)
        again = self.client.post("/api/demo/correct-service/")
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.json()["snapshot"]["case"]["version"], corrected["case"]["version"] + 1)

        reset = self.client.post("/api/demo/reset/")
        self.assertEqual(reset.status_code, 200, reset.content)
        reset_data = reset.json()
        self.assertNotEqual(reset_data["snapshot"]["case"]["id"], demo_id)
        self.assertEqual(Case.objects.get(pk=other_demo_id).version, other_demo["snapshot"]["case"]["version"])
        self.assertEqual(Case.objects.filter(demo_key="retirement").count(), 1)
        self.assertTrue(Case.objects.filter(pk=real_id, demo_key__isnull=True).exists())
        self.assertEqual(Claim.objects.filter(case_id=real_id).count(), 2)
        self.assertEqual(self.client.get(f"/api/case/?case_id={real_id}").status_code, 403)
        self.client.credentials(HTTP_X_CASE_TOKEN=real["case_access_token"])
        self.assertEqual(self.client.get(f"/api/case/?case_id={real_id}").status_code, 200)
        self.assertEqual(self.client.post("/api/demo/reset/").status_code, 403)
        current_demo_id = reset_data["snapshot"]["case"]["id"]
        call_command("seed_demo", "--reset", stdout=StringIO())
        self.assertNotEqual(str(Case.objects.get(demo_key="retirement").id), seeded_id)
        self.assertTrue(Case.objects.filter(pk=current_demo_id).exists())
        self.assertTrue(Case.objects.filter(pk=other_demo_id).exists())
        self.assertTrue(Case.objects.filter(pk=real_id).exists())

    def test_blocked_eps_action_and_voice_explain_exact_missing_fact(self):
        real = self.create_real_case("My name is Asha Rao. I retired by superannuation, I am 60, and I left service")
        case = Case.objects.get(pk=real["snapshot"]["case"]["id"])
        for kind in (Document.DocumentType.IDENTITY_PROOF, Document.DocumentType.SERVICE_RECORD):
            fields = {"full_name": {"value": "Asha Rao"}}
            if kind == Document.DocumentType.SERVICE_RECORD:
                fields["eps_eligible_service_years"] = {"value": "28"}
            Document.objects.create(case=case, document_type=kind, original_filename=f"{kind}.pdf", file=f"{kind}.pdf", mime_type="application/pdf", size_bytes=1, status=Document.Status.VERIFIED, extracted_fields=fields)
        recompute_case(case)
        eps = case.claims.get(entitlement_code=Claim.Entitlement.EPS_PENSION)
        prep = case.actions.get(code="prepare:eps_pension")
        self.assertEqual(prep.status, "blocked")
        self.assertIn("28 years", prep.description)
        self.assertIn("confirm", prep.description)
        prep.description = "Generate a draft using confirmed case facts and documents."
        prep.save(update_fields=["description"])

        self.client.credentials(HTTP_X_CASE_TOKEN=real["case_access_token"])
        refreshed = self.client.get(f"/api/case/?case_id={case.id}").json()
        eps_action = next(a for a in refreshed["actions"] if a["code"] == "prepare:eps_pension")
        self.assertIn("28 years", eps_action["description"])
        with patch.dict(os.environ, {"GEMINI_API_KEY": "", "GROQ_API_KEY": ""}):
            explained = self.client.post("/api/conversation/turn/", {
                "conversation_id": None, "case_id": str(case.id),
                "client_turn_id": str(uuid4()), "text": "Why is EPS blocked?",
                "input_source": "manual", "expected_case_version": case.version,
                "confirmation": None,
            }, format="json")
            self.assertEqual(explained.status_code, 200, explained.content)
            self.assertIn("years of eligible EPS service", explained.json()["response_text"])
            self.assertIn("28 years", explained.json()["response_text"])
            answer = self.client.post("/api/conversation/turn/", {
                "conversation_id": explained.json()["snapshot"]["conversation"]["id"],
                "case_id": str(case.id), "client_turn_id": str(uuid4()),
                "text": "My eligible EPS service is 28 years", "input_source": "speech",
                "expected_case_version": case.version, "confirmation": None,
            }, format="json")
        self.assertEqual(answer.status_code, 200, answer.content)
        self.assertEqual(answer.json()["snapshot"]["profile"]["confirmed_facts"]["eps_eligible_service_years"], 28)
        self.assertEqual(Claim.objects.get(pk=eps.id).eligibility_status, Claim.Eligibility.POTENTIAL)
