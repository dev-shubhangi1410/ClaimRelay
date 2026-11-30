import json
import tempfile
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
import os

from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from .contracts import ActorContext, GetBlockers, PrepareApplication, ReportRejection, ResolveAction, UpdateConfirmedFacts
from .access import issue_case_token
from .domain import execute_intent
from .eligibility import evaluate_entitlement
from .models import Action, ApplicationDraft, Case, Claim, Document, DocumentIssue
from .management.commands.seed_retirement import seed_case
from .planning import recompute_case
from .snapshots import case_snapshot


class EligibilityRuleTests(SimpleTestCase):
    def test_eps_pension_uses_58_year_and_10_year_thresholds(self):
        result = evaluate_entitlement(
            Claim.Entitlement.EPS_PENSION,
            {"age_years": 58, "eps_eligible_service_years": 10, "left_service": True},
        )
        self.assertEqual(result.status, Claim.Eligibility.POTENTIAL)
        self.assertIn("EPFO", result.reason)

    def test_eps_missing_facts_remain_unknown(self):
        result = evaluate_entitlement(Claim.Entitlement.EPS_PENSION, {"age_years": 60})
        self.assertEqual(result.status, Claim.Eligibility.NEEDS_INFO)

    def test_epf_retirement_screen_requires_age_and_left_service(self):
        result = evaluate_entitlement(
            Claim.Entitlement.EPF_SETTLEMENT,
            {"age_years": 60, "left_service": True, "retirement_reason": "superannuation"},
        )
        self.assertEqual(result.status, Claim.Eligibility.POTENTIAL)
        missing = evaluate_entitlement(Claim.Entitlement.EPF_SETTLEMENT, {"retirement_reason": "superannuation"})
        self.assertEqual(missing.status, Claim.Eligibility.NEEDS_INFO)


class ClaimWorkflowTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.media_tmp = tempfile.TemporaryDirectory(prefix="claimrelay-test-media-")
        cls.override = override_settings(MEDIA_ROOT=Path(cls.media_tmp.name))
        cls.override.enable()

    @classmethod
    def tearDownClass(cls):
        cls.override.disable()
        cls.media_tmp.cleanup()
        super().tearDownClass()

    @classmethod
    def setUpTestData(cls):
        cls.case = seed_case()

    def setUp(self):
        self.client = APIClient()
        self.client.credentials(HTTP_X_CASE_TOKEN=issue_case_token(self.case.id))
        self.provider_order = patch.dict(os.environ, {"AI_PROVIDER": "gemini"})
        self.provider_order.start()
        self.addCleanup(self.provider_order.stop)

    def test_seed_has_two_blocked_claims_and_one_shared_prerequisite(self):
        snapshot = self.client.get(f"/api/case/?case_id={self.case.id}").json()
        self.assertEqual(len(snapshot["claims"]), 2)
        self.assertTrue(all(claim["lifecycle_status"] == "BLOCKED" for claim in snapshot["claims"]))
        shared = [action for action in snapshot["actions"] if action["code"] == "resolve:name_mismatch"]
        self.assertEqual(len(shared), 1)
        self.assertEqual(len(shared[0]["affected_claim_ids"]), 2)
        self.assertEqual(len(snapshot["documents"]), 3)

    @patch.dict(os.environ, {"GEMINI_API_KEY": "test-key", "GROQ_API_KEY": ""})
    @patch("claims.documents._extract_with_gemini")
    def test_corrected_service_record_resolves_both_claims_and_exports_pdf(self, extract):
        extract.return_value = {
            "full_name": {
                "value": "Arjun Kumar",
                "page": 1,
                "evidence_quote": "Name: Arjun Kumar",
                "confidence": 0.99,
                "source": "gemini",
            },
            "eligible_service_years": {
                "value": "28",
                "page": 1,
                "evidence_quote": "Eligible service: 28 years",
                "confidence": 0.98,
                "source": "gemini",
            },
        }
        response = self.client.post(
            "/api/documents/upload/",
            {
                "case_id": str(self.case.id),
                "document_type": Document.DocumentType.SERVICE_RECORD,
                "external_processing_consent": "true",
                "file": self._synthetic_pdf("corrected-service.pdf"),
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, 201, response.content)
        document_id = response.json()["document"]["id"]
        self.assertEqual(response.json()["document"]["verification_status"], "AWAITING_REVIEW")
        self.assertTrue(extract.called)

        confirmed = self.client.post(
            f"/api/documents/{document_id}/confirm/",
            {"confirm_extracted_fields": True},
            format="json",
        )
        self.assertEqual(confirmed.status_code, 200, confirmed.content)
        snapshot = confirmed.json()["snapshot"]
        issue = next(item for item in snapshot["document_issues"] if item["field"] == "name_mismatch")
        self.assertEqual(issue["resolution_status"], "RESOLVED")
        self.assertTrue(all(item["lifecycle_status"] == "READY" for item in snapshot["claims"]))
        self.assertEqual(len([a for a in snapshot["actions"] if a["code"] == "resolve:name_mismatch" and a["status"] == "DONE"]), 1)

        claim_id = snapshot["claims"][0]["id"]
        exported = self.client.get(f"/api/claims/{claim_id}/export/")
        self.assertEqual(exported.status_code, 200, exported.content[:300])
        self.assertEqual(exported["Content-Type"], "application/pdf")
        self.assertTrue(exported.content.startswith(b"%PDF"))
        self.assertEqual(ApplicationDraft.objects.filter(claim_id=claim_id).count(), 1)

        rejection = execute_intent(
            actor=ActorContext(profile_id=self.case.profile_id),
            case_id=self.case.id,
            command=ReportRejection(claim_id=Claim.objects.get(pk=claim_id).id, reason="Name mismatch in service record"),
            idempotency_key=uuid4(),
            expected_case_version=Case.objects.get(pk=self.case.id).version,
        )
        self.assertIsNone(rejection.error)
        refreshed = Case.objects.get(pk=self.case.id)
        rejected_claim = Claim.objects.get(pk=claim_id)
        self.assertEqual(rejected_claim.lifecycle_status, Claim.Status.REJECTED)
        recovery = refreshed.actions.get(action_type="rejection_follow_up", affected_claims=rejected_claim, status=Action.Status.AVAILABLE)
        resolved = execute_intent(
            actor=ActorContext(profile_id=self.case.profile_id),
            case_id=self.case.id,
            command=ResolveAction(action_id=recovery.id),
            idempotency_key=uuid4(),
            expected_case_version=refreshed.version,
        )
        self.assertIsNone(resolved.error)
        self.assertEqual(Claim.objects.get(pk=claim_id).lifecycle_status, Claim.Status.READY)

    def test_confirmed_facts_recompute_rules_and_reject_untyped_values(self):
        result = execute_intent(
            actor=ActorContext(profile_id=self.case.profile_id),
            case_id=self.case.id,
            command=UpdateConfirmedFacts(facts={"eps_eligible_service_years": 8}),
            idempotency_key=uuid4(),
            expected_case_version=self.case.version,
        )
        self.assertIsNone(result.error)
        eps = next(claim for claim in result.snapshot["claims"] if claim["entitlement_code"] == Claim.Entitlement.EPS_PENSION)
        self.assertEqual(eps["eligibility_status"], Claim.Eligibility.NOT_ELIGIBLE)

        bad = execute_intent(
            actor=ActorContext(profile_id=self.case.profile_id),
            case_id=self.case.id,
            command=UpdateConfirmedFacts(facts={"age_years": "sixty"}),
            idempotency_key=uuid4(),
            expected_case_version=Case.objects.get(pk=self.case.id).version,
        )
        self.assertEqual(bad.error["code"], "INVALID_FACTS")

    def test_planner_surfaces_cycles_and_keeps_cyclic_actions_blocked(self):
        first = Action.objects.create(case=self.case, code="cycle:first", action_type="test", title="First", priority=1)
        second = Action.objects.create(case=self.case, code="cycle:second", action_type="test", title="Second", priority=2)
        first.prerequisite_actions.add(second)
        second.prerequisite_actions.add(first)
        recompute_case(self.case)
        snapshot = case_snapshot(self.case)
        self.assertEqual(snapshot["planning_errors"][0]["code"], "DEPENDENCY_CYCLE")
        cyclic = [item for item in snapshot["actions"] if item["code"].startswith("cycle:")]
        self.assertTrue(all(item["status"] == Action.Status.BLOCKED for item in cyclic))

    @patch("claims.documents._extract_with_gemini")
    def test_domain_command_is_idempotent_and_rejects_stale_versions(self, _extract):
        claim = self.case.claims.get(entitlement_code=Claim.Entitlement.EPS_PENSION)
        key = uuid4()
        result = execute_intent(
            actor=ActorContext(profile_id=self.case.profile_id),
            case_id=self.case.id,
            command=ReportRejection(claim_id=claim.id, reason="Missing service record"),
            idempotency_key=key,
            expected_case_version=self.case.version,
        )
        self.assertEqual(result.outcome, "applied")
        version_after = Case.objects.get(pk=self.case.id).version
        retry = execute_intent(
            actor=ActorContext(profile_id=self.case.profile_id),
            case_id=self.case.id,
            command=ReportRejection(claim_id=claim.id, reason="Missing service record"),
            idempotency_key=key,
            expected_case_version=self.case.version,
        )
        self.assertEqual(retry.as_dict(), result.as_dict())
        self.assertEqual(Case.objects.get(pk=self.case.id).version, version_after)

        stale = execute_intent(
            actor=ActorContext(profile_id=self.case.profile_id),
            case_id=self.case.id,
            command=GetBlockers(claim_id=claim.id),
            idempotency_key=uuid4(),
            expected_case_version=self.case.version,
        )
        self.assertEqual(stale.error["code"], "STALE_CASE_VERSION")

    def test_document_upload_requires_external_processing_consent(self):
        before = Document.objects.filter(case=self.case).count()
        response = self.client.post(
            "/api/documents/upload/",
            {
                "case_id": str(self.case.id),
                "document_type": Document.DocumentType.SERVICE_RECORD,
                "external_processing_consent": "false",
                "file": self._synthetic_pdf("not-sent.pdf"),
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], "EXTERNAL_PROCESSING_CONSENT_REQUIRED")
        self.assertEqual(Document.objects.filter(case=self.case).count(), before)

    @patch.dict(os.environ, {"GEMINI_API_KEY": "", "GROQ_API_KEY": ""})
    def test_missing_gemini_key_keeps_app_startable_and_reports_provider_unavailable(self):
        response = self.client.post(
            "/api/documents/upload/",
            {
                "case_id": str(self.case.id),
                "document_type": Document.DocumentType.SERVICE_RECORD,
                "external_processing_consent": "true",
                "file": self._synthetic_pdf("key-not-set.pdf"),
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error"]["code"], "PROVIDER_UNAVAILABLE")
        self.assertIn("key not set", response.json()["error"]["message"].lower())
        self.assertEqual(Document.objects.filter(case=self.case, extraction_error="PROVIDER_UNAVAILABLE").count(), 1)

    @patch("google.genai.Client")
    def test_gemini_adapter_requests_json_and_preserves_field_provenance(self, client_factory):
        from claims.documents import _extract_with_gemini

        client = client_factory.return_value
        client.models.generate_content.return_value.text = json.dumps(
            {
                "fields": {
                    "full_name": {
                        "value": "Arjun Kumar",
                        "page": 1,
                        "evidence_quote": "Name: Arjun Kumar",
                        "confidence": 0.99,
                    }
                }
            }
        )
        with patch.dict("os.environ", {"GEMINI_API_KEY": "test-key", "GEMINI_MODEL": "gemini-test"}):
            extracted = _extract_with_gemini(b"%PDF-1.4\n", "application/pdf", "service_record")

        self.assertEqual(extracted["full_name"]["value"], "Arjun Kumar")
        self.assertEqual(extracted["full_name"]["page"], 1)
        self.assertEqual(extracted["full_name"]["source"], "gemini")
        call = client.models.generate_content.call_args
        self.assertEqual(call.kwargs["model"], "gemini-test")
        self.assertEqual(call.kwargs["config"].response_mime_type, "application/json")
        self.assertIn("response_json_schema", call.kwargs["config"].model_fields_set)

    @staticmethod
    def _synthetic_pdf(name):
        return __import__("django.core.files.uploadedfile", fromlist=["SimpleUploadedFile"]).SimpleUploadedFile(
            name,
            b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\n%%EOF",
            content_type="application/pdf",
        )
