from django.http import JsonResponse
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .domain_contract import get_authoritative_snapshot


def health(request):
    return JsonResponse({"status": "ok", "service": "ClaimRelay API"})


@api_view(["GET"])
def case_snapshot(request):
    case_id = request.query_params.get("case_id")
    return Response(get_authoritative_snapshot(case_id))
