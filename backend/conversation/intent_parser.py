"""Gemini structured intent parser with deterministic local fallback.

Supports English, Hindi, and Hinglish utterances. Never invents claim amounts,
eligibility conclusions, or unstated personal facts.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

from api.provider_resolver import ProviderAttempt, ProviderFailure, ProvidersExhausted, resolve_provider

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"
GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"

ALLOWED_INTENTS = {
    "create_case",
    "answer_clarification",
    "discover_entitlements",
    "get_claim_status",
    "explain_document_issue",
    "get_blockers",
    "get_next_actions",
    "resolve_action",
    "prepare_application",
    "report_rejection",
    "update_claim_status",
    "confirm_action",
    "navigate",
}


class ParsedIntent(BaseModel):
    intent: Literal[
        "create_case",
        "answer_clarification",
        "discover_entitlements",
        "get_claim_status",
        "explain_document_issue",
        "get_blockers",
        "get_next_actions",
        "resolve_action",
        "prepare_application",
        "report_rejection",
        "update_claim_status",
        "confirm_action",
        "navigate",
    ]
    preferred_language: Literal["en", "hi", "hinglish"] = "en"
    confidence: float = 0.8
    extracted_facts: dict[str, Any] = Field(default_factory=dict)
    claim_id: str | None = None
    entitlement_hint: str | None = None
    action_id: str | None = None
    issue_id: str | None = None
    reason: str | None = None
    target_status: str | None = None
    target_view: Literal["overview", "claims", "actions", "documents", "timeline", "workspace"] | None = None
    needs_clarification: bool = False
    clarification_field: str | None = None
    clarification_question: str | None = None
    requires_confirmation: bool = False
    confirmation_summary: str | None = None
    parser_source: Literal["gemini", "groq", "local_fallback"] = "gemini"


class IntentParserError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


FACT_KEYS = {"full_name", "age_years", "eligible_service_years", "eps_eligible_service_years", "retirement_date", "retirement_reason", "left_service"}

_UNITS = {word: value for value, word in enumerate(("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"))}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_COUNT_PATTERN = r"(?:\d{1,3}|one[ -]hundred|(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:[ -](?:one|two|three|four|five|six|seven|eight|nine))?|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen)"


def _parse_count(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if not isinstance(value, str):
        return None
    match = re.search(rf"\b({_COUNT_PATTERN})\b", value.lower())
    if not match:
        return None
    phrase = match.group(1).replace("-", " ")
    if phrase.isdigit():
        number = int(phrase)
    elif phrase == "one hundred":
        number = 100
    elif phrase in _UNITS:
        number = _UNITS[phrase]
    else:
        parts = phrase.split()
        number = _TENS[parts[0]] + (_UNITS[parts[1]] if len(parts) > 1 else 0)
    return number


def normalize_facts(raw: dict[str, Any]) -> dict[str, Any]:
    """Translate parser vocabulary to confirmed claim facts, dropping unsupported hints."""
    if not isinstance(raw, dict):
        return {}
    facts = dict(raw)
    if "service_years" in facts and "eps_eligible_service_years" not in facts:
        facts["eps_eligible_service_years"] = facts["service_years"]
    if "age" in facts and "age_years" not in facts:
        facts["age_years"] = facts["age"]
    for key in ("age_years", "eligible_service_years", "eps_eligible_service_years"):
        if key in facts:
            number = _parse_count(facts[key])
            if number is None:
                facts.pop(key)
            else:
                facts[key] = number
    if isinstance(facts.get("left_service"), str):
        value = facts["left_service"].strip().lower()
        if value in {"yes", "true", "left", "ended"}:
            facts["left_service"] = True
        elif value in {"no", "false", "still working"}:
            facts["left_service"] = False
    if isinstance(facts.get("retirement_reason"), str):
        reason = facts["retirement_reason"].strip().lower()
        facts["retirement_reason"] = {
            "normal retirement": "superannuation",
            "voluntary retirement": "voluntary_retirement",
            "vrs": "voluntary_retirement",
        }.get(reason, reason)
    return {key: value for key, value in facts.items() if key in FACT_KEYS}


def _local_facts(text: str) -> dict[str, Any]:
    lower = text.lower()
    facts: dict[str, Any] = {}
    name = re.search(r"\b(?:my name is|i am called|i'm called)\s+([a-z][a-z .'-]{1,100}?)(?=\s*(?:,|\.| and | i am | i'm | age | aged |$))", text, re.I)
    if name:
        facts["full_name"] = name.group(1).strip()
    age = re.search(rf"\b(?:age(?:d)?\s*|i am\s*|i'm\s*)({_COUNT_PATTERN})\b", lower)
    if age:
        facts["age_years"] = _parse_count(age.group(1))
    service = re.search(rf"\b({_COUNT_PATTERN})\s*(?:years|yrs|saal)\s+(?:of\s+)?(?:pensionable\s+|eligible\s+|eps\s+)?service\b", lower)
    if not service:
        service = re.search(rf"\b(?:eps\s+)?(?:eligible\s+|pensionable\s+)?service\s+(?:is|of)\s+({_COUNT_PATTERN})\s*(?:years|yrs|saal)?\b", lower)
    if service:
        facts["eps_eligible_service_years"] = _parse_count(service.group(1))
    if re.search(r"\b(?:left|ended|quit)\s+(?:my\s+)?(?:covered\s+)?(?:employment|service|job)\b", lower):
        facts["left_service"] = True
    if re.search(r"\b(?:still working|still employed|have not left service)\b", lower):
        facts["left_service"] = False
    if "voluntary retirement" in lower or "vrs" in lower:
        facts["retirement_reason"] = "voluntary_retirement"
    elif "superannuation" in lower or "normal retirement" in lower:
        facts["retirement_reason"] = "superannuation"
    elif "permanent total disability" in lower:
        facts["retirement_reason"] = "permanent_total_disability"
    return facts


def _gemini_api_key() -> str:
    return os.getenv("GEMINI_API_KEY", "").strip()


def _detect_language(text: str) -> Literal["en", "hi", "hinglish"]:
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"
    hinglish_markers = ("mera", "meri", "nahi", "kya", "hai", "kaise", "karna", "hua", "bhai", "pension", "abhi")
    lower = text.lower()
    if sum(1 for w in hinglish_markers if re.search(rf"\b{w}\b", lower)) >= 2:
        return "hinglish"
    return "en"


def _local_fallback_parse(
    *,
    text: str,
    context: dict[str, Any],
    snapshot: dict[str, Any],
) -> ParsedIntent:
    """Deterministic keyword/pattern parser when no Gemini API key is configured."""
    lower = text.lower().strip()
    lang = _detect_language(text)
    claims = snapshot.get("claims") or []
    actions = snapshot.get("actions") or []

    entitlement_hint = None
    if "eps" in lower or "pension" in lower:
        entitlement_hint = "EPS_PENSION"
    elif "epf" in lower or "pf" in lower or "provident" in lower:
        entitlement_hint = "EPF_SETTLEMENT"

    matched_claim_id = context.get("active_claim_id")
    if entitlement_hint:
        for c in claims:
            if entitlement_hint in (c.get("entitlement_code") or "").upper():
                matched_claim_id = c.get("id")
                break

    extracted = _local_facts(text)

    # If answering an active clarification question
    if context.get("missing_field"):
        field = context["missing_field"]
        if field == "rejection_reason":
            return ParsedIntent(
                intent="report_rejection", preferred_language=lang,
                claim_id=matched_claim_id, entitlement_hint=entitlement_hint,
                reason=text.strip(), requires_confirmation=True,
                confirmation_summary=f"Record this reported rejection reason: {text.strip()}",
                parser_source="local_fallback",
            )
        value = extracted.get(field)
        if value is None:
            value = text.strip()
        return ParsedIntent(
            intent="answer_clarification",
            preferred_language=lang,
            extracted_facts=normalize_facts({field: value}),
            clarification_field=field,
            claim_id=matched_claim_id,
            parser_source="local_fallback",
        )

    # Rejection reporting
    if any(k in lower for k in ("reject", "rejected", "declined", "returned", "namanzoor", "wapas")):
        reason = text.strip()
        if len(reason) < 12 or reason.lower() in ("my claim was rejected", "rejected", "pension rejected"):
            return ParsedIntent(
                intent="report_rejection",
                preferred_language=lang,
                claim_id=matched_claim_id,
                entitlement_hint=entitlement_hint,
                needs_clarification=True,
                clarification_field="rejection_reason",
                clarification_question="What reason did the office give for the rejection?",
                parser_source="local_fallback",
            )
        return ParsedIntent(
            intent="report_rejection",
            preferred_language=lang,
            claim_id=matched_claim_id,
            entitlement_hint=entitlement_hint,
            reason=reason,
            requires_confirmation=True,
            confirmation_summary=f"Record rejection for {entitlement_hint or 'your claim'} with reason: '{reason}'.",
            parser_source="local_fallback",
        )

    # Application preparation
    if any(k in lower for k in ("prepare", "draft", "application", "form 19", "form 10d", "apply", "export")):
        return ParsedIntent(
            intent="prepare_application",
            preferred_language=lang,
            claim_id=matched_claim_id,
            entitlement_hint=entitlement_hint,
            requires_confirmation=True,
            confirmation_summary=f"Prepare the downloadable application draft for {entitlement_hint or 'the selected claim'}.",
            parser_source="local_fallback",
        )

    if not snapshot.get("case") and any(k in lower for k in ("retire", "retired", "retirement", "pension", "provident", "epf", "eps")):
        return ParsedIntent(intent="create_case", preferred_language=lang, extracted_facts=extracted, parser_source="local_fallback")

    if extracted and snapshot.get("case"):
        return ParsedIntent(intent="discover_entitlements", preferred_language=lang, extracted_facts=extracted, parser_source="local_fallback")

    # Document issue explanation
    if any(k in lower for k in ("mismatch", "discrepancy", "document", "name", "aadhaar", "issue")):
        return ParsedIntent(
            intent="explain_document_issue",
            preferred_language=lang,
            claim_id=matched_claim_id,
            parser_source="local_fallback",
        )

    # Blockers / next actions / pending summary
    if any(k in lower for k in ("blocker", "blocked", "stuck", "rok", "ruka")):
        return ParsedIntent(
            intent="get_blockers",
            preferred_language=lang,
            claim_id=matched_claim_id,
            parser_source="local_fallback",
        )

    if any(k in lower for k in ("pending", "next", "what remains", "kya bacha", "action", "todo")):
        return ParsedIntent(
            intent="get_next_actions",
            preferred_language=lang,
            claim_id=matched_claim_id,
            parser_source="local_fallback",
        )

    # Navigation
    if any(k in lower for k in ("open documents", "show documents", "go to documents")):
        return ParsedIntent(intent="navigate", preferred_language=lang, target_view="documents", parser_source="local_fallback")
    if any(k in lower for k in ("open timeline", "show activity", "history")):
        return ParsedIntent(intent="navigate", preferred_language=lang, target_view="timeline", parser_source="local_fallback")
    if any(k in lower for k in ("open dashboard", "show claims", "all claims")):
        return ParsedIntent(intent="navigate", preferred_language=lang, target_view="claims", parser_source="local_fallback")

    # Retirement facts and entitlement discovery
    if extracted or any(k in lower for k in ("retire", "retired", "retirement", "discover", "eligible", "service", "years", "pf", "pension")):
        return ParsedIntent(
            intent="discover_entitlements",
            preferred_language=lang,
            extracted_facts=extracted,
            claim_id=matched_claim_id,
            parser_source="local_fallback",
        )

    # Default to status summary
    if actions:
        return ParsedIntent(
            intent="get_claim_status",
            preferred_language=lang,
            claim_id=matched_claim_id,
            parser_source="local_fallback",
        )
    return ParsedIntent(
        intent="get_next_actions",
        preferred_language=lang,
        parser_source="local_fallback",
    )


def parse_user_intent(
    *,
    text: str,
    context: dict[str, Any],
    snapshot: dict[str, Any],
) -> ParsedIntent:
    """Parse finalized user utterance into a validated ParsedIntent."""
    if context.get("missing_field"):
        return _local_fallback_parse(text=text, context=context, snapshot=snapshot)
    gemini_key = _gemini_api_key()
    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    if not gemini_key and not groq_key:
        return _local_fallback_parse(text=text, context=context, snapshot=snapshot)

    model = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip() or "gemini-3.8-flash"
    url = f"{GEMINI_BASE_URL}/{model}:generateContent"

    claims_summary = [
        {
            "id": c.get("id"),
            "entitlement_code": c.get("entitlement_code"),
            "title": c.get("title"),
            "lifecycle_status": c.get("lifecycle_status"),
            "eligibility_status": c.get("eligibility_status"),
        }
        for c in (snapshot.get("claims") or [])
    ]
    actions_summary = [
        {"id": a.get("id"), "title": a.get("title"), "status": a.get("status")}
        for a in (snapshot.get("actions") or [])
    ]
    issues_summary = [
        {"id": i.get("id"), "field": i.get("field"), "summary": i.get("summary"), "resolution_status": i.get("resolution_status")}
        for i in (snapshot.get("document_issues") or [])
    ]

    system_prompt = (
        "You are ClaimRelay's structured intent parser for Indian retirement claims (EPF settlement and EPS pension).\n"
        "Understand English, Hindi, and Hinglish.\n"
        "Rules:\n"
        "1. Pick exactly one intent from: create_case, answer_clarification, discover_entitlements, "
        "get_claim_status, explain_document_issue, get_blockers, get_next_actions, resolve_action, "
        "prepare_application, report_rejection, update_claim_status, confirm_action, navigate.\n"
        "2. Never invent claim amounts, eligibility, or personal facts not explicitly stated by the user.\n"
        "3. Ask AT MOST ONE clarification question if a required fact is missing (set needs_clarification=true).\n"
        "4. Set requires_confirmation=true and a concise confirmation_summary for consequential mutations "
        "(report_rejection, update_claim_status, resolve_action, prepare_application).\n"
        "5. Extract only explicit facts using keys full_name, age_years, eligible_service_years, "
        "eps_eligible_service_years, retirement_date, retirement_reason, left_service. "
        "Use create_case for a first retirement case and discover_entitlements to update an existing case. "
        "Return ONLY valid JSON matching the schema."
    )

    user_prompt = json.dumps(
        {
            "utterance": text,
            "conversation_context": {
                "active_claim_id": context.get("active_claim_id"),
                "preferred_language": context.get("preferred_language"),
                "confirmed_facts": context.get("confirmed_facts"),
                "missing_field": context.get("missing_field"),
                "next_question": context.get("next_question"),
                "recent_turns": context.get("recent_turns", [])[-4:],
            },
            "case_state": {
                "claims": claims_summary,
                "actions": actions_summary,
                "document_issues": issues_summary,
            },
        },
        ensure_ascii=False,
    )

    body = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
            "responseSchema": {
                "type": "OBJECT",
                "properties": {
                    "intent": {"type": "STRING", "enum": sorted(ALLOWED_INTENTS)},
                    "preferred_language": {"type": "STRING", "enum": ["en", "hi", "hinglish"]},
                    "confidence": {"type": "NUMBER"},
                    "extracted_facts_json": {"type": "STRING"},
                    "claim_id": {"type": "STRING", "nullable": True},
                    "entitlement_hint": {"type": "STRING", "nullable": True},
                    "action_id": {"type": "STRING", "nullable": True},
                    "issue_id": {"type": "STRING", "nullable": True},
                    "reason": {"type": "STRING", "nullable": True},
                    "target_status": {"type": "STRING", "nullable": True},
                    "target_view": {
                        "type": "STRING",
                        "enum": ["overview", "claims", "actions", "documents", "timeline", "workspace"],
                        "nullable": True,
                    },
                    "needs_clarification": {"type": "BOOLEAN"},
                    "clarification_field": {"type": "STRING", "nullable": True},
                    "clarification_question": {"type": "STRING", "nullable": True},
                    "requires_confirmation": {"type": "BOOLEAN"},
                    "confirmation_summary": {"type": "STRING", "nullable": True},
                },
                "required": ["intent", "preferred_language", "needs_clarification", "requires_confirmation"],
            },
        },
    }

    def validated(raw_text: str, provider: str) -> ParsedIntent:
        parsed_raw = json.loads(raw_text)
        if not isinstance(parsed_raw, dict):
            raise ValueError("Expected a JSON intent object")
        facts_str = parsed_raw.pop("extracted_facts_json", "{}") or "{}"
        model_facts = normalize_facts(json.loads(facts_str) if isinstance(facts_str, str) else {})
        # Keep explicit facts found in the user's words even when a provider omits them.
        parsed_raw["extracted_facts"] = {**model_facts, **normalize_facts(_local_facts(text))}
        if not snapshot.get("case") and parsed_raw.get("intent") == "discover_entitlements":
            parsed_raw["intent"] = "create_case"
        parsed_raw["parser_source"] = provider
        return ParsedIntent.model_validate(parsed_raw)

    def gemini_attempt() -> ParsedIntent:
        try:
            with httpx.Client(timeout=20.0) as client:
                response = client.post(url, headers={"x-goog-api-key": gemini_key}, json=body)
            if response.status_code >= 400:
                raise ProviderFailure()
            raw_text = response.json()["candidates"][0]["content"]["parts"][0]["text"]
            return validated(raw_text, "gemini")
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, ProviderFailure) as exc:
            raise ProviderFailure() from exc

    def groq_attempt() -> ParsedIntent:
        instruction = (
            system_prompt + "\nReturn one JSON object with keys intent, preferred_language, "
            "needs_clarification, requires_confirmation, and relevant optional fields: "
            "confidence, extracted_facts_json (a JSON object encoded as a string), claim_id, "
            "entitlement_hint, action_id, issue_id, reason, target_status, target_view, "
            "clarification_field, clarification_question, confirmation_summary."
        )
        request_body = {
            "model": os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b").strip() or "qwen/qwen3.8-27b",
            "messages": [
                {"role": "system", "content": instruction},
                {"role": "user", "content": user_prompt},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0,
            "max_completion_tokens": 1024,
        }
        try:
            with httpx.Client(timeout=20.0) as client:
                response = client.post(
                    GROQ_CHAT_URL,
                    headers={"Authorization": f"Bearer {groq_key}"},
                    json=request_body,
                )
            if response.status_code >= 400:
                raise ProviderFailure()
            raw_text = response.json()["choices"][0]["message"]["content"]
            return validated(raw_text, "groq")
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, ProviderFailure) as exc:
            raise ProviderFailure() from exc

    try:
        _, parsed = resolve_provider([
            ProviderAttempt("gemini", bool(gemini_key), gemini_attempt),
            ProviderAttempt("groq", bool(groq_key), groq_attempt),
        ])
        return parsed
    except ProvidersExhausted as exc:
        raise IntentParserError(
            "PROVIDER_UNAVAILABLE",
            "The configured AI providers could not process this request. Please try again shortly.",
        ) from exc
