from dataclasses import dataclass
from typing import Any, Protocol
from uuid import uuid4


@dataclass(frozen=True)
class ConnectorReceipt:
    """Simulated or future external submission acknowledgment."""

    connector_key: str
    external_ref: str
    is_mock: bool


class InsurerConnector(Protocol):
    """Unified interface for submitting approved packs/replies to an insurer.

    A mock adapter is used in version one. Future FHIR mapping for the National
    Health Claims Exchange (NHCX) should implement this same interface after
    verifying against the current official specification.
    """

    connector_key: str
    is_mock: bool

    def send_submission(self, payload: dict[str, Any]) -> ConnectorReceipt:
        """Record/transmit an already staff-approved submission pack."""

    def send_query_reply(self, payload: dict[str, Any]) -> ConnectorReceipt:
        """Record/transmit an already staff-approved reply to an insurer query."""


class MockInsurerConnector:
    """In-process synthetic insurer connector (no real network transmission)."""

    def __init__(self, connector_key: str = "mock_insurer_a") -> None:
        self.connector_key = connector_key
        self.is_mock = True

    def send_submission(self, payload: dict[str, Any]) -> ConnectorReceipt:
        if not payload.get("approved_by"):
            raise ValueError("Refusing to send submission without staff approval.")
        return ConnectorReceipt(
            connector_key=self.connector_key,
            external_ref=f"MOCK-SUB-{uuid4().hex[:10].upper()}",
            is_mock=True,
        )

    def send_query_reply(self, payload: dict[str, Any]) -> ConnectorReceipt:
        if not payload.get("approved_by"):
            raise ValueError("Refusing to send query reply without staff approval.")
        return ConnectorReceipt(
            connector_key=self.connector_key,
            external_ref=f"MOCK-QRY-{uuid4().hex[:10].upper()}",
            is_mock=True,
        )


def get_connector(connector_key: str) -> InsurerConnector:
    """Resolve an insurer connector by configuration key."""
    if connector_key.startswith("mock_"):
        return MockInsurerConnector(connector_key=connector_key)
    raise ValueError(
        f"Connector '{connector_key}' is not configured in v1. Only mock_* connectors are active."
    )
