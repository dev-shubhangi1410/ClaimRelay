from rest_framework import status
from rest_framework.decorators import api_view, parser_classes
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.response import Response

from .service import VoiceProviderError, synthesize_speech, transcribe_audio


@api_view(["POST"])
@parser_classes([MultiPartParser])
def transcribe_view(request):
    audio_file = request.FILES.get("audio") or request.FILES.get("file")
    if audio_file is None:
        return Response(
            {
                "transcript": "",
                "provider": "sarvam",
                "language_code": "en",
                "error": {"code": "INVALID_AUDIO", "message": "Missing 'audio' file in multipart upload."},
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    language_hint = request.data.get("language_hint")
    try:
        result = transcribe_audio(
            audio_bytes=audio_file.read(),
            filename=audio_file.name or "recording.webm",
            content_type=audio_file.content_type or "audio/webm",
            language_hint=language_hint,
        )
    except VoiceProviderError as exc:
        return Response(
            {
                "transcript": "",
                "provider": "sarvam",
                "language_code": "en",
                "error": {"code": exc.code, "message": exc.message},
            },
            status=exc.status_code,
        )

    return Response(
        {
            "transcript": result.transcript,
            "provider": result.provider,
            "language_code": result.language_code,
            "error": None,
        },
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
@parser_classes([JSONParser])
def synthesize_view(request):
    text = request.data.get("text", "")
    language = request.data.get("language", "en")

    try:
        result = synthesize_speech(text=text, language=language)
    except VoiceProviderError as exc:
        return Response(
            {
                "audio_base64": None,
                "mime_type": None,
                "provider": "sarvam",
                "error": {"code": exc.code, "message": exc.message},
            },
            status=exc.status_code,
        )

    return Response(
        {
            "audio_base64": result.audio_base64,
            "mime_type": result.mime_type,
            "provider": result.provider,
            "error": None,
        },
        status=status.HTTP_200_OK,
    )
