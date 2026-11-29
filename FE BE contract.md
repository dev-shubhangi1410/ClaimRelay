The key design rule is: **conversation interprets what the user wants; domain services decide what is allowed and change the case.** Voice, Gemini, and the UI never write claim records directly.

## 1. The boundary between the two parts

```text
Audio → STT → finalized text → ConversationService
                                  ↓ validated intent
                            ClaimService / DocumentService / PlanningService
                                  ↓ committed operation result
                         CaseSnapshot + response text → TTS
```

I would define one domain entry point:

```python
execute_intent(
    *,
    actor: ActorContext,
    case_id: UUID,
    command: DomainCommand,
    idempotency_key: UUID,
    expected_case_version: int | None,
) -> DomainResult
```

`DomainCommand` is a **validated, typed union** of the supported operations, such as `DiscoverEntitlements`, `ReportRejection`, `ResolveAction`, and `PrepareApplication`. It contains IDs and confirmed facts, never arbitrary model-generated instructions.

`DomainResult` contains:

- `outcome`: `applied`, `no_change`, `needs_clarification`, `needs_confirmation`, or `rejected`
- `operation`: a machine-readable operation code and IDs of changed records
- `snapshot`: the authoritative case state **after** the operation
- `response_facts`: approved facts the conversation layer may use when wording its reply
- `error`: a stable code and safe message when applicable

Query intents such as “what remains pending?” use the same interface but return `no_change`.

## 2. CaseSnapshot: one authoritative view

The frontend should render from a single versioned snapshot returned by `GET /api/case/` and successful conversation turns:

```text
schema_version
case: id, lifecycle_status, version, updated_at
profile: display_name, preferred_language, confirmed_facts
claims[]: id, entitlement_code, eligibility_status, lifecycle_status,
          blockers[], next_action_ids[], official_sources[]
documents[]: id, type, verification_status, extracted_field_summaries[]
document_issues[]: id, field, severity, affected_claim_ids[],
                   resolution_status
actions[]: id, type, status, priority, prerequisite_action_ids[],
           affected_claim_ids[]
timeline[]: id, claim_id, event_type, summary, occurred_at
conversation: id, active_claim_id, next_question,
              pending_confirmation_summary, preferred_language
```

Use stable UUIDs, explicit enums, ISO 8601 UTC timestamps, and `null` for unknown values. **Do not put guessed claim amounts or eligibility conclusions into the snapshot.** Keep internal prompts, raw document data, and provider responses out of it.

The `version` increments after a successful case mutation. It lets the API reject a stale action instead of silently overwriting a teammate’s or user’s newer change.

## 3. Conversation turn API

Use Django’s existing trailing slash convention:

`POST /api/conversation/turn/`

Request:

```json
{
  "conversation_id": "uuid-or-null",
  "case_id": "uuid",
  "client_turn_id": "uuid",
  "text": "My pension application was rejected",
  "input_source": "speech",
  "expected_case_version": 4,
  "confirmation": null
}
```

Response:

```json
{
  "turn_id": "uuid",
  "status": "completed",
  "response_text": "I recorded the pension rejection. What reason did the office give?",
  "response_language": "en",
  "snapshot": {},
  "ui_action": null,
  "confirmation": null,
  "error": null
}
```

`client_turn_id` makes retries safe if the network drops after a successful mutation. A duplicate request returns the original result instead of creating a second rejection or claim.

`ui_action` is an allowlisted value such as `{ "type": "open_claim", "claim_id": "..." }`. The backend must never return arbitrary JavaScript, routes, or URLs for the frontend to execute.

## 4. Confirmation and clarification

These need different handling:

- **Clarification:** a required fact is missing. Ask one question, store what is missing in conversation state, and make no consequential change.
- **Confirmation:** the operation is understood but consequential or uncertain. Store a pending typed command with an opaque ID and expiry. Return its human-readable summary. On the next turn, accept confirmation only for that pending ID, then recheck permissions, case version, and business rules before execution.

This prevents “yes” from accidentally confirming an older action. The LLM can propose a command; it cannot decide that confirmation happened or bypass validation.

## 5. Transaction and response rules

Within a Django database transaction, the domain layer should validate ownership, check the case version and idempotency key, apply the transition, update shared actions, append timeline events, and increment the case version. Build the returned snapshot from committed state.

Generate spoken text **from the operation result and snapshot**, not from the LLM’s expectation of what might have happened. For high-risk statements—eligibility, amounts, submissions, and rejection status—use deterministic response templates or strictly constrained facts. TTS is a later, separate call to `/api/voice/synthesize/`; if synthesis fails, the state change and response text still remain available.

## 6. Failures and no-key startup

Use stable error codes such as `PROVIDER_UNAVAILABLE`, `CLARIFICATION_REQUIRED`, `CONFIRMATION_REQUIRED`, `STALE_CASE_VERSION`, `INVALID_TRANSITION`, and `DOCUMENT_EXTRACTION_FAILED`. The frontend should retain the transcript and show the error without inventing a success state.

Without Sarvam or Gemini keys, the app and seeded case still load. Manual text and explicit UI controls remain available. The full natural spoken demo requires configured providers, but **startup never does**.

