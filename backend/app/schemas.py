from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

Name = Annotated[
    str, StringConstraints(min_length=1, max_length=100, strip_whitespace=True)
]
Party = Annotated[int, Field(ge=1, le=100)]
Password = Annotated[str, Field(min_length=10, max_length=128)]


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize(cls, email):
        email = email.strip().lower()
        if (
            "@" not in email
            or email.startswith("@")
            or email.endswith("@")
            or any(c.isspace() for c in email)
        ):
            raise ValueError("Enter a valid email address.")
        return email


class Register(Credentials):
    password: Password
    name: Name


class Onboard(BaseModel):
    name: Name
    branch: Name


class NewBranch(BaseModel):
    name: Name


class NewStaff(Register):
    role: Literal["manager", "waiter", "cleaner", "receptionist"]
    section: str = Field(default="", max_length=80)


class NewTable(BaseModel):
    label: Name
    capacity: Party
    section: Name = "Main dining"
    combine_group: Name | None = None
    waiter_id: int | None = None


class Layout(BaseModel):
    x: float = Field(ge=0, le=100)
    y: float = Field(ge=0, le=100)
    w: float = Field(ge=7, le=100)
    h: float = Field(ge=7, le=100)


class TableAction(BaseModel):
    action: Literal[
        "arrive", "depart", "clean", "service", "reserve", "release", "unknown"
    ]
    party: Party | None = None
    source: Literal["manual", "demo"] = "manual"


class QueueJoin(BaseModel):
    name: Name
    party: Party
    phone: str | None = Field(default=None, max_length=32)
    consent: bool = False
    notification_channel: Literal["sms", "whatsapp"] | None = None


class QueueAction(BaseModel):
    status: Literal["seated", "cancelled", "ready"]
    tables: list[int] = Field(default_factory=list, max_length=10)


class NewTask(BaseModel):
    title: Name
    assignee_id: int | None = None
    minutes: int = Field(default=30, ge=1, le=10080)


class NewReservation(BaseModel):
    table_id: int
    name: Name
    party: Party
    starts_at: datetime
    ends_at: datetime


class Settings(BaseModel):
    service_minutes: int = Field(ge=1, le=120)
    queue_minutes: int = Field(ge=1, le=300)
    default_dining_minutes: int = Field(ge=5, le=360)
    timezone: str = Field(min_length=1, max_length=80)
    average_spend: int = Field(ge=0, le=100000000)
    retention_days: int = Field(ge=7, le=730)


class ResetPassword(BaseModel):
    token: str = Field(min_length=16, max_length=100)
    password: Password
