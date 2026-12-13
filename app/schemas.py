"""Request bodies."""

from typing import Optional

from pydantic import BaseModel, Field


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=1, max_length=200)


class VenueIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: str = Field(default="hall", min_length=1, max_length=30)
    capacity: int = Field(default=1, ge=1, le=1000)


class SlotIn(BaseModel):
    venue_id: str = Field(min_length=1, max_length=64)
    starts_at: str = Field(min_length=10, max_length=40)
    duration_minutes: int = Field(default=60, ge=5, le=480)
    capacity: Optional[int] = Field(default=None, ge=1, le=1000)


class BookingIn(BaseModel):
    slot_id: str = Field(min_length=1, max_length=64)
    client_name: str = Field(min_length=1, max_length=120)
    client_phone: Optional[str] = Field(default=None, max_length=40)
    participants: int = Field(default=1, ge=1, le=1000)