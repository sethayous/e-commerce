from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr

from app.models.enums.user import UserRole


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    username: str
    full_name: str
    phone: str | None = None
    role: UserRole
    is_active: bool
    is_email_verified: bool
    avatar_url: str | None = None
    aba_qr_url: str | None = None
    created_at: datetime
