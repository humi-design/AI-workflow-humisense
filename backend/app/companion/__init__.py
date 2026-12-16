"""Layer 10 AI Companion: contextual employee productivity assistance."""

from app.companion.context import CompanionContextAssembler
from app.companion.contracts import ContextAssembly, ContextItem, ContextReference
from app.companion.service import CompanionService

__all__ = [
    "CompanionContextAssembler",
    "CompanionService",
    "ContextAssembly",
    "ContextItem",
    "ContextReference",
]
