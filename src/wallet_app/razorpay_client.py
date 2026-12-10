"""Razorpay's REST API, the few calls a wallet recharge needs (all free), and its two signatures.

Keys are passed in on every call (see src/config/wallet_config.razorpay_keys), so the mode they
belong to is always the one chosen when the call is made.
"""
import hashlib
import hmac
import logging
from typing import Any, Dict, List, Optional
import httpx
from src.config.wallet_config import (
    RAZORPAY_API_BASE, RAZORPAY_CONNECT_TIMEOUT_SECONDS, RAZORPAY_TIMEOUT_SECONDS, RazorpayKeys,
)

logger = logging.getLogger(__name__)


class RazorpayError(Exception):
    """Razorpay refused (status 4xx) or could not be reached / answered badly (status None or 5xx)."""

    def __init__(self, message: str, status: Optional[int] = None):
        super().__init__(message)
        self.message = message
        self.status = status


def _signature(secret: str, message: bytes) -> str:
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def checkout_signature_ok(key_secret: str, order_id: str, payment_id: str, signature: str) -> bool:
    """What Checkout hands back after a payment: HMAC-SHA256 of "order_id|payment_id" with the key secret."""
    expected = _signature(key_secret, f"{order_id}|{payment_id}".encode())
    return hmac.compare_digest(expected, str(signature or ""))


def webhook_signature_ok(webhook_secret: str, body: bytes, signature: str) -> bool:
    """X-Razorpay-Signature: HMAC-SHA256 of the raw request body with the webhook secret."""
    return hmac.compare_digest(_signature(webhook_secret, body), str(signature or ""))


class RazorpayClient:
    def __init__(self):
        self._client: Optional[httpx.AsyncClient] = None

    async def _http(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=RAZORPAY_API_BASE,
                timeout=httpx.Timeout(RAZORPAY_TIMEOUT_SECONDS, connect=RAZORPAY_CONNECT_TIMEOUT_SECONDS),
                headers={"User-Agent": "ScaleezyLogistics/1.0", "Accept": "application/json"})
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    async def _request(self, keys: RazorpayKeys, method: str, path: str, *, json: Any = None,
                       params: Optional[Dict[str, Any]] = None) -> Any:
        client = await self._http()
        try:
            response = await client.request(method, path, json=json, params=params,
                                            auth=(keys.key_id, keys.key_secret))
        except httpx.RequestError as exc:
            logger.error("Network error calling Razorpay %s %s: %s", method, path, exc)
            raise RazorpayError(f"Razorpay could not be reached: {exc.__class__.__name__}") from exc
        try:
            body = response.json() if response.content else None
        except ValueError:
            body = None
        if response.status_code >= 400:
            error = (body or {}).get("error") if isinstance(body, dict) else None
            message = (error or {}).get("description") if isinstance(error, dict) else None
            message = message or f"Razorpay answered HTTP {response.status_code}"
            logger.warning("Razorpay %s %s answered %s: %s", method, path, response.status_code, message)
            raise RazorpayError(message, status=response.status_code)
        if not isinstance(body, dict):
            raise RazorpayError("Razorpay's answer could not be read", status=response.status_code)
        return body

    async def create_order(self, keys: RazorpayKeys, *, amount: int, currency: str, receipt: str,
                           notes: Dict[str, str]) -> Dict[str, Any]:
        """A Razorpay order for `amount` paise; captured automatically once paid."""
        order = await self._request(keys, "POST", "/orders", json={
            "amount": amount, "currency": currency, "receipt": receipt, "notes": notes, "payment_capture": 1})
        if not order.get("id"):
            raise RazorpayError("Razorpay did not return an order ID")
        return order

    async def fetch_payment(self, keys: RazorpayKeys, payment_id: str) -> Dict[str, Any]:
        return await self._request(keys, "GET", f"/payments/{payment_id}")

    async def order_payments(self, keys: RazorpayKeys, order_id: str) -> List[Dict[str, Any]]:
        answer = await self._request(keys, "GET", f"/orders/{order_id}/payments")
        return list(answer.get("items") or [])

    async def refunds(self, keys: RazorpayKeys, payment_id: str) -> List[Dict[str, Any]]:
        answer = await self._request(keys, "GET", f"/payments/{payment_id}/refunds", params={"count": 100})
        return list(answer.get("items") or [])


razorpay_client = RazorpayClient()
