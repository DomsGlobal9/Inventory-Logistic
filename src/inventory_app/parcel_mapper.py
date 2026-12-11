"""Turn Inventory's parcel.ready payload into our booking request.

Everything a person has to fix (no PIN code, an unknown store, an item without HSN, ...) is
raised as ParcelProblem with a sentence they can act on; the parcel then waits in
NEEDS_ATTENTION instead of failing silently.
"""
import re
from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, List, Optional
from pydantic import ValidationError
from src.config.order_config import MAX_ITEM_PRICE
from src.inventory_app.partners import neutral
from src.inventory_app.schemas import ParcelReady
from src.logistics_app.schemas import (
    BookShipmentRequest, QuoteQuery, ShipmentAddress, ShipmentItem, ShipmentPickup,
)
from src.pincode_app.services import postal_code_service

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PIN_IN_TEXT = re.compile(r"(?<!\d)[1-9]\d{5}(?!\d)")
ADDRESS_LINE_MAX = 150
CITY_MAX = 30


class ParcelProblem(Exception):
    """Something about the parcel a person has to sort out before it can be booked.
    `message` is for our staff; `shop` is what the shop reads (no partner named)."""

    def __init__(self, message: str, shop: Optional[str] = None):
        super().__init__(message)
        self.message = message
        self.shop = shop or neutral(message)


def read_payload(payload: Dict[str, Any]) -> ParcelReady:
    try:
        return ParcelReady.model_validate(payload)
    except ValidationError as exc:
        fields = ", ".join(".".join(str(p) for p in e["loc"]) for e in exc.errors()[:5])
        raise ParcelProblem(f"Inventory's parcel is missing or has unreadable fields: {fields}") from exc


def phone_10_digits(raw: Optional[str]) -> str:
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if not re.fullmatch(r"[6-9]\d{9}", digits):
        raise ParcelProblem(f"The customer's phone number '{raw or ''}' is not a 10-digit Indian mobile number")
    return digits


def customer_pincode(parcel: ParcelReady) -> str:
    given = (parcel.customer.address.pincode or "").strip()
    if re.fullmatch(r"[1-9]\d{5}", given):
        return given
    found = set(PIN_IN_TEXT.findall(parcel.customer.address.text or ""))
    if len(found) == 1:
        return found.pop()
    raise ParcelProblem("The delivery address has no PIN code. Ask the shop for it, then book the parcel again")


def split_address(text: str, limit: int = ADDRESS_LINE_MAX) -> tuple:
    """One block of text → (line 1, line 2), cut at a comma or space when it is long."""
    text = re.sub(r"\s+", " ", text or "").strip(" ,")
    if len(text) <= limit:
        return text, None
    cut = max(text.rfind(",", 0, limit), text.rfind(" ", 0, limit))
    cut = cut if cut > 20 else limit
    return text[:cut].strip(" ,"), text[cut:].strip(" ,") or None


def city_and_state(pincode: str) -> tuple:
    details = postal_code_service.get_internal_details(pincode)
    city = (details or {}).get("district")
    state = (details or {}).get("state")
    if not city or not state:
        raise ParcelProblem(f"PIN code {pincode} is not in our PIN code list, so its city and state are unknown")
    return city[:CITY_MAX], state


def customer_email(parcel: ParcelReady) -> str:
    email = (parcel.customer.email or "").strip()
    if EMAIL.match(email):
        return email
    raise ParcelProblem("Inventory sent no customer email, and both delivery partners need one",
                        shop="The courier needs the customer's email. Add it on the customer, then pack the order again.")


def order_day(parcel: ParcelReady) -> date:
    try:
        return date.fromisoformat((parcel.order_date or "")[:10])
    except ValueError:
        return date.today()


@dataclass
class PreparedParcel:
    """Everything needed to quote and book one parcel, already checked."""

    order_number: str
    order_date: date
    pickup: ShipmentPickup
    customer: ShipmentAddress
    items: List[ShipmentItem]
    cod: bool
    discount: float
    weight: float
    length: float
    breadth: float
    height: float
    declared_value: float

    def quote_query(self) -> QuoteQuery:
        return QuoteQuery(
            pickup_postcode=self.pickup.postcode, delivery_postcode=self.customer.pincode, weight=self.weight,
            cod=self.cod, length=self.length, breadth=self.breadth, height=self.height,
            declared_value=self.declared_value,
        )

    def booking(self, provider: str, courier_id: str) -> BookShipmentRequest:
        try:
            return BookShipmentRequest(
                provider=provider, courier_id=courier_id, order_number=self.order_number, order_date=self.order_date,
                pickup=self.pickup, customer=self.customer, items=self.items,
                payment="cod" if self.cod else "prepaid", weight=self.weight, length=self.length,
                breadth=self.breadth, height=self.height, discount=self.discount,
            )
        except ValidationError as exc:
            raise ParcelProblem(f"Cannot book with {provider}: {exc.errors()[0]['msg']}") from exc


def prepare(payload: Dict[str, Any], pickup: Optional[Dict[str, Any]]) -> PreparedParcel:
    """Check the parcel and the store's pickup mapping. Raises ParcelProblem with what to fix."""
    parcel = read_payload(payload)
    store = parcel.pickup.name or parcel.pickup.location_id
    if pickup is None:
        raise ParcelProblem(
            f"Store '{store}' (store ID {parcel.pickup.location_id}) is not linked to a partner pickup address yet. "
            "See Clients, Store addresses, or link it by hand, then book again",
            shop=f"ScaleEzy is setting up courier pickups for {store}. You don't need to do anything.")
    if not pickup.get("shiprocket_location") and not pickup.get("ithink_warehouse_id"):
        raise ParcelProblem(f"Store '{store}' has neither a Shiprocket pickup location nor an iThink warehouse",
                            shop=f"ScaleEzy is setting up courier pickups for {store}. You don't need to do anything.")

    pincode = customer_pincode(parcel)
    city, state = city_and_state(pincode)
    line_1, line_2 = split_address(parcel.customer.address.text)
    if len(line_1) < 3:
        raise ParcelProblem("The delivery address is empty")
    if not parcel.customer.name.strip():
        raise ParcelProblem("The customer has no name")

    items = []
    for item in parcel.items:
        hsn = (item.hsn_code or "").strip()
        if len(hsn) < 2:
            raise ParcelProblem(f"Item {item.sku or item.name} has no HSN code in Inventory; set it there, then book again")
        if item.selling_price > MAX_ITEM_PRICE:
            raise ParcelProblem(
                f"Item {item.sku or item.name} costs ₹{item.selling_price:g}, above the ₹{MAX_ITEM_PRICE:g} test limit "
                "(MAX_ITEM_PRICE in src/config/order_config.py). Raise the limit to book real orders",
                shop="Courier booking is still being tested, so this parcel cannot be booked yet. ScaleEzy will tell you.")
        items.append(ShipmentItem(name=item.name[:200], sku=(item.sku or None) and item.sku[:50],
                                  quantity=item.units, price=item.selling_price, hsn_code=hsn[:10]))

    items_total = round(sum(i.quantity * i.price for i in items), 2)
    cod = parcel.payment.method.strip().upper() == "COD" and parcel.payment.cod_amount > 0
    discount = 0.0
    if cod:
        # Both partners collect the order total (items − discount). Inventory's cod_amount is what is
        # still owed, so an advance already paid becomes a discount on this parcel.
        if parcel.payment.cod_amount > items_total + 0.01:
            raise ParcelProblem(
                f"Cash to collect (₹{parcel.payment.cod_amount:g}) is more than this parcel's items (₹{items_total:g}); "
                "a courier can only collect up to the parcel's value")
        discount = round(items_total - parcel.payment.cod_amount, 2)

    try:
        return PreparedParcel(
            order_number=(parcel.dispatch_number or parcel.order_number or parcel.parcel_id)[:50],
            order_date=order_day(parcel),
            pickup=ShipmentPickup(postcode=pickup["postcode"], shiprocket_location=pickup.get("shiprocket_location"),
                                  ithink_warehouse_id=pickup.get("ithink_warehouse_id")),
            customer=ShipmentAddress(name=parcel.customer.name.strip(), phone=phone_10_digits(parcel.customer.phone),
                                     email=customer_email(parcel), address=line_1, address_2=line_2, city=city,
                                     state=state, pincode=pincode),
            items=items,
            cod=cod,
            discount=discount,
            weight=parcel.package.weight_kg,
            length=max(parcel.package.length_cm, 1),
            breadth=max(parcel.package.breadth_cm, 1),
            height=max(parcel.package.height_cm, 1),
            declared_value=parcel.sub_total or items_total,
        )
    except ValidationError as exc:
        error = exc.errors()[0]
        raise ParcelProblem(f"{'.'.join(str(p) for p in error['loc'])}: {error['msg']}") from exc
