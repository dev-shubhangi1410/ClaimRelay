from dataclasses import dataclass
from typing import Any

from .models import Claim


EPF_FORM_19 = {
    "title": "EPFO Form 19 instructions — final settlement",
    "url": "https://epfindia.gov.in/site_docs/PDFs/Downloads_PDFs/Form19_instructions_Eng.pdf",
    "authority": "Employees' Provident Fund Organisation",
    "rule_summary": "Retirement after age 55 is listed as a reason for final settlement; other reasons have separate conditions.",
}
EPS_SCHEME = {
    "title": "Employees' Pension Scheme, 1995 — EPFO handbook",
    "url": "https://epfindia.gov.in/site_docs/PDFs/EPFO_Rules-Regulations_PDFs/Handbook_EPS1995.pdf",
    "authority": "Employees' Provident Fund Organisation",
    "rule_summary": "Monthly member pension generally requires at least 10 years of eligible service and age 58; early pension may be available from age 50 after leaving service.",
}


@dataclass(frozen=True)
class EligibilityResult:
    status: str
    reason: str
    sources: list[dict[str, str]]


def eligibility_next_step(entitlement_code: str, facts: dict[str, Any], reason: str) -> str:
    """Explain the exact confirmed facts still needed before a draft is possible."""
    fields = (
        (("age_years", "your age"), ("left_service", "whether covered employment has ended"), ("retirement_reason", "your retirement reason"))
        if entitlement_code == Claim.Entitlement.EPF_SETTLEMENT else
        (("age_years", "your age"), ("eps_eligible_service_years", "your years of eligible EPS service"), ("left_service", "whether covered employment has ended"))
    )
    missing = [label for key, label in fields if facts.get(key) is None]
    if missing:
        return "Tell ClaimRelay " + ", ".join(missing) + " so this claim can be screened."
    if facts.get("left_service") is False:
        return "This route needs covered employment to have ended. Update that fact when it changes."
    return reason


def evaluate_entitlement(entitlement_code: str, facts: dict[str, Any]) -> EligibilityResult:
    """Deterministic screening. 'Potential' is not an EPFO decision or approval."""
    age = facts.get("age_years")
    left_service = facts.get("left_service")

    if entitlement_code == Claim.Entitlement.EPF_SETTLEMENT:
        if age is None or left_service is None:
            return EligibilityResult(
                Claim.Eligibility.NEEDS_INFO,
                "Confirm your age and whether you have left the covered employment before checking the retirement settlement route.",
                [EPF_FORM_19],
            )
        if left_service is False:
            return EligibilityResult(
                Claim.Eligibility.NEEDS_INFO,
                "The retirement settlement route needs confirmation that covered employment has ended.",
                [EPF_FORM_19],
            )
        reason = facts.get("retirement_reason")
        if reason == "voluntary_retirement" or (reason == "superannuation" and age >= 55):
            return EligibilityResult(
                Claim.Eligibility.POTENTIAL,
                "The supplied retirement reason and age match an EPFO Form 19 retirement route. EPFO must confirm the final claim requirements.",
                [EPF_FORM_19],
            )
        if reason is None:
            return EligibilityResult(
                Claim.Eligibility.NEEDS_INFO,
                "Confirm whether the member left through superannuation, voluntary retirement, or another EPFO-recognized reason.",
                [EPF_FORM_19],
            )
        return EligibilityResult(
            Claim.Eligibility.NEEDS_INFO,
            "The supplied facts do not establish the retirement settlement route. Review the official Form 19 instructions.",
            [EPF_FORM_19],
        )

    if entitlement_code == Claim.Entitlement.EPS_PENSION:
        service_years = facts.get("eps_eligible_service_years")
        if age is None or service_years is None or left_service is None:
            return EligibilityResult(
                Claim.Eligibility.NEEDS_INFO,
                "Confirm the member's age, eligible EPS service, and whether covered employment has ended before screening for monthly pension.",
                [EPS_SCHEME],
            )
        if service_years < 10:
            return EligibilityResult(
                Claim.Eligibility.NOT_ELIGIBLE,
                "The supplied service period is below the 10-year threshold for monthly member pension. Other EPS benefits are outside this MVP check.",
                [EPS_SCHEME],
            )
        if age >= 58 and left_service is True:
            return EligibilityResult(
                Claim.Eligibility.POTENTIAL,
                "The supplied age and service meet the EPFO handbook's general superannuation pension thresholds. EPFO must verify pensionable service and the claim.",
                [EPS_SCHEME],
            )
        if age >= 50 and left_service is True:
            return EligibilityResult(
                Claim.Eligibility.POTENTIAL,
                "The supplied age, service, and cessation of employment may meet the early pension route. EPFO must verify the pension calculation and claim.",
                [EPS_SCHEME],
            )
        if age < 50:
            return EligibilityResult(
                Claim.Eligibility.NOT_ELIGIBLE,
                "The supplied age is below the general early-pension threshold. Recheck when the member reaches age 50; other EPS benefits are outside this MVP check.",
                [EPS_SCHEME],
            )
        return EligibilityResult(
            Claim.Eligibility.NEEDS_INFO,
            "Confirm whether covered employment has ended to assess the pension route.",
            [EPS_SCHEME],
        )

    return EligibilityResult(
        Claim.Eligibility.NEEDS_INFO,
        "No eligibility rule is configured for this entitlement.",
        [],
    )
