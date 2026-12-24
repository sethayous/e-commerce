"""Shared password strength policy for registration and password changes."""

from __future__ import annotations

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128


def validate_password_strength(value: str) -> str:
    """Validate and return a password that satisfies the account policy."""
    if len(value) < MIN_PASSWORD_LENGTH:
        raise ValueError("Password must contain at least 8 characters")
    if len(value) > MAX_PASSWORD_LENGTH:
        raise ValueError("Password must contain at most 128 characters")
    if not any(char.isupper() for char in value):
        raise ValueError("Password must contain at least one uppercase letter")
    if not any(char.isdigit() for char in value):
        raise ValueError("Password must contain at least one digit")
    return value
