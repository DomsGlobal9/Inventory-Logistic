"""Recharging a wallet online, through ScaleEzy's own Razorpay account.

A Razorpay order per recharge. The money is added once, by whichever reports the captured payment
first: Checkout's handler (signature checked, then the payment fetched from Razorpay), the webhook
(signature checked), or the background check of waiting recharges. The browser is never believed.

Razorpay keeps its fee (GST included) out of each payment. By default the wallet gets what reached
us, the amount less the fee Razorpay reports; the setting `razorpay_fee_paid_by` = scaleezy adds the
whole amount instead. A refund or a lost dispute at Razorpay takes the money out of the wallet again.
"""
import json
import logging
from datetime import timedelta
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy import and_, select, update
from sqlalchemy.exc import IntegrityError
from src.config.wallet_config import (
    CHECKOUT_DESCRIPTION, CHECKOUT_NAME, CURRENCY, RECEIPT_PREFIX, RECHARGE_SYNC_MAX_AGE_HOURS, RECHARGE_SYNC_MIN_AGE_SECONDS,
    RazorpayKeys, RazorpayNotConfigured, is_play_money, razorpay_keys, webhook_secret,
)
from src.core.db import get_engine
from src.inventory_app.repository import _row, utcnow
from src.wallet_app import issues, rules
from src.wallet_app.ledger import Owner, ledger
from src.wallet_app.models import razorpay_recharges as recharges
from src.wallet_app.money import rupees
from src.wallet_app.razorpay_client import RazorpayClient, RazorpayError, checkout_signature_ok, razorpay_client, webhook_signature_ok
from src.wallet_app.rules import WalletError
from src.wallet_app.services import wallet_service

logger = logging.getLogger(__name__)

CREATED, PAID, FAILED = "CREATED", "PAID", "FAILED"
PAYMENT_EVENTS = {"payment.captured", "order.paid", "payment.authorized", "payment.failed"}


def recharge_state() -> Dict[str, Any]:
    """Whether recharges can be made online on this server, in which mode, and if not, why."""
    try:
        keys = razorpay_keys()
    except RazorpayNotConfigured as exc:
        return {"recharge_enabled": False, "recharge_mode": None, "recharge_message": str(exc)}
    return {"recharge_enabled": True, "recharge_mode": keys.mode, "recharge_message": None}


class OnlineRecharges:
    def __init__(self, razorpay: Optional[RazorpayClient] = None):
        self.razorpay = razorpay or razorpay_client

    # ================= The rows =================

    async def _one(self, where) -> Optional[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            return _row((await conn.execute(select(recharges).where(where))).first())

    async def get(self, recharge_id: int) -> Optional[Dict[str, Any]]:
        return await self._one(recharges.c.id == recharge_id)

    async def _change(self, recharge_id: int, **values: Any) -> Dict[str, Any]:
        """Anything about a recharge that is still waiting; one already credited is never touched."""
        async with get_engine().begin() as conn:
            await conn.execute(update(recharges).where(and_(recharges.c.id == recharge_id, recharges.c.status != PAID)).values(
                updated_at=utcnow(), **values))
        return await self.get(recharge_id)

    async def list(self, owner: Owner, limit: int = 50) -> List[Dict[str, Any]]:
        wallet = await ledger.wallet_of(owner)
        async with get_engine().connect() as conn:
            return [_row(r) for r in await conn.execute(select(recharges).where(
                recharges.c.wallet_id == wallet["id"]).order_by(recharges.c.id.desc()).limit(limit))]

    async def _own(self, owner: Owner, recharge_id: int) -> Dict[str, Any]:
        row, wallet = await self.get(recharge_id), await ledger.find(owner)
        if row is None or wallet is None or row["wallet_id"] != wallet["id"]:
            raise WalletError(404, "No such recharge for this wallet")
        return row

    @staticmethod
    def _keys(mode: Optional[str] = None) -> RazorpayKeys:
        try:
            return razorpay_keys(mode)
        except RazorpayNotConfigured as exc:
            raise WalletError(503, str(exc)) from exc

    # ================= Start =================

    async def start(self, owner: Owner, amount: int, by: Optional[str]) -> Dict[str, Any]:
        keys = self._keys()
        least = (await rules.current())["min_recharge_paise"]
        if amount < least:
            raise WalletError(400, f"The smallest recharge is {rupees(least, True)}")
        wallet, now = await ledger.wallet_of(owner), utcnow()
        async with get_engine().begin() as conn:
            done = await conn.execute(recharges.insert().values(
                wallet_id=wallet["id"], owner_kind=owner[0], owner_id=owner[1], amount_paise=amount, currency=CURRENCY, mode=keys.mode,
                status=CREATED, created_by=(by or "").strip() or None, taken_back_paise=0, created_at=now, updated_at=now))
            recharge_id = done.inserted_primary_key[0]
        receipt = f"{RECEIPT_PREFIX}-{recharge_id}"
        try:
            order = await self.razorpay.create_order(keys, amount=amount, currency=CURRENCY, receipt=receipt, notes={
                "purpose": "shipping_wallet", f"{owner[0]}_id": owner[1], "recharge_id": str(recharge_id)})
        except RazorpayError as exc:
            await self._change(recharge_id, status=FAILED, message=f"Razorpay refused: {exc.message}")
            if exc.status == 401:
                await issues.open_issue("razorpay-login", "razorpay-login", f"Razorpay refuses our keys ({exc.message}): nobody can "
                                        "recharge online. Put the keys on the server right.", "urgent")
            raise WalletError(502, f"Razorpay did not start the payment: {exc.message}. Nothing was charged.") from exc
        await issues.close_issue("razorpay-login", note="The keys work again")
        recharge = await self._change(recharge_id, razorpay_order_id=order["id"])
        return {"recharge": recharge, "checkout": {
            "key_id": keys.key_id, "order_id": order["id"], "amount": amount, "currency": CURRENCY, "name": CHECKOUT_NAME,
            "description": CHECKOUT_DESCRIPTION, "receipt": receipt, "mode": keys.mode}}

    # ================= Paid? Asked three ways, credited once =================

    async def verify(self, owner: Owner, recharge_id: int, order_id: str, payment_id: str, signature: str) -> Dict[str, Any]:
        """Checkout's handler reports a payment: check its signature, then ask Razorpay about it."""
        recharge = await self._own(owner, recharge_id)
        if recharge["status"] == PAID:
            return recharge
        if order_id != recharge["razorpay_order_id"]:
            raise WalletError(400, "This payment belongs to another recharge")
        keys = self._keys(recharge["mode"])
        if not checkout_signature_ok(keys.key_secret, order_id, payment_id, signature):
            logger.warning("Recharge %s: Checkout signature did not match", recharge_id)
            raise WalletError(400, "The payment could not be verified (its signature does not match)")
        try:
            payment = await self.razorpay.fetch_payment(keys, payment_id)
        except RazorpayError as exc:
            raise WalletError(502, f"Razorpay could not be asked about the payment: {exc.message}. If you paid, the wallet is "
                                   "filled by itself in a few minutes.") from exc
        return await self._settle(recharge, payment, "checkout")

    async def sync(self, owner: Owner, recharge_id: int) -> Dict[str, Any]:
        try:
            return await self._sync(await self._own(owner, recharge_id))
        except RazorpayError as exc:
            raise WalletError(502, f"Razorpay could not be asked: {exc.message}") from exc

    async def _sync(self, recharge: Dict[str, Any]) -> Dict[str, Any]:
        """Ask Razorpay what was paid against this recharge's order."""
        if recharge["status"] != CREATED or not recharge["razorpay_order_id"]:
            return recharge
        payments = await self.razorpay.order_payments(self._keys(recharge["mode"]), recharge["razorpay_order_id"])
        if not payments:
            return await self._change(recharge["id"], message="No payment made yet.")
        rank = {"captured": 0, "authorized": 1}
        best = min(payments, key=lambda p: (rank.get(p.get("status"), 2), -int(p.get("created_at") or 0)))
        return await self._settle(recharge, best, "sync")

    async def sync_waiting(self) -> int:
        """The background check: recharges still waiting, between a minute and two days old. How many got credited."""
        now, credited = utcnow(), 0
        async with get_engine().connect() as conn:
            waiting = [_row(r) for r in await conn.execute(select(recharges).where(and_(
                recharges.c.status == CREATED, recharges.c.razorpay_order_id.is_not(None),
                recharges.c.created_at >= now - timedelta(hours=RECHARGE_SYNC_MAX_AGE_HOURS),
                recharges.c.created_at <= now - timedelta(seconds=RECHARGE_SYNC_MIN_AGE_SECONDS))))]
        for recharge in waiting:
            try:
                credited += (await self._sync(recharge))["status"] == PAID
            except Exception as exc:  # one recharge must not stop the rest
                logger.warning("Recharge %s check failed: %s", recharge["id"], exc)
        async with get_engine().connect() as conn:
            unread = [r.id for r in await conn.execute(select(recharges.c.id).where(and_(
                recharges.c.status == PAID, recharges.c.refunds_checked_at.is_(None),
                recharges.c.paid_at >= now - timedelta(hours=RECHARGE_SYNC_MAX_AGE_HOURS))))]
        for recharge_id in unread:
            await self._refunds_before(recharge_id)
        return credited

    async def _settle(self, recharge: Dict[str, Any], payment: Dict[str, Any], via: str) -> Dict[str, Any]:
        """Credit a captured payment that matches the recharge (once); note anything else."""
        status, payment_id = payment.get("status"), str(payment.get("id") or "")
        if recharge["status"] == PAID:
            if status == "captured" and payment_id != recharge["razorpay_payment_id"]:
                await issues.open_issue("razorpay-paid-twice", f"razorpay-paid-twice:{payment_id}", f"Recharge {recharge['id']} was paid a second "
                                        f"time ({payment_id}). It was added once: refund the other payment in Razorpay.", "urgent")
            return recharge
        if (payment.get("order_id") != recharge["razorpay_order_id"] or int(payment.get("amount") or 0) != recharge["amount_paise"]
                or str(payment.get("currency") or "").upper() != recharge["currency"]):
            logger.error("Recharge %s: Razorpay payment %s does not match", recharge["id"], payment_id)
            if status == "captured":
                await issues.open_issue("razorpay-differs", f"razorpay-differs:{payment_id}", f"Payment {payment_id} does not match recharge "
                                        f"{recharge['id']} of {rupees(recharge['amount_paise'])} (order, amount or currency). Nothing was added; "
                                        "look at it in Razorpay.", "urgent")
            return await self._change(recharge["id"], message="Razorpay's payment does not match this recharge (order or amount): ask Scaleezy.")
        if is_play_money(recharge["mode"]):
            return await self._change(recharge["id"], message="Paid in Razorpay's test mode: no real money, so nothing was added.")
        if status == "captured":
            await self._credit(recharge, payment, via)
            await self._refunds_before(recharge["id"])
            return await self.get(recharge["id"])
        if status == "authorized":
            return await self._change(recharge["id"], message="Paid; Razorpay has not captured it yet. The wallet is credited once it has.")
        if status == "failed":
            why = str(payment.get("error_description") or "no reason given").rstrip(". ")
            return await self._change(recharge["id"], message=f"The payment failed: {why}. Try again.")
        if status == "created":
            return await self._change(recharge["id"], message="The payment was started but not finished.")
        return await self._change(recharge["id"], message=f"Payment is {status or 'unknown'} at Razorpay.")

    async def _credit(self, recharge: Dict[str, Any], payment: Dict[str, Any], via: str) -> None:
        fee, tax = await self._fee(recharge, payment)
        amount, payment_id, now = recharge["amount_paise"], str(payment["id"]), utcnow()
        shop_pays = (await rules.current())["razorpay_fee_paid_by"] == "shop"
        credited = amount - (min(max(fee or 0, 0), amount) if shop_pays else 0)
        note = f"Online recharge {recharge['id']} ({recharge['mode']} payment {payment_id})"
        if fee:
            note += f": paid {rupees(amount, True)}, Razorpay fee {rupees(fee, True)}" + (f" incl. GST {rupees(tax, True)}" if tax else "")
            note += "" if shop_pays else ", paid by ScaleEzy"
        try:
            async with get_engine().begin() as conn:
                # The status is the lock: whoever changes it first adds the money, in the same transaction.
                mine = await conn.execute(update(recharges).where(and_(recharges.c.id == recharge["id"], recharges.c.status != PAID)).values(
                    status=PAID, razorpay_payment_id=payment_id, credited_via=via, paid_at=now, updated_at=now, fee_paise=fee, tax_paise=tax,
                    credited_paise=credited,
                    message=None if fee is not None else "Razorpay did not report its fee, so the whole amount was added."))
                if not mine.rowcount:
                    return
                payin = await wallet_service.add_online_payment(conn, recharge["wallet_id"], credited, payment_id, recharge["created_by"], note)
                await conn.execute(update(recharges).where(recharges.c.id == recharge["id"]).values(payin_id=payin["id"]))
        except IntegrityError:
            return  # this payment was credited already
        logger.info("Recharge %s credited: %s of %s paise, via %s", recharge["id"], credited, amount, via)

    async def _refunds_before(self, recharge_id: int) -> None:
        """A refund told before the money was added had nothing to take from. So once the money is in, ask
        Razorpay for the payment's refunds; each is taken once, whoever tells us. Not reached: asked again later."""
        recharge = await self.get(recharge_id)
        if recharge["status"] != PAID or recharge["refunds_checked_at"]:
            return
        try:
            refunds = await self.razorpay.refunds(self._keys(recharge["mode"]), recharge["razorpay_payment_id"])
        except (RazorpayError, WalletError) as exc:
            logger.warning("Recharge %s: its refunds could not be read yet: %s", recharge_id, exc)
            return
        for refund in refunds:
            if refund.get("status") == "processed":
                await self._take_back(recharge, f"online-refund:{refund['id']}", int(refund.get("amount") or 0), "Refunded at Razorpay")
        if any(refund.get("status") == "pending" for refund in refunds):
            return  # Razorpay is still at it (seconds, sometimes days): asked again, and its message comes too
        async with get_engine().begin() as conn:
            await conn.execute(update(recharges).where(recharges.c.id == recharge_id).values(refunds_checked_at=utcnow()))

    async def _fee(self, recharge: Dict[str, Any], payment: Dict[str, Any]) -> Tuple[Optional[int], Optional[int]]:
        """Razorpay's fee on a captured payment (GST included) and its GST part, as Razorpay reports them.
        Asked again once when the payment at hand does not carry it."""
        if payment.get("fee") is None:
            try:
                payment = await self.razorpay.fetch_payment(self._keys(recharge["mode"]), str(payment["id"]))
            except (RazorpayError, WalletError) as exc:
                logger.warning("Payment %s: Razorpay's fee could not be fetched: %s", payment.get("id"), exc)
        fee, tax = payment.get("fee"), payment.get("tax")
        return (None, None) if fee is None else (int(fee), None if tax is None else int(tax))

    # ================= Razorpay tells us =================

    async def webhook(self, body: bytes, signature: str) -> Dict[str, Any]:
        secret = webhook_secret()
        if not secret:
            raise WalletError(503, "The Razorpay webhook is not set up on this server (RAZORPAY_WEBHOOK_SECRET)")
        if not webhook_signature_ok(secret, body, signature):
            logger.warning("Razorpay webhook with a wrong signature refused")
            raise WalletError(400, "Invalid signature")
        try:
            data = json.loads(body)
            event, payload = str(data.get("event")), data.get("payload") or {}
        except (ValueError, AttributeError) as exc:
            raise WalletError(400, "The body is not a Razorpay event") from exc

        def entity(name: str) -> Dict[str, Any]:
            holder = payload.get(name) if isinstance(payload, dict) else None
            found = holder.get("entity") if isinstance(holder, dict) else None
            return found if isinstance(found, dict) else {}
        if event in PAYMENT_EVENTS and entity("payment").get("order_id"):
            recharge = await self._one(recharges.c.razorpay_order_id == entity("payment")["order_id"])
            if recharge:  # else a payment on the same Razorpay account that is not a wallet recharge
                await self._settle(recharge, entity("payment"), "webhook")
                return {"handled": True}
        elif event == "refund.processed" and entity("refund").get("id") and entity("refund").get("payment_id"):
            refund = entity("refund")
            recharge = await self._one(recharges.c.razorpay_payment_id == refund["payment_id"])
            if recharge:
                await self._take_back(recharge, f"online-refund:{refund['id']}", int(refund.get("amount") or 0), "Refunded at Razorpay")
                return {"handled": True}
        elif event.startswith("payment.dispute.") and entity("dispute").get("id") and entity("dispute").get("payment_id"):
            return {"handled": await self._dispute(event.rsplit(".", 1)[1], entity("dispute"))}
        return {"handled": False}

    async def _dispute(self, step: str, dispute: Dict[str, Any]) -> bool:
        """The payer's bank questions a payment. Only a lost dispute costs money; staff hear of every one."""
        recharge = await self._one(recharges.c.razorpay_payment_id == dispute["payment_id"])
        if recharge is None:
            return False
        key, amount = f"razorpay-dispute:{dispute['id']}", int(dispute.get("amount_deducted") or dispute.get("amount") or 0)
        if step == "lost":
            await self._take_back(recharge, f"online-dispute:{dispute['id']}", amount, "The bank took the payment back")
        if step in ("lost", "won", "closed"):
            await issues.close_issue(key, note=f"Dispute {step}")
        else:
            await issues.open_issue("razorpay-dispute", key, f"The payment of recharge {recharge['id']} ({rupees(amount)}) is disputed at the bank. "
                                    "Answer it in Razorpay before its deadline.", "urgent")
        return True

    async def _take_back(self, recharge: Dict[str, Any], key: str, amount: int, reason: str) -> None:
        """Out of the wallet again, once per refund, and never more than went in."""
        async with get_engine().begin() as conn:
            row = _row((await conn.execute(select(recharges).where(recharges.c.id == recharge["id"]).with_for_update())).first())
            take = min(amount, (row["credited_paise"] or 0) - row["taken_back_paise"])
            if row["status"] != PAID or take <= 0 or await ledger.entry(key, conn):
                return
            taken = row["taken_back_paise"] + take
            if await wallet_service.take_back_online(conn, row["payin_id"], take, key, reason, everything=taken >= row["credited_paise"]):
                await conn.execute(update(recharges).where(recharges.c.id == row["id"]).values(taken_back_paise=taken, updated_at=utcnow()))


online_recharges = OnlineRecharges()
