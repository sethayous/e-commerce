"""Portable SQLAlchemy column types shared by models."""

from __future__ import annotations

from sqlalchemy import JSON
from sqlalchemy.dialects.postgresql import JSONB

# PostgreSQL stores JSONB; SQLite (used by tests) falls back to JSON.
JSONType = JSON().with_variant(JSONB(), "postgresql")
