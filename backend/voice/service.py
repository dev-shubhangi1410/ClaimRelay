"""VoiceService: Sarvam Saaras v4 REST STT and Sarvam Bulbul REST TTS.

All API keys remain server-side. Missing keys never block app startup;
endpoints return PROVIDER_UNAVAILABLE so the frontend can retain manual input.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Literal

import httpx

SARVAM_STT_URL = "https://api.sarvam.ai/speech-to-text"
SARVAM_TTS_URL = "https://api.sarvam.ai/text-to-speech"
MAX_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB safety limit for <=30s short commands


class VoiceProviderError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 503):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class TranscriptionResult:
    transcript: str
    provider: str
    language_code: str


@dataclass(frozen=True)
class SynthesisResult:
    audio_base64: str
    mime_type: str
    provider: str


def _sarvam_api_key() -> str:
    return os.getenv("SARVAM_API_KEY", "").strip()


def _normalize_sarvam_language(lang: str | None) -> str:
    value = (lang or "en").strip().lower()
    if value in ("hi", "hi-in", "hindi"):
        return "hi-IN"
    if value in ("hinglish", "codemix"):
        return "hi-IN"
    if value in ("en", "en-in", "english"):
        return "en-IN"
    return "en-IN"


def _normalize_app_language(sarvam_lang: str | None) -> Literal["en", "hi", "hinglish"]:
    value = (sarvam_lang or "").strip().lower()
    if value.startswith("hi"):
        return "hi"
    return "en"


def transcribe_audio(
    *,
    audio_bytes: bytes,
    filename: str,
    content_type: str,
    language_hint: str | None = None,
) -> TranscriptionResult:
    """Transcribe a short voice command using Sarvam Saaras v4 REST API."""
    if not audio_bytes:
        raise VoiceProviderError("INVALID_AUDIO", "No audio data received.", status_code=400)
    if len(audio_bytes) > MAX_AUDIO_BYTES:
        raise VoiceProviderError(
            "AUDIO_TOO_LARGE",
            "Recording exceeds the 10 MB limit for short voice commands.",
            status_code=400,
        )

    api_key = _sarvam_api_key()
    if not api_key:
        raise VoiceProviderError(
            "PROVIDER_UNAVAILABLE",
            "Speech-to-text is not configured on the server. Please type or dictate your message.",
            status_code=503,
        )

    model = os.getenv("SARVAM_STT_MODEL", "saaras:v4").strip() or "saaras:v4"
    mode = os.getenv("SARVAM_STT_MODE", "codemix").strip() or "codemix"
    lang_code = "unknown" if not language_hint or language_hint == "auto" else _normalize_sarvam_language(language_hint)

    headers = {"api-subscription-key": api_key}
    files = {"file": (filename or "recording.webm", audio_bytes, content_type or "audio/webm")}
    data = {
        "model": model,
        "mode": mode,
        "language_code": lang_code,
    }

    try:
        with httpx.Client(timeout=25.0) as client:
            response = client.post(SARVAM_STT_URL, headers=headers, files=files, data=data)
    except httpx.TimeoutException as exc:
        raise VoiceProviderError(
            "PROVIDER_TIMEOUT",
            "Voice transcription timed out. Please try again or type your message.",
            status_code=504,
        ) from exc
    except httpx.HTTPError as exc:
        raise VoiceProviderError(
            "PROVIDER_UNAVAILABLE",
            "Could not reach the transcription provider. Please type your message instead.",
            status_code=503,
        ) from exc

    if response.status_code == 429:
        raise VoiceProviderError(
            "RATE_LIMITED",
            "Voice transcription is temporarily rate-limited. Please wait a moment or type.",
            status_code=429,
        )
    if response.status_code >= 400:
        raise VoiceProviderError(
            "PROVIDER_UNAVAILABLE",
            f"Transcription provider returned status {response.status_code}. Please type your message.",
            status_code=502,
        )

    payload = response.json()
    transcript = (payload.get("transcript") or "").strip()
    detected_lang = _normalize_app_language(payload.get("language_code"))
    return TranscriptionResult(
        transcript=transcript,
        provider="sarvam",
        language_code=detected_lang,
    )


def synthesize_speech(*, text: str, language: str = "en") -> SynthesisResult:
    """Synthesize spoken response audio using Sarvam Bulbul REST API."""
    cleaned = (text or "").strip()
    if not cleaned:
        raise VoiceProviderError("INVALID_TEXT", "Text is required for speech synthesis.", status_code=400)

    api_key = _sarvam_api_key()
    if not api_key:
        raise VoiceProviderError(
            "PROVIDER_UNAVAILABLE",
            "Speech synthesis is not configured on the server.",
            status_code=503,
        )

    model = os.getenv("SARVAM_TTS_MODEL", "bulbul:v2").strip() or "bulbul:v2"
    speaker = os.getenv("SARVAM_TTS_SPEAKER", "anushka").strip() or "anushka"
    target_lang = _normalize_sarvam_language(language)

    # Sarvam TTS supports up to 500 chars per input chunk for bulbul:v2; keep concise.
    bounded_text = cleaned[:500]

    headers = {
        "api-subscription-key": api_key,
        "Content-Type": "application/json",
    }
    body = {
        "inputs": [bounded_text],
        "target_language_code": target_lang,
        "speaker": speaker,
        "model": model,
        "enable_preprocessing": True,
    }

    try:
        with httpx.Client(timeout=25.0) as client:
            response = client.post(SARVAM_TTS_URL, headers=headers, json=body)
    except httpx.TimeoutException as exc:
        raise VoiceProviderError(
            "PROVIDER_TIMEOUT",
            "Speech synthesis timed out.",
            status_code=504,
        ) from exc
    except httpx.HTTPError as exc:
        raise VoiceProviderError(
            "PROVIDER_UNAVAILABLE",
            "Could not reach the speech synthesis provider.",
            status_code=503,
        ) from exc

    if response.status_code >= 400:
        raise VoiceProviderError(
            "PROVIDER_UNAVAILABLE",
            f"Speech synthesis provider returned status {response.status_code}.",
            status_code=502,
        )

    payload = response.json()
    audios = payload.get("audios") or []
    if not audios:
        raise VoiceProviderError(
            "PROVIDER_UNAVAILABLE",
            "Speech synthesis provider returned no audio.",
            status_code=502,
        )

    return SynthesisResult(
        audio_base64=audios[0],
        mime_type="audio/wav",
        provider="sarvam",
    )
