import json
import os
from io import BytesIO
from unittest.mock import patch

from django.test import SimpleTestCase
from PIL import Image

from api.provider_resolver import ProviderAttempt, ProviderFailure, ProvidersExhausted, resolve_provider
from claims.documents import UploadError, _extract_with_fallback, _groq_images
from claims.management.commands.seed_retirement import make_synthetic_pdf
from conversation.intent_parser import IntentParserError, parse_user_intent


class ProviderFallbackTests(SimpleTestCase):
    @patch.dict(os.environ, {"AI_PROVIDER": "gemini"})
    def test_resolver_tries_next_provider_and_errors_when_all_fail(self):
        attempts = []

        def fail(name):
            attempts.append(name)
            raise ProviderFailure()

        name, value = resolve_provider([
            ProviderAttempt("gemini", True, lambda: fail("gemini")),
            ProviderAttempt("groq", True, lambda: 7),
        ])
        self.assertEqual((name, value), ("groq", 7))
        self.assertEqual(attempts, ["gemini"])

        with self.assertRaises(ProvidersExhausted) as error:
            resolve_provider([
                ProviderAttempt("gemini", True, lambda: fail("gemini")),
                ProviderAttempt("groq", True, lambda: fail("groq")),
            ])
        self.assertEqual(error.exception.attempted, ("gemini", "groq"))

    @patch("conversation.intent_parser.httpx.Client")
    @patch.dict(os.environ, {"AI_PROVIDER": "gemini", "GEMINI_API_KEY": "gemini-test", "GROQ_API_KEY": "groq-test"})
    def test_intent_falls_back_from_busy_gemini_to_groq(self, client_factory):
        client = client_factory.return_value.__enter__.return_value
        gemini_response = type("Response", (), {"status_code": 429})()
        groq_response = type("Response", (), {
            "status_code": 200,
            "json": lambda self: {"choices": [{"message": {"content": json.dumps({
                "intent": "get_next_actions",
                "preferred_language": "en",
                "needs_clarification": False,
                "requires_confirmation": False,
            })}}]},
        })()
        client.post.side_effect = [gemini_response, groq_response]

        parsed = parse_user_intent(text="What remains?", context={}, snapshot={})
        self.assertEqual(parsed.parser_source, "groq")
        self.assertEqual(client.post.call_count, 2)
        self.assertIn("x-goog-api-key", client.post.call_args_list[0].kwargs["headers"])
        self.assertIn("Authorization", client.post.call_args_list[1].kwargs["headers"])

    @patch("conversation.intent_parser.httpx.Client")
    @patch.dict(os.environ, {"AI_PROVIDER": "groq", "GEMINI_API_KEY": "", "GROQ_API_KEY": "groq-test"})
    def test_ai_parser_keeps_explicit_spoken_facts_it_omits(self, client_factory):
        client = client_factory.return_value.__enter__.return_value
        client.post.return_value.status_code = 200
        client.post.return_value.json.return_value = {"choices": [{"message": {"content": json.dumps({
            "intent": "create_case",
            "preferred_language": "en",
            "needs_clarification": False,
            "requires_confirmation": False,
            "extracted_facts_json": json.dumps({"full_name": "Asha Rao"}),
        })}}]}
        spoken = "Hello, my name is Asha Rao. I retired by superannuation. I am sixty. I have twenty years of service and I left service."
        parsed = parse_user_intent(text=spoken, context={}, snapshot={})
        self.assertEqual(parsed.extracted_facts, {
            "full_name": "Asha Rao", "age_years": 60,
            "eps_eligible_service_years": 20, "left_service": True,
            "retirement_reason": "superannuation",
        })

    @patch("conversation.intent_parser.httpx.Client")
    @patch.dict(os.environ, {"AI_PROVIDER": "groq", "GEMINI_API_KEY": "", "GROQ_API_KEY": "groq-test"})
    def test_intent_returns_error_when_configured_provider_fails(self, client_factory):
        client_factory.return_value.__enter__.return_value.post.return_value.status_code = 503
        with self.assertRaises(IntentParserError) as error:
            parse_user_intent(text="What remains?", context={}, snapshot={})
        self.assertEqual(error.exception.code, "PROVIDER_UNAVAILABLE")

    @patch("claims.documents.httpx.Client")
    @patch("claims.documents._extract_with_gemini", side_effect=UploadError("DOCUMENT_EXTRACTION_FAILED", "unavailable", 502))
    @patch.dict(os.environ, {"AI_PROVIDER": "gemini", "GEMINI_API_KEY": "gemini-test", "GROQ_API_KEY": "groq-test"})
    def test_image_extraction_falls_back_to_groq_with_provenance(self, _gemini, client_factory):
        image = Image.new("RGB", (32, 32), "white")
        stream = BytesIO()
        image.save(stream, format="PNG")
        client = client_factory.return_value.__enter__.return_value
        client.post.return_value.status_code = 200
        client.post.return_value.json.return_value = {"choices": [{"message": {"content": json.dumps({
            "fields": {"full_name": {"value": "Arjun Kumar", "page": 1, "evidence_quote": "Arjun Kumar", "confidence": 0.9}}
        })}}]}

        fields, provider = _extract_with_fallback(stream.getvalue(), "image/png", "service_record")
        self.assertEqual(provider, "groq")
        self.assertEqual(fields["full_name"]["source"], "groq")
        self.assertEqual(fields["full_name"]["page"], 1)

    def test_pdf_is_rendered_to_page_image_for_groq(self):
        pdf = make_synthetic_pdf("Service record", ["Name: Arjun Kumar"])
        images = _groq_images(pdf, "application/pdf")
        self.assertEqual(len(images), 1)
        self.assertEqual(images[0][0], 1)
        self.assertTrue(images[0][1].startswith("data:image/jpeg;base64,"))
