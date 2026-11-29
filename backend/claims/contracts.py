from dataclasses import asdict, dataclass
from typing import TypeAlias
from uuid import UUID


@dataclass(frozen=True)
class ActorContext:
    """MVP actor context. Authentication can populate profile_id later."""

    profile_id: UUID | None = None


@dataclass(frozen=True)
class DiscoverEntitlements:
    pass


@dataclass(frozen=True)
class UpdateConfirmedFacts:
    facts: dict


@dataclass(frozen=True)
class ReportRejection:
    claim_id: UUID
    reason: str


@dataclass(frozen=True)
class ResolveAction:
    action_id: UUID
    document_id: UUID | None = None


@dataclass(frozen=True)
class PrepareApplication:
    claim_id: UUID


@dataclass(frozen=True)
class UpdateClaimStatus:
    claim_id: UUID
    status: str


@dataclass(frozen=True)
class GetClaimStatus:
    claim_id: UUID


@dataclass(frozen=True)
class GetBlockers:
    claim_id: UUID | None = None


@dataclass(frozen=True)
class GetNextActions:
    claim_id: UUID | None = None


@dataclass(frozen=True)
class ExplainDocumentIssue:
    issue_id: UUID


DomainCommand: TypeAlias = (
    DiscoverEntitlements
    | UpdateConfirmedFacts
    | ReportRejection
    | ResolveAction
    | PrepareApplication
    | UpdateClaimStatus
    | GetClaimStatus
    | GetBlockers
    | GetNextActions
    | ExplainDocumentIssue
)


@dataclass
class DomainResult:
    outcome: str
    operation: dict
    snapshot: dict
    response_facts: dict
    error: dict | None = None

    def as_dict(self) -> dict:
        return asdict(self)


__all__ = [
    "ActorContext",
    "DiscoverEntitlements",
    "UpdateConfirmedFacts",
    "ReportRejection",
    "ResolveAction",
    "PrepareApplication",
    "UpdateClaimStatus",
    "GetClaimStatus",
    "GetBlockers",
    "GetNextActions",
    "ExplainDocumentIssue",
    "DomainCommand",
    "DomainResult",
]
