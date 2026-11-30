"""A random bearer capability scoped to one case; replaceable by account auth."""

from .models import Case


def issue_case_token(case_id) -> str:
    return Case.objects.values_list("access_token", flat=True).get(pk=case_id)


def authorized_case_id(request) -> str | None:
    token = request.headers.get("X-Case-Token", "")
    if not token or len(token) > 64:
        return None
    case_id = Case.objects.filter(access_token=token).values_list("id", flat=True).first()
    return str(case_id) if case_id else None


def can_access_case(request, case_id) -> bool:
    return authorized_case_id(request) == str(case_id)
