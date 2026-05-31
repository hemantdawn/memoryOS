"""Shared API schemas.

These aliases keep the new layout explicit while the original Pydantic models
remain in root ``main.py`` during migration.
"""

from app.main import ChatRequest, ChatResponse, DeleteResponse, FamilyInviteCreateRequest
from app.main import FamilyMemberCreateRequest, LoginRequest, RegisterRequest

__all__ = [
    "ChatRequest",
    "ChatResponse",
    "DeleteResponse",
    "FamilyInviteCreateRequest",
    "FamilyMemberCreateRequest",
    "LoginRequest",
    "RegisterRequest",
]
