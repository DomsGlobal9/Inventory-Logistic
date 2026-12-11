"""The shipping wallet's endpoints.

/inventory/shops/{client_id}/wallet, /parcels, /shipping-price, /cod   for one shop (Inventory's server calls them)
/boutiques/{boutique_id}/wallet/bank-recharges, /weight-charges        for one boutique (the CRM's server)
A boutique's wallet itself, and online recharges for both: src/wallet_app/boutique_route.py
/staff/money/...                                                       ScaleEzy staff. Needs a key of its own
                                                                       (LOGISTICS_MONEY_KEYS): these add and take money.
"""
from datetime import date, datetime
from typing import Annotated, Any, Dict, List, Literal, Optional
from fastapi import APIRouter, BackgroundTasks, HTTPException, Path, Query
from fastapi.responses import Response
from src.boutique_app.shipment_repository import ShipmentRepository
from src.inventory_app.controller import call
from src.inventory_app.partners import describe_error
from src.inventory_app.repository import utcnow
from src.inventory_app.schemas import CashCollectedRequest
from src.inventory_app.services import inventory_service
from src.logistics_app.schemas import ShipmentAddress
from src.wallet_app import issues, nightly, rules
from src.wallet_app.balances import BANK, partner_accounts
from src.wallet_app.cod import cod_book
from src.wallet_app.ledger import Owner, ledger
from src.wallet_app.money import to_paise
from src.wallet_app.online import recharge_state
from src.wallet_app.rules import WalletError
from src.wallet_app.schemas import (
    BalanceIn, Because, BookRequest, ByRequest, ClaimPaid, CloseIssue, ConfirmRecharge, Correction, DecideBooking, DecideWeight, DisputeRequest, FailedDeliveryRequest,
    MarginRule, MoveMoney, OurRecharge, OwnerRef, ParcelPrices, Payout, PriceRequest, PriceView, RechargeRequest, RechargeView, RefundRequest, Settle, SettingsChange,
    ShopParcel, ShopParcelList, StaffRecharge, Statement, WalletChange, WalletView, WeightCharge, WeightView,
)
from src.wallet_app.services import wallet_service, with_names

ClientId = Annotated[str, Path(min_length=1, max_length=100, description="Inventory's clientId for the shop")]
ParcelId = Annotated[str, Path(min_length=1, max_length=100)]
RefKind = Annotated[Literal["parcel", "shipment"], Path(description="parcel (by parcel_id) or a boutique's shipment (by order number)")]
Before = Annotated[Optional[int], Query(ge=1)]
Limit = Annotated[int, Query(ge=1, le=200)]

router = APIRouter()
shop = APIRouter(prefix="/inventory/shops/{client_id}", tags=["Shop wallet and parcels"])
boutique = APIRouter(prefix="/boutiques/{boutique_id}", tags=["Boutique wallet"])
staff = APIRouter(prefix="/staff/money", tags=["Staff: money"])
actions = inventory_service.actions


# ================= The same for a shop and a boutique =================

async def _wallet(owner: Owner) -> Dict[str, Any]:
    return await wallet_service.view(await ledger.wallet_of(owner))


async def _wallet_id(owner: Owner) -> int:
    return (await ledger.wallet_of(owner))["id"]


async def _ask_recharge(owner: Owner, body: RechargeRequest) -> Dict[str, Any]:
    return await wallet_service.request_recharge(await _wallet_id(owner), body.amount_paise, body.utr, body.method, body.by, body.note)


def _owner_pages(target: APIRouter, prefix: str, kind: str, path_type: Any) -> None:
    """Payments by bank or UPI, and weight charges, for one owner only."""

    @target.get(f"{prefix}/bank-recharges", response_model=List[RechargeView], summary="Every payment into the wallet, newest first",
                name=f"{kind}_recharges")
    async def recharges(owner_id: path_type):
        return await call(wallet_service.list_recharges(wallet_id=await _wallet_id((kind, owner_id))))

    @target.post(f"{prefix}/bank-recharges", response_model=RechargeView, status_code=201, name=f"{kind}_ask_recharge",
                 summary="\"I have paid\": waits until ScaleEzy sees the money in the bank")
    async def ask(owner_id: path_type, body: RechargeRequest):
        return await call(_ask_recharge((kind, owner_id), body))

    @target.get(f"{prefix}/weight-charges", response_model=List[WeightView], summary="Extra weight the courier found", name=f"{kind}_weights")
    async def weights(owner_id: path_type):
        return await call(wallet_service.list_weights(await _wallet_id((kind, owner_id))))

    @target.post(f"{prefix}/weight-charges/{{weight_id}}/dispute", response_model=WeightView, name=f"{kind}_dispute_weight",
                 summary="Dispute it, within 3 days")
    async def dispute(owner_id: path_type, weight_id: int, body: DisputeRequest):
        return await call(wallet_service.dispute_weight(weight_id, await _wallet_id((kind, owner_id)), body.note))


_owner_pages(shop, "/wallet", "shop", Annotated[str, Path(alias="client_id", min_length=1, max_length=100)])
_owner_pages(boutique, "/wallet", "boutique", Annotated[str, Path(alias="boutique_id", min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$")])


# ================= A shop's wallet =================

@shop.get("/wallet", response_model=WalletView, summary="The shipping wallet")
async def shop_wallet(client_id: ClientId):
    async def read():
        return {**await _wallet(("shop", client_id)), **recharge_state()}
    return await call(read())


@shop.get("/wallet/entries", response_model=Statement, summary="The statement, newest first")
async def shop_statement(client_id: ClientId, before: Before = None, limit: Limit = 50, ref_id: Optional[str] = None):
    async def read():
        return await wallet_service.statement(await _wallet_id(("shop", client_id)), before, limit, ("parcel", ref_id) if ref_id else None)
    return await call(read())


# ================= A shop's parcels =================

@shop.post("/shipping-price", response_model=PriceView, summary="What sending this box costs, before it is closed (free)")
async def shipping_price(client_id: ClientId, body: PriceRequest):
    return await call(actions.price(client_id, body.location_id, body.model_dump(exclude={"location_id"}, exclude_none=True)))


@shop.get("/shipping-summary", summary="How many parcels are on each tab, the wallet, and the COD totals")
async def summary(client_id: ClientId):
    return await call(actions.summary(client_id))


@shop.get("/parcels", response_model=ShopParcelList, summary="The shop's parcels, newest first")
async def parcels(client_id: ClientId,
                  tab: Optional[Literal["to_book", "to_fix", "being_booked", "to_hand_over", "on_the_way", "failed_attempts", "returning", "delivered"]] = None,
                  q: Annotated[Optional[str], Query(max_length=60, description="Order, dispatch or tracking number")] = None,
                  since: Optional[datetime] = None, until: Optional[datetime] = None, limit: Limit = 50, offset: Annotated[int, Query(ge=0)] = 0):
    return await call(actions.list(client_id, tab, q, since, until, limit, offset))


@shop.get("/parcels/{parcel_id}", response_model=ShopParcel, summary="One parcel, with its timeline")
async def parcel(client_id: ClientId, parcel_id: ParcelId):
    return await call(actions.view(client_id, parcel_id))


@shop.post("/parcels/{parcel_id}/cancel", response_model=ShopParcel, summary="Cancel before pickup; the price comes back")
async def cancel(client_id: ClientId, parcel_id: ParcelId, body: ByRequest):
    return await call(actions.cancel(client_id, parcel_id, body.by))


@shop.get("/parcels/{parcel_id}/prices", response_model=ParcelPrices, summary="Every courier for a parcel waiting for one (free; asks the couriers)")
async def prices(client_id: ClientId, parcel_id: ParcelId):
    return await call(actions.prices(client_id, parcel_id))


@shop.post("/parcels/{parcel_id}/book", response_model=ShopParcel, summary="Book the courier the shop picked (charged)")
async def book(client_id: ClientId, parcel_id: ParcelId, body: BookRequest):
    return await call(actions.book_chosen(client_id, parcel_id, body.price_id, body.by))


@shop.post("/parcels/{parcel_id}/book-again", response_model=ShopParcel, summary="Try again after fixing the problem (charged)")
async def book_again(client_id: ClientId, parcel_id: ParcelId):
    return await call(actions.book_again(client_id, parcel_id))


@shop.post("/parcels/{parcel_id}/accept-price", response_model=ShopParcel, summary="Accept the new price of a parcel that waited (charged)")
async def accept_price(client_id: ClientId, parcel_id: ParcelId):
    return await call(actions.accept_price(client_id, parcel_id))


@shop.post("/parcels/{parcel_id}/pickup-request", summary="The courier did not come: ask again")
async def pickup_request(client_id: ClientId, parcel_id: ParcelId):
    return await call(actions.request_pickup(client_id, parcel_id))


def _pdf(content: bytes, name: str) -> Response:
    return Response(content=content, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{name}.pdf"'})


@shop.get("/parcels/{parcel_id}/label", summary="The label, as a PDF", response_class=Response)
async def label(client_id: ClientId, parcel_id: ParcelId):
    return _pdf(await call(actions.label(client_id, parcel_id)), "label")


@shop.get("/parcels/{parcel_id}/manifest", summary="The handover sheet, as a PDF", response_class=Response)
async def manifest(client_id: ClientId, parcel_id: ParcelId):
    return _pdf(await call(actions.manifest(client_id, parcel_id)), "handover")


@shop.post("/parcels/{parcel_id}/failed-delivery", response_model=ShopParcel, summary="After a failed delivery: try again, or send it back")
async def failed_delivery(client_id: ClientId, parcel_id: ParcelId, body: FailedDeliveryRequest):
    return await call(actions.failed_delivery(client_id, parcel_id, body.action, body.reattempt_date, body.remark, body.phone, body.address, body.by))


@shop.put("/parcels/{parcel_id}/delivery-address", response_model=ShopParcel, summary="New address before pickup, same PIN code")
async def delivery_address(client_id: ClientId, parcel_id: ParcelId, body: ShipmentAddress, by: Annotated[str, Query(min_length=1, max_length=200)]):
    return await call(actions.change_address(client_id, parcel_id, body.model_dump(), by))


@shop.post("/parcels/{parcel_id}/paid", response_model=ShopParcel, summary="The customer paid the shop: the courier collects no cash")
async def paid(client_id: ClientId, parcel_id: ParcelId, body: ByRequest):
    return await call(actions.mark_paid(client_id, parcel_id, body.by))


@shop.get("/cod", summary="Cash on delivery: expected, received, paid out, and late")
async def cod(client_id: ClientId):
    return await call(actions.cod(client_id))


# ================= Staff: wallets =================

@staff.get("/wallets", summary="Every wallet, and whether our own money covers them")
async def wallets():
    async def everything():
        settings, rows = await rules.current(), []
        for wallet in await ledger.all_wallets():
            rows.append({**await wallet_service.view(wallet, settings), "owners": wallet["owners"], "enforced": wallet["enforced"],
                         "cod_set_off_agreed_at": wallet["cod_set_off_agreed_at"]})
        return {"wallets": rows, "safety": await partner_accounts.safety()}
    return await call(everything())


@staff.put("/wallets/by-owner", summary="The wallet of a shop or boutique (made empty if it has none)")
async def wallet_by_owner(body: OwnerRef):
    return await call(_wallet((body.kind, body.owner_id)))


@staff.get("/wallets/{wallet_id}/entries", summary="One wallet's statement, with the names of who did it")
async def staff_entries(wallet_id: int, before: Before = None, limit: Limit = 50):
    return await call(wallet_service.statement(wallet_id, before, limit))


@staff.patch("/wallets/{wallet_id}", response_model=WalletView, summary="Limits and switches of one wallet (never its money)")
async def change_wallet(wallet_id: int, body: WalletChange, background: BackgroundTasks):
    async def change():
        await wallet_service.wallet(wallet_id)
        values = {k: getattr(body, k) for k in body.model_fields_set if k in ("name", "enforced", "extra_limit_paise", "low_balance_paise")}
        if "enforced" in values:
            values.update(enforced_by=body.by, enforced_at=utcnow())
        if "cod_set_off_agreed" in body.model_fields_set:
            values.update(cod_set_off_agreed_at=utcnow() if body.cod_set_off_agreed else None, cod_set_off_agreed_by=body.by)
        return await wallet_service.view(await ledger.change_wallet(wallet_id, **values))
    changed = await call(change())
    background.add_task(inventory_service.booking.book_waiting)
    return changed


@staff.post("/wallets/{wallet_id}/owners", summary="Let another shop or boutique of the same client use this wallet")
async def share_wallet(wallet_id: int, body: OwnerRef):
    async def share():
        await wallet_service.wallet(wallet_id)
        if not await ledger.share((body.kind, body.owner_id), wallet_id):
            raise WalletError(409, "That shop's own wallet has been used already. Move its money first.")
        return {"wallet_id": wallet_id, "owners": await ledger.owners_of(wallet_id)}
    return await call(share())


@staff.post("/wallets/{wallet_id}/recharges", response_model=RechargeView, status_code=201, summary="A payment you can see in the bank: added at once")
async def staff_recharge(wallet_id: int, body: StaffRecharge, background: BackgroundTasks):
    done = await call(wallet_service.staff_recharge(wallet_id, body.amount_paise, body.utr, body.method, body.by, body.note))
    background.add_task(inventory_service.booking.book_waiting)  # parcels that waited for this money
    return done


@staff.post("/wallets/{wallet_id}/corrections", summary="Put a mistake right with a second line")
async def correct(wallet_id: int, body: Correction, background: BackgroundTasks):
    line = await call(wallet_service.correct(wallet_id, body.amount_paise, body.reason, body.by, body.request_id))
    background.add_task(inventory_service.booking.book_waiting)
    return line


@staff.post("/wallets/{wallet_id}/move", summary="Money that went to the wrong shop: move it")
async def move(wallet_id: int, body: MoveMoney, background: BackgroundTasks):
    lines = await call(wallet_service.move(wallet_id, body.to_wallet_id, body.amount_paise, body.reason, body.by, body.request_id))
    background.add_task(inventory_service.booking.book_waiting)
    return {"lines": lines}


@staff.post("/wallets/{wallet_id}/settle", summary="A shop that left: bring the wallet to zero")
async def settle(wallet_id: int, body: Settle):
    return await call(wallet_service.settle(wallet_id, body.reason, body.by, body.request_id))


# ---------- Recharges to confirm ----------

@staff.get("/recharges", response_model=List[RechargeView], summary="Recharges; waiting ones oldest first")
async def staff_recharges(state: Optional[Literal["PENDING", "CONFIRMED", "REJECTED", "REVERSED"]] = None, wallet_id: Optional[int] = None):
    return await call(wallet_service.list_recharges(state, wallet_id))


@staff.post("/recharges/{recharge_id}/confirm", response_model=RechargeView, summary="The money is in the bank")
async def confirm(recharge_id: int, body: ConfirmRecharge, background: BackgroundTasks):
    done = await call(wallet_service.confirm_recharge(recharge_id, body.by, body.amount_paise))
    background.add_task(inventory_service.booking.book_waiting)
    return done


@staff.post("/recharges/{recharge_id}/reject", response_model=RechargeView, summary="No such payment")
async def reject(recharge_id: int, body: Because):
    return await call(wallet_service.reject_recharge(recharge_id, body.by, body.reason))


@staff.post("/recharges/{recharge_id}/reverse", response_model=RechargeView, summary="The bank took a confirmed payment back")
async def reverse(recharge_id: int, body: Because):
    return await call(wallet_service.reverse_recharge(recharge_id, body.by, body.reason))


# ---------- Settings and margins ----------

@staff.get("/settings", summary="Every setting, its history, and the margin rules")
async def settings():
    async def everything():
        return {"settings": await rules.current(), "history": await rules.history(), "margin_rules": await rules.list_margin_rules()}
    return await call(everything())


@staff.put("/settings", summary="Change settings (only what is sent)")
async def change_settings(body: SettingsChange, background: BackgroundTasks):
    changes = {k: getattr(body, k) for k in body.model_fields_set if k != "by"}
    if not changes:
        raise HTTPException(status_code=400, detail="Nothing to change.")
    done = await call(rules.change(changes, body.by))
    background.add_task(inventory_service.booking.book_waiting)
    return done


@staff.post("/margins", status_code=201, summary="A new margin from a day on, for everyone or one wallet")
async def add_margin(body: MarginRule):
    async def add():
        if body.wallet_id is not None:
            await wallet_service.wallet(body.wallet_id)
        if body.starts_at is not None and body.starts_at.tzinfo is None:
            raise WalletError(400, "Give the start with its time zone, e.g. 2026-12-15T00:00:00+05:30")
        return await rules.add_margin_rule(body.margin_paise, body.by, body.wallet_id, body.starts_at)
    return await call(add())


# ---------- One parcel's money ----------

async def _owner(kind: str, ref_id: str) -> Owner:
    if kind == "parcel":
        row = await inventory_service.repository.get_parcel(ref_id)
        if row:
            return "shop", row["client_id"]
    else:
        rows = await ShipmentRepository().list_shipments(order_number=ref_id)
        if rows:
            return "boutique", rows[0]["boutique_id"]
    raise WalletError(404, f"No {kind} {ref_id}")


@staff.post("/{kind}/{ref_id}/refund", summary="The partner gave something back (COD fee, less weight): so do we")
async def refund(kind: RefKind, ref_id: str, body: RefundRequest):
    return await call(wallet_service.refund((kind, ref_id), body.amount_paise, body.reason, body.by, body.request_id))


@staff.post("/{kind}/{ref_id}/weight-charge", response_model=WeightView, status_code=201, summary="The courier found more weight")
async def weight_charge(kind: RefKind, ref_id: str, body: WeightCharge):
    return await call(wallet_service.weight_charge((kind, ref_id), body.cost_paise, body.charged_kg, body.packed_kg, body.proof_url, body.by))


@staff.get("/weight-charges", summary="Weight charges; state=DISPUTED for the ones to decide")
async def weight_charges(state: Optional[Literal["CHARGED", "DISPUTED", "WON", "LOST"]] = None):
    return await call(wallet_service.list_weights(state=state))


@staff.post("/weight-charges/{weight_id}/decide", response_model=WeightView, summary="The dispute is won (money back) or lost")
async def decide_weight(weight_id: int, body: DecideWeight):
    return await call(wallet_service.decide_weight(weight_id, body.won, body.by, body.note))


@staff.post("/{kind}/{ref_id}/claim-paid", summary="The partner paid for lost goods: owed to the shop")
async def claim_paid(kind: RefKind, ref_id: str, body: ClaimPaid):
    async def claim():
        new = await cod_book.claim_paid(await _owner(kind, ref_id), (kind, ref_id), body.amount_paise, body.by, body.note)
        if not new:
            raise WalletError(409, "The claim of this parcel has been entered already.")
        return {"recorded": True}
    return await call(claim())


# ---------- Parcels that need staff ----------

@staff.post("/parcels/{parcel_id}/decide", summary="No clear answer for an hour: you looked in the partner's panel, so which is it?")
async def decide(parcel_id: ParcelId, body: DecideBooking):
    async def settle_it():
        row = await inventory_service.repository.get_parcel(parcel_id)
        if row is None:
            raise WalletError(404, f"No parcel {parcel_id}")
        if not await inventory_service.booking.decide(row, body.booked, body.model_dump(exclude={"booked", "by"}), body.by):
            raise WalletError(409, "This parcel is not waiting for an answer.")
        return await inventory_service.get_parcel(parcel_id)
    return await call(settle_it())


@staff.post("/parcels/{parcel_id}/approve-extra", summary="Book the dearer courier; we pay the difference")
async def approve_extra(parcel_id: ParcelId, body: ByRequest):
    async def approve():
        row = await inventory_service.repository.get_parcel(parcel_id)
        if row is None:
            raise WalletError(404, f"No parcel {parcel_id}")
        if row["state"] != "WAITING_FOR_SCALEEZY":
            raise WalletError(409, "This parcel is not waiting for us.")
        rows = inventory_service.booking.repository
        await rows.save(parcel_id, extra_approved=True)
        await rows.note_status(parcel_id, row["state"], utcnow(), "Extra cost approved", body.by)
        await inventory_service.book(parcel_id, again=True)
        return await inventory_service.get_parcel(parcel_id)
    return await call(approve())


# ---------- Our own accounts ----------

Account = Annotated[Literal["shiprocket", "ithink", "bank"], Path(description="bank = our bank account that recharges go into")]


@staff.get("/accounts", summary="What is in our partner accounts and how long it lasts")
async def accounts():
    return await call(partner_accounts.overview())


@staff.post("/accounts/{account}/balance", summary="Type in a balance (iThink, the bank)")
async def set_balance(account: Account, body: BalanceIn, background: BackgroundTasks):
    async def save():
        await partner_accounts.record(account, body.balance_paise, body.by, note=body.note)
        await partner_accounts.warn()
        return await partner_accounts.overview()
    done = await call(save())
    background.add_task(inventory_service.booking.book_waiting)
    return done


@staff.post("/accounts/{account}/recharge", summary="You recharged our account: waiting parcels are tried again")
async def our_recharge(account: Account, body: OurRecharge, background: BackgroundTasks):
    async def save():
        if account == BANK:
            raise WalletError(400, "Type in the bank's balance instead.")
        await partner_accounts.add_recharge(account, body.amount_paise, body.by, body.note)
        await partner_accounts.warn()
        return await partner_accounts.overview()
    done = await call(save())
    background.add_task(inventory_service.booking.book_waiting)
    return done


# ---------- Cash on delivery ----------

@staff.get("/cod", summary="Every shop's cash: expected, received, to pay")
async def staff_cod():
    async def everything():
        return [{"wallet_id": w["id"], "name": w["name"], "owners": w["owners"], "set_off_agreed": bool(w["cod_set_off_agreed_at"]),
                 "wallet_balance_paise": w["balance_paise"], **await cod_book.totals(w["id"])} for w in await ledger.all_wallets()]
    return await call(everything())


@staff.get("/cod/{wallet_id}/entries", summary="One shop's COD book")
async def cod_entries(wallet_id: int, before: Before = None, limit: Limit = 50):
    async def entries():
        return await with_names(await cod_book.list_entries(wallet_id, before, limit))
    return await call(entries())


@staff.post("/cod/import/{day}", summary="iThink paid out this day and the money is in our bank: record it, parcel by parcel")
async def import_cod(day: date, body: ByRequest):
    async def run():
        try:
            answer = await inventory_service.booking.partners.remittance(day)
        except Exception as exc:
            raise WalletError(502, f"iThink's remittance could not be read: {describe_error(exc)}") from exc
        paid = {row["awb"]: row for row in answer["shipments"] if row.get("awb") and (row.get("amount") or 0) > 0}
        mine = await inventory_service.booking.repository.by_awb(list(paid))
        theirs = {s["awb"]: s for s in await ShipmentRepository().list_shipments(awbs=list(paid), limit=max(len(paid), 1))}
        recorded, unknown = 0, []
        for awb, row in paid.items():
            if awb in mine:
                if not (await cod_book.of_parcel(("parcel", mine[awb]["parcel_id"])))["RECEIVED"]:
                    await inventory_service.record_cash(mine[awb]["parcel_id"], CashCollectedRequest(amount=row["amount"], by=body.by))
                    recorded += 1
            elif awb in theirs:
                recorded += await cod_book.receive(("boutique", theirs[awb]["boutique_id"]), ("shipment", theirs[awb]["order_number"]),
                                                   to_paise(row["amount"]), body.by)
            else:
                unknown.append(row)
        return {"date": day, "paid": len(paid), "recorded": recorded, "already": len(paid) - recorded - len(unknown), "unknown": unknown}
    return await call(run())


@staff.post("/shipment/{order_number}/cash", summary="A boutique parcel's cash reached our bank")
async def shipment_cash(order_number: str, body: CashCollectedRequest):
    async def record():
        new = await cod_book.receive(await _owner("shipment", order_number), ("shipment", order_number), to_paise(body.amount), body.by or "staff")
        return {"recorded": new}
    return await call(record())


@staff.post("/cod/{wallet_id}/payouts", status_code=201, summary="You paid a shop its cash")
async def pay_out(wallet_id: int, body: Payout, background: BackgroundTasks):
    done = await call(cod_book.pay_out(wallet_id, body.amount_paise, body.bank_ref.strip().upper(), body.by, body.set_off_paise, body.note))
    background.add_task(inventory_service.booking.book_waiting)
    return done


# ---------- What staff have to look at ----------

@staff.get("/issues", summary="Everything that needs a person")
async def list_issues(state: Literal["OPEN", "CLOSED"] = "OPEN", kind: Optional[str] = None):
    return await call(issues.list_issues(state, kind))


@staff.post("/issues/{issue_id}/close", summary="Done")
async def close_issue(issue_id: int, body: CloseIssue):
    async def close():
        row = await issues.close_by_id(issue_id, body.by, body.note)
        if row is None:
            raise WalletError(404, f"No issue {issue_id}")
        return row
    return await call(close())


@staff.post("/nightly", summary="Run the nightly check now")
async def run_nightly():
    return await call(nightly.run(inventory_service.booking.partners))


router.include_router(shop)
router.include_router(boutique)
router.include_router(staff)
