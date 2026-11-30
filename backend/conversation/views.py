from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response
from claims.access import can_access_case

from .service import handle_conversation_turn


@api_view(["POST"])
def conversation_turn_view(request):
    data = request.data or {}
    client_turn_id = data.get("client_turn_id")
    if not client_turn_id:
        return Response(
            {
                "turn_id": None,
                "status": "error",
                "response_text": "Missing client_turn_id.",
                "response_language": "en",
                "snapshot": None,
                "ui_action": None,
                "confirmation": None,
                "error": {"code": "INVALID_REQUEST", "message": "client_turn_id is required."},
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    case_id = data.get("case_id")
    if case_id and not can_access_case(request, case_id):
        return Response({"error": {"code": "CASE_ACCESS_DENIED", "message": "This case access token is missing or invalid."}}, status=403)
    if not case_id and data.get("confirmation"):
        return Response({"error": {"code": "CASE_REQUIRED", "message": "A case is required for confirmation."}}, status=400)

    try:
        payload, http_status = handle_conversation_turn(
            conversation_id=data.get("conversation_id"),
            case_id=case_id,
            client_turn_id=str(client_turn_id),
            text=data.get("text", ""),
            input_source=data.get("input_source", "manual"),
            expected_case_version=data.get("expected_case_version"),
            confirmation=data.get("confirmation"),
        )
    except ValueError as exc:
        return Response(
            {
                "turn_id": None,
                "status": "error",
                "response_text": "Invalid UUID or request format.",
                "response_language": "en",
                "snapshot": None,
                "ui_action": None,
                "confirmation": None,
                "error": {"code": "INVALID_REQUEST", "message": str(exc)},
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    return Response(payload, status=http_status)
