"""Boutiques' shipping wallets: recharged through Razorpay, paid out of for courier bookings.

Bookings (called from src/boutique_app/shipments.py) follow the shipment's own states:
  booking starts    HOLD     the quoted rate moves from available to held; not enough = refused,
                             before anything is saved or sent to a courier
  BOOKED / moving   CAPTURE  the held money is spent
  FAILED/NOT_BOOKED RELEASE  the held money goes back
  UNKNOWN           -        stays held until `check` finds out
  CANCELLED         RELEASE or REFUND (whatever was held or spent goes back)
Anything a courier charges on top (weight disputes, returns, a fee for cancelling after pickup)
is an ADJUSTMENT by staff. A wallet that is not enabled changes nothing: bookings work as before.

Recharges: a Razorpay order per recharge; the money is added once, by whichever reports the
captured payment first: Checkout's handler (signature checked, then the payment fetched from
Razorpay), the webhook (signature checked), or the background check of waiting recharges.
Razorpay keeps its fee (GST included) out of each payment, so the wallet gets what reaches us:
the amount paid less the fee Razorpay reports on the payment.
Only Razorpay test mode is used for now (see src/config/wallet_config.py).
"""
import json
import logging
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Dict, List, Optional, Tuple
from src.boutique_app.shipment_schemas import BOOKED, CANCELLED, FAILED, JOURNEY, NOT_BOOKED
from src.config.wallet_config import (
    CHECKOUT_DESCRIPTION, CHECKOUT_NAME, CURRENCY, MIN_RECHARGE_PAISE, RECEIPT_PREFIX, RECHARGE_SYNC_MAX_AGE_HOURS,
    RECHARGE_SYNC_MIN_AGE_SECONDS, RazorpayKeys, RazorpayNotConfigured, razorpay_keys, webhook_secret,
)
from src.inventory_app.repository import utcnow
from src.wallet_app.razorpay_client import (
    RazorpayClient, RazorpayError, checkout_signature_ok, razorpay_client, webhook_signature_ok,
)
from src.wallet_app.repository import (
    CAPTURE, CAPTURED, CREATED, FAILED as RECHARGE_FAILED, HELD, PAID, REFUND, REFUNDED, RELEASE, RELEASED,
    InsufficientBalance, WalletRepository,
)

logger = logging.getLogger(__name__)

SPENT_STATUSES = {BOOKED, *JOURNEY}
NOT_BOOKED_STATUSES = {FAILED, NOT_BOOKED}
WEBHOOK_EVENTS = {"payment.captured", "order.paid", "payment.authorized", "payment.failed"}


class WalletError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def to_paise(rupees: Any) -> int:
    return int((Decimal(str(rupees)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def to_rupees(paise: Optional[int]) -> float:
    return round((paise or 0) / 100, 2)


def rupees_text(paise: int) -> str:
    return f"₹{(paise or 0) / 100:,.2f}"


def recharge_state() -> Dict[str, Any]:
    """Whether recharges can be made on this server, in which mode, and if not, why."""
    try:
        keys = razorpay_keys()
    except RazorpayNotConfigured as exc:
        return {"recharge_enabled": False, "recharge_mode": None, "recharge_message": str(exc)}
    return {"recharge_enabled": True, "recharge_mode": keys.mode, "recharge_message": None}


class WalletService:
    def __init__(self, repository: Optional[WalletRepository] = None, razorpay: Optional[RazorpayClient] = None):
        self.repository = repository or WalletRepository()
        self.razorpay = razorpay or razorpay_client

    # ================= Reading =================

    async def _boutique(self, boutique_id: str) -> Dict[str, Any]:
        boutique = await self.repository.get_boutique(boutique_id)
        if boutique is None:
            raise WalletError(404, "No such boutique: it is registered when it first adds a pickup address")
        return boutique

    async def wallet(self, boutique_id: str) -> Dict[str, Any]:
        await self._boutique(boutique_id)
        return await self.repository.ensure_wallet(boutique_id)

    async def summary(self, boutique_id: str) -> Dict[str, Any]:
        return {**await self.wallet(boutique_id), **recharge_state()}

    async def transactions(self, boutique_id: str, limit: int, before_id: Optional[int]) -> List[Dict[str, Any]]:
        await self._boutique(boutique_id)
        return await self.repository.list_transactions(boutique_id, limit, before_id)

    async def recharges(self, boutique_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        await self._boutique(boutique_id)
        return await self.repository.list_recharges(boutique_id, limit)

    # ================= Staff =================

    async def staff_list(self) -> Dict[str, Any]:
        return {"wallets": await self.repository.list_wallets(), **recharge_state()}

    async def set_enabled(self, boutique_id: str, enabled: bool, by: str) -> Dict[str, Any]:
        await self.wallet(boutique_id)
        wallet = await self.repository.set_enabled(boutique_id, enabled, by.strip())
        logger.info("Wallet of boutique %s %s by %s", boutique_id, "enabled" if enabled else "disabled", by)
        return {**wallet, **recharge_state()}

    async def adjust(self, boutique_id: str, amount_paise: int, reason: str, by: str) -> Dict[str, Any]:
        await self.wallet(boutique_id)
        row = await self.repository.adjust(boutique_id, amount_paise, reason.strip(), by.strip())
        logger.info("Wallet adjustment for boutique %s: %s paise by %s (%s)", boutique_id, amount_paise, by, reason)
        return row

    async def check(self) -> Dict[str, Any]:
        """Every wallet rebuilt from its transactions: available and held must match the sums,
        and held must match the bookings still waiting for a result."""
        problems = []
        totals = await self.repository.ledger_totals()
        for boutique_id, t in sorted(totals.items()):
            expected = {"available": t.get("ledger_available", 0), "held": t.get("ledger_held", 0)}
            for what in ("available", "held"):
                if t.get(what, 0) != expected[what]:
                    problems.append({"boutique_id": boutique_id, "what": f"{what} vs. transactions",
                                     "expected": to_rupees(expected[what]), "actual": to_rupees(t.get(what, 0))})
            if t.get("held", 0) != t.get("open_charges", 0):
                problems.append({"boutique_id": boutique_id, "what": "held vs. bookings waiting for a result",
                                 "expected": to_rupees(t.get("open_charges", 0)), "actual": to_rupees(t.get("held", 0))})
        if problems:
            logger.error("Wallet check found %s problem(s): %s", len(problems), problems)
        return {"ok": not problems, "wallets": sum(1 for t in totals.values() if "available" in t), "problems": problems}

    # ================= Bookings =================

    async def booking_brief(self, boutique_id: str) -> Dict[str, Any]:
        """For the quotes answer: is the wallet charged, and what is available."""
        wallet = await self.repository.get_wallet(boutique_id)
        if not wallet or not wallet["enabled"]:
            return {"wallet_enabled": False, "wallet_available": None}
        return {"wallet_enabled": True, "wallet_available": to_rupees(wallet["available_paise"])}

    async def hold_for_booking(self, boutique_id: str, rate: Any, order_number: str) -> Optional[Dict[str, Any]]:
        """Set the quoted rate aside before booking. None when the wallet is not charged (not
        enabled, or a free option); WalletError 402 when there is not enough."""
        wallet = await self.repository.get_wallet(boutique_id)
        if not wallet or not wallet["enabled"]:
            return None
        if rate is None:
            raise WalletError(409, "This courier option has no price, so it cannot be paid from the wallet: "
                                   "compare couriers again")
        amount = to_paise(rate)
        if amount <= 0:
            return None
        try:
            return await self.repository.hold(boutique_id, amount, order_number)
        except InsufficientBalance as exc:
            raise WalletError(402, f"Not enough money in the wallet: {rupees_text(amount)} needed, "
                                   f"{rupees_text(exc.available_paise)} available. Recharge the wallet and book again.")

    async def attach(self, charge: Optional[Dict[str, Any]], shipment_id: int) -> None:
        if charge:
            await self.repository.attach_charge(charge["id"], shipment_id)

    async def release(self, charge: Optional[Dict[str, Any]], why: str) -> None:
        """Give back money held for a booking that was never sent (e.g. a duplicate order number)."""
        if charge:
            await self.repository.move_charge(charge["id"], HELD, RELEASED, RELEASE, +1, -1, why)

    async def on_shipment(self, shipment: Optional[Dict[str, Any]]) -> None:
        """Settle the booking's money for the state the shipment is in now. Safe to call any number
        of times; never raises (a booking must not fail over its bookkeeping: `check` shows it)."""
        if not shipment:
            return
        try:
            charge = await self.repository.charge_for_shipment(shipment["id"])
            if charge is None:
                return
            status, number = shipment.get("status"), charge["order_number"]
            if status in SPENT_STATUSES:
                await self.repository.move_charge(charge["id"], HELD, CAPTURED, CAPTURE, 0, -1, f"Booked {number}")
            elif status in NOT_BOOKED_STATUSES:
                await self.repository.move_charge(charge["id"], HELD, RELEASED, RELEASE, +1, -1, f"Not booked: {number}")
            elif status == CANCELLED:
                if not await self.repository.move_charge(charge["id"], HELD, RELEASED, RELEASE, +1, -1,
                                                          f"Cancelled {number}"):
                    await self.repository.move_charge(charge["id"], CAPTURED, REFUNDED, REFUND, +1, 0,
                                                      f"Cancelled {number}: refunded")
        except Exception:
            logger.exception("Wallet: settling shipment %s (%s) failed", shipment.get("id"), shipment.get("status"))

    # ================= Recharges =================

    @staticmethod
    def _keys() -> RazorpayKeys:
        try:
            return razorpay_keys()
        except RazorpayNotConfigured as exc:
            raise WalletError(503, str(exc)) from exc

    async def own_recharge(self, boutique_id: str, recharge_id: int) -> Dict[str, Any]:
        recharge = await self.repository.get_recharge(recharge_id)
        if recharge is None or recharge["boutique_id"] != boutique_id:
            raise WalletError(404, "No such recharge for this boutique")
        return recharge

    async def start_recharge(self, boutique_id: str, amount_paise: int, by: Optional[str]) -> Dict[str, Any]:
        keys = self._keys()
        if amount_paise < MIN_RECHARGE_PAISE:
            raise WalletError(400, f"The smallest recharge is {rupees_text(MIN_RECHARGE_PAISE)} (Razorpay's minimum)")
        await self.wallet(boutique_id)
        recharge = await self.repository.create_recharge({
            "boutique_id": boutique_id, "amount_paise": amount_paise, "currency": CURRENCY, "mode": keys.mode,
            "status": CREATED, "created_by": (by or "").strip() or None})
        receipt = f"{RECEIPT_PREFIX}-{recharge['id']}"
        try:
            order = await self.razorpay.create_order(keys, amount=amount_paise, currency=CURRENCY, receipt=receipt, notes={
                "purpose": "shipping_wallet", "boutique_id": boutique_id, "recharge_id": str(recharge["id"])})
        except RazorpayError as exc:
            await self.repository.update_recharge(recharge["id"], {"status": RECHARGE_FAILED,
                                                                   "message": f"Razorpay refused: {exc.message}"})
            raise WalletError(502, f"Razorpay did not start the payment: {exc.message}") from exc
        recharge = await self.repository.update_recharge(recharge["id"], {"razorpay_order_id": order["id"]})
        return {"recharge": recharge, "checkout": {
            "key_id": keys.key_id, "order_id": order["id"], "amount": amount_paise, "currency": CURRENCY,
            "name": CHECKOUT_NAME, "description": CHECKOUT_DESCRIPTION, "receipt": receipt, "mode": keys.mode}}

    async def verify_recharge(self, boutique_id: str, recharge_id: int, order_id: str, payment_id: str,
                              signature: str) -> Dict[str, Any]:
        """Checkout's handler reports a payment: check its signature, then ask Razorpay about it."""
        recharge = await self.own_recharge(boutique_id, recharge_id)
        if recharge["status"] == PAID:
            return recharge
        if order_id != recharge["razorpay_order_id"]:
            raise WalletError(400, "This payment belongs to another recharge")
        keys = self._keys()
        if not checkout_signature_ok(keys.key_secret, order_id, payment_id, signature):
            logger.warning("Recharge %s: Checkout signature did not match", recharge_id)
            raise WalletError(400, "The payment could not be verified (its signature does not match)")
        try:
            payment = await self.razorpay.fetch_payment(keys, payment_id)
        except RazorpayError as exc:
            raise WalletError(502, f"Razorpay could not be asked about the payment: {exc.message}") from exc
        return await self._settle_payment(recharge, payment, "checkout")

    async def sync_recharge(self, boutique_id: str, recharge_id: int) -> Dict[str, Any]:
        recharge = await self.own_recharge(boutique_id, recharge_id)
        try:
            return await self._sync(recharge)
        except RazorpayError as exc:
            raise WalletError(502, f"Razorpay could not be asked: {exc.message}") from exc

    async def _sync(self, recharge: Dict[str, Any]) -> Dict[str, Any]:
        """Ask Razorpay what was paid against this recharge's order."""
        if recharge["status"] != CREATED or not recharge.get("razorpay_order_id"):
            return recharge
        payments = await self.razorpay.order_payments(self._keys(), recharge["razorpay_order_id"])
        if not payments:
            return await self.repository.note_recharge(recharge["id"], "No payment made yet.")
        order = {"captured": 0, "authorized": 1}
        best = sorted(payments, key=lambda p: (order.get(p.get("status"), 2), -int(p.get("created_at") or 0)))[0]
        return await self._settle_payment(recharge, best, "sync")

    async def _settle_payment(self, recharge: Dict[str, Any], payment: Dict[str, Any], via: str) -> Dict[str, Any]:
        """Credit a captured payment that matches the recharge (once); note anything else."""
        if recharge["status"] == PAID:
            return recharge
        if (payment.get("order_id") != recharge["razorpay_order_id"] or int(payment.get("amount") or 0) != recharge["amount_paise"]
                or str(payment.get("currency") or "").upper() != recharge["currency"]):
            logger.error("Recharge %s: Razorpay payment %s does not match (order %s, amount %s %s)", recharge["id"],
                         payment.get("id"), payment.get("order_id"), payment.get("amount"), payment.get("currency"))
            return await self.repository.note_recharge(
                recharge["id"], "Razorpay's payment does not match this recharge (order or amount): ask Scaleezy.")
        status = payment.get("status")
        if status == "captured":
            fee, tax = await self._fee(payment)
            message = None if fee is not None else "Razorpay did not report its fee, so the whole amount was added."
            if await self.repository.credit_recharge(recharge["id"], str(payment["id"]), via, fee, tax, message):
                logger.info("Recharge %s credited (%s paise paid, Razorpay fee %s, via %s)", recharge["id"],
                            recharge["amount_paise"], fee, via)
            return await self.repository.get_recharge(recharge["id"])
        if status == "authorized":
            return await self.repository.note_recharge(
                recharge["id"], "Paid; Razorpay has not captured it yet. The wallet is credited once it has.")
        if status == "failed":
            reason = payment.get("error_description") or "no reason given"
            return await self.repository.note_recharge(recharge["id"], f"The payment failed: {reason}. Try again.")
        return await self.repository.note_recharge(recharge["id"], f"Payment is {status or 'unknown'} at Razorpay.")

    async def _fee(self, payment: Dict[str, Any]) -> Tuple[Optional[int], Optional[int]]:
        """Razorpay's fee on a captured payment and its GST part, in paise, as Razorpay reports them
        (`fee` includes the GST). Asked again once when the payment at hand does not carry it."""
        if payment.get("fee") is None:
            try:
                payment = await self.razorpay.fetch_payment(self._keys(), str(payment["id"]))
            except (RazorpayError, WalletError) as exc:
                logger.warning("Payment %s: Razorpay's fee could not be fetched: %s", payment.get("id"), exc)
        fee, tax = payment.get("fee"), payment.get("tax")
        if fee is None:
            logger.error("Payment %s: Razorpay reported no fee; the whole amount is credited", payment.get("id"))
            return None, None
        return int(fee), (None if tax is None else int(tax))

    async def webhook(self, body: bytes, signature: str) -> Dict[str, Any]:
        secret = webhook_secret()
        if not secret:
            raise WalletError(503, "The Razorpay webhook is not set up on this server (RAZORPAY_WEBHOOK_SECRET)")
        if not webhook_signature_ok(secret, body, signature):
            logger.warning("Razorpay webhook with a wrong signature refused")
            raise WalletError(400, "Invalid signature")
        try:
            data = json.loads(body)
        except ValueError as exc:
            raise WalletError(400, "The body is not JSON") from exc
        event = data.get("event")
        payment = (((data.get("payload") or {}).get("payment") or {}).get("entity")) or {}
        if event not in WEBHOOK_EVENTS or not payment.get("order_id"):
            return {"handled": False}
        recharge = await self.repository.recharge_by_order(payment["order_id"])
        if recharge is None:
            return {"handled": False}  # a payment on the same Razorpay account that is not a wallet recharge
        await self._settle_payment(recharge, payment, "webhook")
        return {"handled": True}

    async def sync_waiting(self) -> int:
        """The background check: recharges still waiting, between a minute and two days old. How many got credited."""
        try:
            self._keys()
        except WalletError:
            return 0
        now = utcnow()
        credited = 0
        for recharge in await self.repository.waiting_recharges(
                now - timedelta(hours=RECHARGE_SYNC_MAX_AGE_HOURS), now - timedelta(seconds=RECHARGE_SYNC_MIN_AGE_SECONDS)):
            try:
                after = await self._sync(recharge)
            except Exception as exc:  # one recharge must not stop the rest
                logger.warning("Recharge %s check failed: %s", recharge["id"], exc)
                continue
            credited += after["status"] == PAID
        return credited


wallet_service = WalletService()
