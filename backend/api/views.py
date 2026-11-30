from django.http import JsonResponse
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .domain_contract import get_authoritative_snapshot
from claims.access import can_access_case


def health(request):
    return JsonResponse({"status": "ok", "service": "ClaimRelay API"})


@api_view(["GET"])
def case_snapshot(request):
    case_id = request.query_params.get("case_id")
    if not case_id or not can_access_case(request, case_id):
        return Response({"error": {"code": "CASE_ACCESS_DENIED", "message": "This case access token is missing or invalid."}}, status=403)
    snapshot = get_authoritative_snapshot(case_id)
    if not snapshot:
        return Response({"error": {"code": "CASE_NOT_FOUND", "message": "That case is not available."}}, status=404)
    return Response(snapshot)
