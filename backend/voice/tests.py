from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase
from rest_framework.test import APIClient


class VoiceEndpointTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_transcribe_missing_key_returns_provider_unavailable(self):
        with patch.dict("os.environ", {"SARVAM_API_KEY": ""}, clear=False):
            from django.core.files.uploadedfile import SimpleUploadedFile

            audio = SimpleUploadedFile("cmd.webm", b"fake-audio-bytes", content_type="audio/webm")
            resp = self.client.post("/api/voice/transcribe/", {"audio": audio}, format="multipart")
            self.assertEqual(resp.status_code, 503)
            self.assertEqual(resp.json()["error"]["code"], "PROVIDER_UNAVAILABLE")

    def test_synthesize_missing_key_returns_provider_unavailable(self):
        with patch.dict("os.environ", {"SARVAM_API_KEY": ""}, clear=False):
            resp = self.client.post(
                "/api/voice/synthesize/",
                {"text": "Your EPF claim is ready.", "language": "en"},
                format="json",
            )
            self.assertEqual(resp.status_code, 503)
            self.assertEqual(resp.json()["error"]["code"], "PROVIDER_UNAVAILABLE")

    @patch("voice.service.httpx.Client")
    def test_transcribe_success_with_mocked_sarvam(self, mock_client_cls):
        mock_resp = mock_client_cls.return_value.__enter__.return_value.post.return_value
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"transcript": "Mera pension reject ho gaya", "language_code": "hi-IN"}

        with patch.dict("os.environ", {"SARVAM_API_KEY": "test-key"}, clear=False):
            from django.core.files.uploadedfile import SimpleUploadedFile

            audio = SimpleUploadedFile("cmd.webm", b"fake-audio-bytes", content_type="audio/webm")
            resp = self.client.post("/api/voice/transcribe/", {"audio": audio}, format="multipart")
            self.assertEqual(resp.status_code, 200)
            body = resp.json()
            self.assertEqual(body["transcript"], "Mera pension reject ho gaya")
            self.assertEqual(body["provider"], "sarvam")
            self.assertEqual(body["language_code"], "hi")
