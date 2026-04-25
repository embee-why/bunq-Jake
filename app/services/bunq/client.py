import unicodedata

import httpx
from app.core.config import settings


def _ascii_safe(value: str) -> str:
    """Strip non-ASCII characters so a string can be used in an HTTP header.
    NFKD normalization first turns 'é' → 'e', smart quotes → straight quotes;
    anything that has no ASCII equivalent (em-dash, emoji) is dropped."""
    return unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")


class BunqClient:
    def __init__(self, session_token: str, user_id: int):
        self.token = session_token
        self.user_id = user_id
        self.base = settings.bunq_base_url

    def _headers(self, content_type: str = "application/json") -> dict:
        return {
            "X-Bunq-Client-Authentication": self.token,
            "Content-Type": content_type,
        }

    def upload_attachment(self, image_bytes: bytes, description: str = "Claim evidence") -> str:
        resp = httpx.post(
            f"{self.base}/user/{self.user_id}/attachment-public",
            content=image_bytes,
            headers={
                **self._headers("application/octet-stream"),
                "X-Bunq-Attachment-Description": _ascii_safe(description),
            }
        )
        resp.raise_for_status()
        return str(resp.json()["Response"][0]["Id"]["id"])

    def add_account_note(self, account_id: int, note: str) -> None:
        httpx.post(
            f"{self.base}/user/{self.user_id}/monetary-account/{account_id}/note-text",
            json={"content": note},
            headers=self._headers()
        ).raise_for_status()

    def create_draft_payment(self, account_id: int, amount_eur: float,
                              iban: str, name: str, description: str,
                              attachment_ids: list[str]) -> dict:
        payload = {
            "amount": {"value": f"{amount_eur:.2f}", "currency": "EUR"},
            "counterparty_alias": {"type": "IBAN", "value": iban, "name": name},
            "description": description,
            "number_of_required_accepts": 1,
            "attachment": [{"id": att_id} for att_id in attachment_ids]
        }
        resp = httpx.post(
            f"{self.base}/user/{self.user_id}/monetary-account/{account_id}/draft-payment",
            json=payload,
            headers=self._headers()
        )
        resp.raise_for_status()
        return resp.json()

    def register_webhook(self, account_id: int, callback_url: str) -> None:
        payload = {"notification_filters": [
            {"category": "PAYMENT", "notification_target": callback_url},
            {"category": "DRAFT_PAYMENT", "notification_target": callback_url}
        ]}
        httpx.post(
            f"{self.base}/user/{self.user_id}/monetary-account/{account_id}/notification-filter-url",
            json=payload,
            headers=self._headers()
        ).raise_for_status()
