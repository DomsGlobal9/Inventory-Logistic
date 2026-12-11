"""Everything a boutique's shipment needs from the partners, behind one small interface (swapped
for a fake in tests). Only `book` is charged."""
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple
import httpx
from src.config.boutique_config import LABEL_MAX_BYTES
from src.config.inventory_config import ITHINK_LABEL_PAGE_SIZE
from src.inventory_app import partners as inventory_partners
from src.ithink_app.ithink_ndr_app.schemas import NdrAction, NdrRequest
from src.ithink_app.ithink_ndr_app.services import ithink_ndr_service
from src.ithink_app.ithink_orders_app.schemas import OrderQuery
from src.ithink_app.ithink_orders_app.services import ithink_orders_service
from src.ithink_app.ithink_remittance_app.services import ithink_remittance_service
from src.ithink_app.ithink_shipping_app.schemas import LabelOptions
from src.ithink_app.ithink_shipping_app.services import ithink_shipping_service
from src.logistics_app.schemas import BookShipmentRequest, QuoteQuery
from src.logistics_app.services import logistics_service
from src.shiprocket_app.shiprocket_account_app.schemas import StatementQuery
from src.shiprocket_app.shiprocket_account_app.services import shiprocket_account_service
from src.shiprocket_app.shiprocket_courier_app.services import shiprocket_courier_service
from src.shiprocket_app.shiprocket_orders_app.schemas import OrderListQuery, UpdateDeliveryAddressRequest
from src.shiprocket_app.shiprocket_orders_app.services import shiprocket_orders_service
from src.shiprocket_app.shiprocket_shipments_app.services import shiprocket_shipments_service

ITHINK_TRACK_BATCH = 10
ITHINK_BILL_BATCH = 25
STATEMENT_MAX_PAGES = 50


class ShipmentPartners:
    async def quotes(self, query: QuoteQuery) -> Dict[str, Any]:
        return await logistics_service.get_quotes(query)

    async def book(self, request: BookShipmentRequest) -> Dict[str, Any]:
        """⚠️ Charged. Raises HTTPException (mapped by each partner's connector) on refusals."""
        return await logistics_service.book(request)

    async def follow_up(self, provider: str, booking: Dict[str, Any]) -> Dict[str, Any]:
        """Shiprocket pickup request + the label. Never raises."""
        return await inventory_partners.after_booking(provider, booking)

    async def track(self, provider: str, awbs: List[str]) -> Dict[str, Dict[str, Any]]:
        """{awb: {text, time, location, remark, expected}} for the AWBs the partner knows."""
        found: Dict[str, Dict[str, Any]] = {}
        if provider == "ithink":
            for start in range(0, len(awbs), ITHINK_TRACK_BATCH):
                result = await ithink_orders_service.track(awbs[start:start + ITHINK_TRACK_BATCH])
                for row in result.get("shipments", []):
                    if not row.get("found"):
                        continue
                    scan = row.get("last_scan") or {}
                    text = row.get("current_status") or scan.get("status")
                    if text:
                        found[row["awb"]] = {"text": text, "time": scan.get("date_time") or row.get("delivery_date"),
                                             "location": scan.get("location"), "remark": scan.get("remark") or scan.get("reason"),
                                             "expected": row.get("expected_delivery_date")}
        elif provider == "shiprocket":
            for awb in awbs:
                data = await shiprocket_courier_service.track_awb(awb)
                if data.get("current_status"):
                    found[awb] = {"text": data["current_status"], "time": data.get("status_time"),
                                  "location": None, "remark": data.get("activity"), "expected": None}
        return found

    async def find(self, provider: str, order_number: str, since: date) -> Optional[Dict[str, Any]]:
        """The partner's order with our number, after a booking whose answer never came."""
        if provider == "ithink":
            answer = await ithink_orders_service.list_orders(OrderQuery(
                order_no=order_number, start_date=since - timedelta(days=1), end_date=max(date.today(), since)))
            for row in answer.get("orders") or []:
                if str(row.get("order_number") or "") == order_number:
                    return {"awb": row.get("awb"), "courier_name": row.get("courier")}
            return None
        answer = await shiprocket_orders_service.list_orders(OrderListQuery(search=order_number))
        for row in answer.get("orders") or []:
            if str(row.get("channel_order_id") or "") == order_number:
                parcel = (row.get("shipments") or [{}])[0] or {}
                return {"awb": parcel.get("awb"), "courier_name": parcel.get("courier"),
                        "provider_order_id": row.get("id"), "shipment_id": parcel.get("id"),
                        "pickup_scheduled_date": parcel.get("pickup_scheduled_date")}
        return None

    async def cancel(self, provider: str, awb: Optional[str], provider_order_id: Optional[str]) -> Tuple[bool, str]:
        if provider == "ithink":
            answer = await ithink_orders_service.cancel_orders([awb])
            row = next((r for r in answer.get("results") or [] if str(r.get("key")) == awb), None)
            return bool(row.get("success") if row else answer.get("success")), str((row or {}).get("remark") or answer.get("message") or "")
        answer = await shiprocket_orders_service.cancel_orders([int(provider_order_id)])
        return bool(answer.get("success", True)), str(answer.get("message") or "")

    async def request_pickup(self, shipment_id: str) -> Dict[str, Any]:
        return await shiprocket_courier_service.generate_pickup(int(shipment_id))

    async def label_url(self, provider: str, awb: Optional[str], shipment_id: Optional[str]) -> Optional[str]:
        if provider == "ithink":
            answer = await ithink_shipping_service.get_document("label", [awb], LabelOptions(page_size=ITHINK_LABEL_PAGE_SIZE))
            return answer.get("file_url")
        return (await shiprocket_courier_service.generate_label(int(shipment_id))).get("label_url")

    # ---------- After booking: what each partner can do (None / raise = it cannot) ----------

    async def manifest_url(self, provider: str, awb: Optional[str], shipment_id: Optional[str]) -> Optional[str]:
        """The handover sheet the courier signs at pickup. Shiprocket only has one once it made it."""
        if provider == "ithink":
            return (await ithink_shipping_service.get_document("manifest", [awb])).get("file_url")
        detail = await shiprocket_shipments_service.get_shipment(int(shipment_id))
        return detail.get("manifest_url")

    async def failed_delivery(self, provider: str, awb: str, action: str, reattempt_date: Optional[date], remark: Optional[str],
                              phone: Optional[str], address: Optional[str]) -> Tuple[bool, str]:
        """Try delivering again, or send the parcel back (RTO): (the courier took it, its words)."""
        if provider == "shiprocket":
            told = await shiprocket_courier_service.failed_delivery(awb, action, reattempt_date, remark, phone, address)
            return told["accepted"], told["message"]
        answer = await ithink_ndr_service.add_actions(NdrRequest(shipments=[NdrAction(
            awb_number=awb, action="rto" if action == "return" else "reattempt", reattempt_date=reattempt_date,
            mobile=phone, address=address, rto_remark=remark)]))
        row = next((r for r in answer.get("results") or [] if str(r.get("key")) == awb), None)
        return bool(row.get("success") if row else answer.get("success")), str((row or {}).get("remark") or answer.get("message") or "")

    async def change_address(self, provider_order_id: str, customer: Dict[str, Any]) -> None:
        """Shiprocket: the customer's delivery address, before the courier collects."""
        await shiprocket_orders_service.update_delivery_address(int(provider_order_id), UpdateDeliveryAddressRequest(
            customer_name=customer["name"], phone=customer["phone"], address=customer["address"],
            address_2=customer.get("address_2") or None, city=customer["city"], state=customer["state"],
            country=customer.get("country") or "India", pincode=customer["pincode"], email=customer.get("email")))

    async def mark_paid(self, awb: str) -> str:
        """iThink: cash on delivery → prepaid (the courier stops collecting)."""
        return str((await ithink_orders_service.update_payment(awb)).get("message") or "")

    async def remittance(self, day: date) -> Dict[str, Any]:
        """iThink's COD payout for a day: the summary and the shipments it paid for."""
        summary = await ithink_remittance_service.list_remittances(day)
        details = await ithink_remittance_service.remittance_details(day)
        return {"remittances": summary.get("remittances") or [], "shipments": details.get("shipments") or []}

    async def billed(self, provider: str, awbs: List[str], since: date, until: date) -> Dict[str, float]:
        """{awb: ₹ the partner has charged us for it}. Shiprocket: every line of its statement in those days,
        so parcels we do not know show up too. iThink: the bills of the AWBs given, once billed."""
        total: Dict[str, float] = {}
        if provider == "shiprocket":
            page = 1
            while page <= STATEMENT_MAX_PAGES:
                answer = await shiprocket_account_service.get_statement(StatementQuery(page=page, per_page=100, from_date=since, to_date=until))
                for line in answer["entries"]:
                    if line.get("awb_code"):
                        total[line["awb_code"]] = total.get(line["awb_code"], 0) + (line["debit_amount"] or 0) - (line["credit_amount"] or 0)
                if not answer["pagination"]["has_next"]:
                    break
                page += 1
            return total
        for start in range(0, len(awbs), ITHINK_BILL_BATCH):
            answer = await ithink_orders_service.list_orders(OrderQuery(awb_numbers=",".join(awbs[start:start + ITHINK_BILL_BATCH])))
            for row in answer.get("orders") or []:
                if row["charges"]["billed"] and row.get("awb"):
                    total[row["awb"]] = row["charges"]["total"]
        return total

    async def download(self, url: str) -> bytes:
        """The label PDF itself, so the CRM can hand it over without a partner's link."""
        if not str(url).startswith("https://"):
            raise ValueError("The label link is not https")
        async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
            async with client.stream("GET", url) as response:
                response.raise_for_status()
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > LABEL_MAX_BYTES:
                        raise ValueError("The label is too large")
                return bytes(body)


shipment_partners = ShipmentPartners()
