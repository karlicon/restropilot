"""Contracts for billing and delivery adapters.

Callers are responsible for verified provider webhooks, consent, and persisted
idempotency. The operations service does not initiate checkout or delivery.
"""

from dataclasses import dataclass
from typing import Literal, Protocol


@dataclass(frozen=True)
class CheckoutRequest:
    restaurant_id: int
    provider_price_id: str
    idempotency_key: str
    success_url: str
    cancel_url: str
    mode: Literal["sandbox"] = "sandbox"


@dataclass(frozen=True)
class CheckoutSession:
    provider: Literal["stripe", "razorpay"]
    external_id: str
    url: str


class BillingProvider(Protocol):
    def create_checkout(self, request: CheckoutRequest) -> CheckoutSession:
        """Create a sandbox checkout session for a configured price."""
        ...


@dataclass(frozen=True)
class DeliveryRequest:
    channel: Literal["email", "sms", "whatsapp"]
    recipient: str
    template_id: str
    parameters: dict[str, str]
    idempotency_key: str


class NotificationProvider(Protocol):
    def send(self, request: DeliveryRequest) -> str:
        """Send an approved template and return its provider message ID."""
        ...
