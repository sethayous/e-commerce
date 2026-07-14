"""Safe refresh-token session response schemas."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class RefreshTokenSessionResponse(BaseModel):
    """Refresh-token metadata without exposing the stored token hash."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    expires_at: datetime
    revoked: bool
    created_at: datetime
    user_agent: str | None = None
    ip_address: str | None = None
