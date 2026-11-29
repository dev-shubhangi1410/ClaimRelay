# ClaimRelay 2.0 — Product Context & Engineering Specification

## 1. Product Overview

**Name:** ClaimRelay  
**Tagline:** What's yours shouldn't be hard to claim.  
**Hackathon:** Scaler × Wispr Flow  
**Track:** Civic Services

ClaimRelay is a voice-first entitlement discovery and claim orchestration platform for Indian citizens. It helps users discover, prepare, manage and recover financial assets, employment benefits, insurance claims, pensions, compensation and public entitlements through a unified workspace.

### Problem

Citizens frequently lose access to rightful benefits because of fragmented institutional processes, lack of awareness, inconsistent documents, complex eligibility requirements, repetitive paperwork and application rejections.

Existing platforms primarily focus on service discovery, document storage or individual applications. ClaimRelay focuses on the complete journey from discovering an entitlement to resolving the claim.

### Core Philosophy

- Life-event-driven rather than scheme-driven.
- Voice-first, not voice-only.
- Reduce user effort instead of introducing additional responsibilities.
- Action-oriented application, not a conversational chatbot.
- Discover once, validate once, reuse across multiple claims.
- Complement existing institutional platforms rather than replace them.

## 2. Core User Journey

A user describes their circumstances naturally in English, Hindi or Hinglish.

Example:

"I retired last month after working for 28 years. I have two old PF accounts, my pension hasn't started, and my name differs across my employment documents."

ClaimRelay automatically:

1. Extracts relevant personal circumstances and life events.
2. Discovers potentially applicable claims and entitlements.
3. Determines eligibility and missing information.
4. Validates uploaded documents against claim-specific requirements.
5. Generates an optimized action plan across all claims.
6. Prepares application forms and supporting documentation.
7. Tracks applications, deadlines, rejections and follow-ups until resolution.

Ask clarification questions only when information materially affects eligibility or execution.

## 3. Functional Requirements

### A. Life Event & Entitlement Discovery

Support an extensible catalogue of life events: job change, unemployment, retirement, death of a family member, hospitalization, disability, education, marriage, forgotten investments and consumer disputes.

Extract structured facts from natural speech and match them against verified eligibility rules.

Classify entitlements as:

- Eligible based on supplied information.
- Potentially eligible.
- Additional information required.
- Ineligible.

Display the reasoning, applicable conditions and official sources.

### B. Intelligent Document Management

Accept PDF and image uploads. Extract structured fields using OCR or multimodal AI.

- Identify document type and extract relevant fields.
- Detect inconsistent names, dates, addresses, employment records and nominee details.
- Identify missing, incomplete or expired documents.
- Apply service-specific validation rather than universal exact matching.
- Distinguish blocking discrepancies from harmless variations.
- Suggest correction procedures.
- Reuse previously verified information across claims.

Preserve field-level provenance linking extracted information to its original document.

### C. Claim Dependency & Planning Engine

This is the primary technical differentiator.

Represent claims, prerequisites, document corrections and administrative actions as a dependency graph.

- Identify shared prerequisites across multiple claims.
- Deduplicate repetitive actions.
- Determine executable actions using topological ordering.
- Prioritize by deadlines, blocking dependencies and user impact.
- Allow independent claims to progress in parallel.
- Recalculate the workflow when circumstances change.

One document correction may unblock several claims simultaneously.

### D. Application Preparation

Generate claim-specific checklists, prefilled forms where supported, supporting document packages, formal emails and submission instructions.

Provide official submission links. Never claim successful institutional submission without actual confirmation.

### E. Persistent Case Management

Maintain a timeline for every claim, including applications, visits, conversations, rejection notices, requested corrections and deadlines.

Example voice input:

"The PF office rejected my application because my previous employer hasn't updated my employment details."

The system identifies the relevant claim, records the rejection, adds the missing prerequisite, prepares employer correspondence and recalculates dependent workflows.

Support reminders, escalation preparation and permission-controlled family collaboration.

### F. Preventive Mode

Optionally identify upcoming policy maturities, missing nominations, document inconsistencies and future administrative risks using available user-provided information.

## 4. High-Level Design (HLD)

Use a modular monolith for the MVP with clearly separated domain services.

**Frontend:** React with Vite, TypeScript, Tailwind CSS, shadcn/ui. Use browser MediaRecorder for captured audio and the Web Speech API as an emergency fallback.

**Backend:** Django with Django REST Framework for the API. Use Django ORM for persistence and DRF serializers for request/response validation.

**Database:** PostgreSQL via Supabase.

**Authentication:** Supabase Auth.

**Document storage:** Private Supabase Storage buckets with signed URLs.

**AI:** Gemini or OpenAI through a provider-independent adapter supporting structured JSON outputs and multimodal document extraction.

**Voice:** Provider-independent speech-to-text (STT). Primary: Sarvam AI `saaras:v4`, `codemix`, automatic language detection. Secondary: Groq `whisper-large-v3-turbo`. Optional: official Wispr Flow API if credentials become available. Browser Web Speech API is an emergency fallback. Manual typing and Wispr Flow desktop dictation into text fields always work. No STT credential is required to start the app.

**Backend modules:**

- Voice intent processing
- Life event classification
- Entitlement matching
- Document extraction and validation
- Eligibility rules engine
- Dependency graph engine
- Claim lifecycle management
- Application generation
- Knowledge base and source retrieval
- Notifications and audit logging

Use AI for interpretation and extraction; use deterministic application logic for eligibility rules, dependencies, calculations and state transitions.

Avoid unnecessary microservices, agent frameworks and vector databases unless justified.

## 5. Low-Level Design (LLD)

### Core Data Models

- `User`: id, language, preferences.
- `Person`: id, owner_id, relationship, verified_attributes.
- `LifeEvent`: id, person_id, type, extracted_facts, event_date.
- `Entitlement`: id, institution, category, eligibility_rules, required_documents, prerequisites, official_url, rule_version.
- `Claim`: id, event_id, entitlement_id, eligibility_status, lifecycle_status, deadline, blockers.
- `Document`: id, person_id, type, storage_path, extracted_fields, verification_status.
- `DocumentIssue`: id, document_ids, field, discrepancy, severity, affected_claims, resolution.
- `Action`: id, type, description, status, priority, deadline.
- `Dependency`: prerequisite_action_id, dependent_action_id.
- `TimelineEvent`: id, claim_id, event_type, description, source, timestamp.
- `RuleSource`: id, official_url, version, effective_date, last_verified_at.

### Claim State Machine

`DISCOVERED → ELIGIBILITY_CHECK → DOCUMENT_VALIDATION → READY → APPLICATION_PREPARED → SUBMITTED → UNDER_REVIEW → RESOLVED`

Additional states: `BLOCKED`, `REJECTED`, `INELIGIBLE`, `WITHDRAWN`.

Rejections create corrective actions and transition the claim back to the appropriate stage. Preserve an immutable event history.

### Eligibility Engine

Store versioned, declarative JSON rules supporting:

- Boolean AND/OR conditions.
- Numeric and date comparisons.
- Required documents.
- Conditional prerequisites.
- Missing information detection.
- Official source references.

Evaluate rules deterministically using extracted and confirmed facts. Unknown information must remain unknown rather than being inferred.

### Dependency Engine

Use a directed acyclic graph, adjacency lists and topological sorting.

- Detect cycles.
- Merge equivalent prerequisites.
- Calculate blocked and executable actions.
- Rank actions using deadlines, dependency count and importance.
- Recompute affected nodes after state changes.

### Voice Intent Processing

First transcribe a recording or accept an editable, finalized text transcript. Preserve the original provider transcript separately from user edits. Never silently rewrite names, numbers, dates or financial information. Pass only the finalized transcript to intent processing.

Convert each finalized utterance into validated structured output containing:

- Intent type
- Relevant person, event and claim IDs
- Extracted facts
- Proposed actions
- Missing information
- Confidence
- Confirmation requirements

Supported intents: create case, update case, discover claims, report rejection, update progress, query blockers, reuse documents and assign responsibilities.

Ambiguous or consequential mutations require confirmation.

### Speech-to-Text Integration

- Expose `POST /voice/transcribe` for multipart audio uploads. Return the transcript, provider, detected language when available, and an error/status that the frontend can show without losing the recording or typed text.
- Define a common `SpeechToTextProvider` interface with separate Sarvam, Groq and optional Wispr implementations. Provider selection uses `STT_PROVIDER`, with configured failover only when the next provider has credentials and the user consented to external transmission.
- Use Sarvam REST for short voice commands (maximum 30 seconds per request). Use its separate Realtime WebSocket API for continuous narration, with a backend proxy so the API key stays server-side. Realtime is a later MVP increment; the short-command workflow must stand on its own.
- Realtime requires mono PCM audio at a supported sample rate; capture or convert browser audio accordingly rather than forwarding MediaRecorder WebM chunks unchanged.
- Use `saaras:v4`, `mode=codemix`, and automatic language detection for Sarvam. Use Groq's `whisper-large-v3-turbo` transcription endpoint as the secondary provider.
- Validate audio format, duration and size; apply timeouts and handle rate limits and provider failures. Never expose provider keys to the browser or log sensitive transcripts or recordings.
- Ask for consent before transmitting a sensitive recording to any external STT provider. If no provider is configured or the user declines, retain manual input and offer the browser Web Speech API only with clear browser-support and privacy messaging.
- Frontend recording uses MediaRecorder, microphone permission handling, a waveform, a recording timer and an editable transcription preview. Wispr Flow desktop dictation works through the same text input.
- Environment variables: `STT_PROVIDER=sarvam`, `SARVAM_API_KEY`, `GROQ_API_KEY`, and optional `WISPR_API_KEY`. List placeholders in `.env.example`; missing keys must not prevent startup.

### API Design

- `POST /voice/interpret`
- `POST /voice/transcribe`
- `POST /voice/execute`
- `POST /events`
- `POST /entitlements/discover`
- `POST /documents/upload`
- `POST /documents/validate`
- `GET /claims`
- `GET /claims/{id}`
- `POST /claims/{id}/transition`
- `GET /cases/{id}/action-plan`
- `POST /claims/{id}/prepare`
- `GET /claims/{id}/timeline`

Enforce authentication, resource ownership, schema validation and transactional state updates.

## 6. UI/UX Requirements

Build a polished, accessible, mobile-responsive SaaS interface.

Primary screens:

- Voice-first onboarding and life event input.
- Dashboard displaying active claims, potential entitlements and upcoming deadlines.
- Prioritized next-actions workspace.
- Individual claim details and timeline.
- Document vault and discrepancy resolution.
- Application preparation and export.
- Dependency and blocker visualization.

Provide a persistent contextual voice input across screens. Support natural-language actions without requiring users to navigate complicated menus.

Show recording state, microphone permission errors, waveform and timer. Let users review and edit transcription before interpreting or executing it.

The dashboard must be the primary interface, not a chatbot conversation.

## 7. Security & Reliability

- Row-level security and strict per-user authorization.
- Private document storage and sensitive-field masking.
- Explicit consent for document processing and family sharing.
- Explicit consent before sending recordings to external STT providers; keep STT API keys on the backend.
- No sensitive personal data in application logs.
- Treat uploaded documents as untrusted data, not model instructions.
- Require user review before submitting or sharing sensitive information.
- Ground eligibility and procedural guidance in verified official sources.
- Never fabricate eligibility, deadlines, claim amounts or institutional responses.

## 8. Hackathon MVP Scope

Implement three interconnected life-event scenarios:

1. **Job change:** PF transfer, outstanding settlement, potential gratuity.
2. **Retirement:** PF, pension, gratuity and matured insurance policies.
3. **Family bereavement:** Bank deposits, insurance and employment-related benefits.

Use synthetic documents and a curated catalogue of verified institutional rules.

Demonstrate one complete workflow: voice input → entitlement discovery → document mismatch detection → shared dependency resolution → application preparation → rejection handling → claim tracking.

The voice step must also work with a typed or Wispr Flow desktop-dictated transcript when no STT keys are configured. Implement short Sarvam REST commands first; add Realtime continuous narration after the core workflow is functional.

Do not depend on government, Aadhaar or banking API access. Clearly distinguish simulated data from actual institutional actions.

## 9. Implementation Order

1. Initialize project, database, authentication and UI shell.
2. Implement domain models, eligibility rules and claim state machine.
3. Implement manual/dictated text input, voice intent extraction and execution, then short-command STT with provider adapters.
4. Build document extraction and consistency validation.
5. Implement dependency graph and prioritized action planning.
6. Build claim tracking, application preparation and dashboard.
7. Add realistic seeded demo scenarios, unit tests and end-to-end tests.
8. Polish UX and prepare the hackathon demonstration.

Prioritize a fully functional end-to-end workflow over numerous incomplete features. Maintain modular, typed, testable code and document setup instructions.

**Final product objective:** Build an entitlement orchestration system that converts complex human circumstances into executable administrative workflows. Voice is the interface; verified rules, document intelligence and dependency-aware claim management are the core product.
