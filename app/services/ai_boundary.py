"""Future-proof integration boundaries for Apache-2.0 local AI and FR-15.6 anonymisation.

Phase 1 implements NO AI models, embeddings, or ML dependencies. Future AI providers
must connect exclusively through permission-checked backend services rather than direct
database access.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from app.core.permissions import Permission
from app.models.user import SessionContext
from app.security.authorization import require_permission


@dataclass(frozen=True, slots=True)
class AIProviderMetadata:
    """Descriptor for a future offline local AI provider."""

    provider_name: str
    license_id: str  # Must comply with Apache-2.0 licensing requirement
    supports_tamil: bool
    supports_english: bool


class InvestigationAIProvider(Protocol):
    """Contract for future local LLM / RAG / translation / voice providers."""

    def metadata(self) -> AIProviderMetadata: ...

    def summarize_authorized_text(self, *, text: str, language: str) -> str: ...


class CaseAnonymisationBoundary(Protocol):
    """Reserved contract for FR-15.6 restricted Administrator anonymisation workflow."""

    def anonymise_closed_case(self, session: SessionContext, *, case_id: UUID) -> None: ...


class InvestigationToolGateway:
    """Permission-checked service gateway mediating all future AI tool calls."""

    def __init__(self, *, inactivity_timeout_minutes: int = 30) -> None:
        self._timeout_minutes = inactivity_timeout_minutes

    def verify_ai_invocation_allowed(self, session: SessionContext | None) -> SessionContext:
        """Ensure only an active Investigating Officer can invoke investigation AI tools."""
        return require_permission(
            session,
            Permission.AI_INVESTIGATION_ASSIST,
            inactivity_timeout_minutes=self._timeout_minutes,
        )

    def verify_anonymisation_allowed(self, session: SessionContext | None) -> SessionContext:
        """Ensure only an active Administrator can invoke the future FR-15.6 workflow."""
        return require_permission(
            session,
            Permission.CASE_ANONYMISE,
            inactivity_timeout_minutes=self._timeout_minutes,
        )
