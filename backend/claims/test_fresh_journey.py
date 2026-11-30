"""Acceptance journey from a blank database with local voice parsing and mocked OCR."""

import os
import tempfile
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pymupdf
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from claims.management.commands.seed_retirement import make_synthetic_pdf
from claims.models import Case, Document, UserProfile


class FreshCaseJourneyTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.media_tmp = tempfile.TemporaryDirectory(prefix="claimrelay-fresh-")
        cls.media_override = override_settings(MEDIA_ROOT=Path(cls.media_tmp.name))
        cls.media_override.enable()

    @classmethod
    def tearDownClass(cls):
        cls.media_override.disable()
        cls.media_tmp.cleanup()
        super().tearDownClass()

    def setUp(self):
        self.client = APIClient()

    def turn(self, text, snapshot=None, confirmation=None):
        return self.client.post("/api/conversation/turn/", {
            "conversation_id": snapshot["conversation"]["id"] if snapshot else None,
            "case_id": snapshot["case"]["id"] if snapshot else None,
            "client_turn_id": str(uuid4()),
            "text": text,
            "input_source": "speech",
            "expected_case_version": snapshot["case"]["version"] if snapshot else None,
            "confirmation": confirmation,
        }, format="json")

    @staticmethod
    def fields(name):
        return {"full_name": {"value": name, "page": 1, "evidence_quote": f"Name: {name}", "confidence": 0.99, "source": "mock"}}

    @patch.dict(os.environ, {"GEMINI_API_KEY": "", "GROQ_API_KEY": ""})
    @patch("claims.documents._extract_with_fallback")
    def test_first_run_to_rejection_and_pending_summary(self, extract):
        self.assertEqual(Case.objects.count(), 0)
        created = self.turn("My name is Asha Rao. I retired by superannuation, I am 60, I have 28 years of service, and I left service")
        self.assertEqual(created.status_code, 200, created.content)
        first = created.json()
        snapshot = first["snapshot"]
        self.assertEqual(UserProfile.objects.count(), 1)
        self.assertEqual(Case.objects.count(), 1)
        self.assertEqual(snapshot["profile"]["display_name"], "Asha Rao")
        self.assertEqual(snapshot["profile"]["confirmed_facts"]["eps_eligible_service_years"], 28)
        self.assertEqual(len(snapshot["claims"]), 2)
        self.assertTrue(all(claim["lifecycle_status"] == "BLOCKED" for claim in snapshot["claims"]))
        self.assertEqual(len([a for a in snapshot["actions"] if a["type"] == "verify_required_document"]), 2)

        case_id = snapshot["case"]["id"]
        self.assertEqual(self.client.get(f"/api/case/?case_id={case_id}").status_code, 403)
        self.client.credentials(HTTP_X_CASE_TOKEN=first["case_access_token"])
        self.assertEqual(self.client.get(f"/api/case/?case_id={case_id}").status_code, 200)
        self.assertEqual(self.client.get(f"/api/claims/{snapshot['claims'][0]['id']}/export/").status_code, 409)

        def upload(kind, name):
            extract.return_value = (self.fields(name), "mock")
            file = make_synthetic_pdf(kind, [f"Name: {name}"])
            from django.core.files.uploadedfile import SimpleUploadedFile
            response = self.client.post("/api/documents/upload/", {
                "case_id": case_id,
                "document_type": kind,
                "external_processing_consent": "true",
                "file": SimpleUploadedFile(f"{kind}.pdf", file, content_type="application/pdf"),
            }, format="multipart")
            self.assertEqual(response.status_code, 201, response.content)
            document_id = response.json()["document"]["id"]
            confirmed = self.client.post(f"/api/documents/{document_id}/confirm/", {"confirm_extracted_fields": True}, format="json")
            self.assertEqual(confirmed.status_code, 200, confirmed.content)
            return confirmed.json()["snapshot"]

        snapshot = upload(Document.DocumentType.IDENTITY_PROOF, "Asha Rao")
        self.assertTrue(all(c["lifecycle_status"] == "BLOCKED" for c in snapshot["claims"]), snapshot)
        snapshot = upload(Document.DocumentType.SERVICE_RECORD, "Asha R. Rao")
        issue = next(i for i in snapshot["document_issues"] if i["field"] == "name_mismatch")
        self.assertEqual(issue["resolution_status"], "OPEN")
        self.assertEqual(len(issue["affected_claim_ids"]), 2)
        snapshot = upload(Document.DocumentType.SERVICE_RECORD, "Asha Rao")
        issue = next(i for i in snapshot["document_issues"] if i["field"] == "name_mismatch")
        self.assertEqual(issue["resolution_status"], "RESOLVED")
        self.assertTrue(all(c["lifecycle_status"] == "READY" for c in snapshot["claims"]))
        self.assertTrue(all(a["status"] == "DONE" for a in snapshot["actions"] if a["type"] == "verify_required_document"))

        epf = next(c for c in snapshot["claims"] if c["entitlement_code"] == "epf_settlement")
        exported = self.client.get(f"/api/claims/{epf['id']}/export/")
        self.assertEqual(exported.status_code, 200, exported.content[:200])
        pdf = pymupdf.open(stream=exported.content, filetype="pdf")
        pdf_text = " ".join(page.get_text() for page in pdf)
        pdf.close()
        self.assertIn("Asha Rao", pdf_text)
        self.assertNotIn("synthetic ClaimRelay demo case", pdf_text)

        snapshot = self.client.get(f"/api/case/?case_id={case_id}").json()
        reported = self.turn("My EPF claim was rejected due to a service record name mismatch", snapshot)
        self.assertEqual(reported.status_code, 200, reported.content)
        self.assertEqual(reported.json()["status"], "confirmation_required")
        pending_id = reported.json()["confirmation"]["pending_id"]
        confirmed = self.turn("", reported.json()["snapshot"], {"pending_id": pending_id, "accepted": True})
        self.assertEqual(confirmed.status_code, 200, confirmed.content)
        snapshot = confirmed.json()["snapshot"]
        self.assertEqual(next(c for c in snapshot["claims"] if c["id"] == epf["id"])["lifecycle_status"], "REJECTED")
        summary = self.turn("What remains pending?", snapshot)
        self.assertEqual(summary.status_code, 200, summary.content)
        self.assertIn("pending actions", summary.json()["response_text"])

    @patch.dict(os.environ, {"GEMINI_API_KEY": "", "GROQ_API_KEY": ""})
    def test_case_token_does_not_open_another_case(self):
        first = self.turn("I retired by superannuation and left service").json()
        second = self.turn("I retired by superannuation and left service").json()
        self.client.credentials(HTTP_X_CASE_TOKEN=first["case_access_token"])
        other_id = second["snapshot"]["case"]["id"]
        self.assertEqual(self.client.get(f"/api/case/?case_id={other_id}").status_code, 403)
        self.assertEqual(self.client.post("/api/conversation/turn/", {
            "client_turn_id": str(uuid4()), "case_id": other_id, "text": "What remains?",
        }, format="json").status_code, 403)

    @patch.dict(os.environ, {"GEMINI_API_KEY": "", "GROQ_API_KEY": ""})
    def test_short_spoken_answers_fill_confirmed_facts(self):
        first = self.turn("I retired").json()
        self.client.credentials(HTTP_X_CASE_TOKEN=first["case_access_token"])
        snapshot = first["snapshot"]
        self.assertEqual(snapshot["conversation"]["next_question"], "What is your full name?")
        for spoken, field, value in (
            ("Asha Rao", "full_name", "Asha Rao"),
            ("sixty", "age_years", 60),
            ("28 years.", "eps_eligible_service_years", 28),
            ("yes", "left_service", True),
            ("superannuation", "retirement_reason", "superannuation"),
        ):
            response = self.turn(spoken, snapshot)
            self.assertEqual(response.status_code, 200, response.content)
            snapshot = response.json()["snapshot"]
            self.assertEqual(snapshot["profile"]["confirmed_facts"][field], value)
        self.assertIsNone(snapshot["conversation"]["next_question"])
        self.assertTrue(all(c["eligibility_status"] == "POTENTIALLY_ELIGIBLE" for c in snapshot["claims"]))
        self.assertIn("open Documents", response.json()["response_text"])

    @patch.dict(os.environ, {"GEMINI_API_KEY": "", "GROQ_API_KEY": ""})
    def test_unclear_service_answer_gets_plain_language_retry(self):
        first = self.turn("My name is Asha Rao. I retired by superannuation, I am sixty, and I left service").json()
        self.client.credentials(HTTP_X_CASE_TOKEN=first["case_access_token"])
        snapshot = first["snapshot"]
        self.assertEqual(snapshot["profile"]["confirmed_facts"]["age_years"], 60)
        self.assertEqual(snapshot["conversation"]["next_question"], "How many years of service did you complete? For example, 28 years.")
        unclear = self.turn("a lot of years", snapshot)
        self.assertEqual(unclear.status_code, 200, unclear.content)
        self.assertEqual(unclear.json()["status"], "clarification_required")
        self.assertIn("for example 28 years", unclear.json()["response_text"])
        answer = self.turn("28 years.", unclear.json()["snapshot"])
        self.assertEqual(answer.status_code, 200, answer.content)
        self.assertEqual(answer.json()["snapshot"]["profile"]["confirmed_facts"]["eps_eligible_service_years"], 28)

    @patch.dict(os.environ, {"GEMINI_API_KEY": "", "GROQ_API_KEY": ""})
    @patch("claims.documents._extract_with_fallback", return_value=({}, "mock"))
    def test_unreadable_required_document_cannot_be_confirmed(self, _extract):
        created = self.turn("I retired").json()
        case_id = created["snapshot"]["case"]["id"]
        self.client.credentials(HTTP_X_CASE_TOKEN=created["case_access_token"])
        from django.core.files.uploadedfile import SimpleUploadedFile
        response = self.client.post("/api/documents/upload/", {
            "case_id": case_id, "document_type": "identity_proof",
            "external_processing_consent": "true",
            "file": SimpleUploadedFile("identity.pdf", make_synthetic_pdf("Identity", ["Unreadable"]), content_type="application/pdf"),
        }, format="multipart")
        self.assertEqual(response.status_code, 201, response.content)
        document_id = response.json()["document"]["id"]
        confirmed = self.client.post(f"/api/documents/{document_id}/confirm/", {"confirm_extracted_fields": True}, format="json")
        self.assertEqual(confirmed.status_code, 409)
        self.assertEqual(confirmed.json()["error"]["code"], "DOCUMENT_FIELD_REQUIRED")
        self.assertTrue(all(c["lifecycle_status"] == "BLOCKED" for c in confirmed.json()["snapshot"]["claims"]))

    @patch.dict(os.environ, {"GEMINI_API_KEY": "", "GROQ_API_KEY": ""})
    def test_invalid_onboarding_does_not_create_a_case(self):
        response = self.turn("I retired and I am 150")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["error"]["code"], "INVALID_FACTS")
        self.assertIsNone(response.json()["snapshot"])
        self.assertEqual(Case.objects.count(), 0)
