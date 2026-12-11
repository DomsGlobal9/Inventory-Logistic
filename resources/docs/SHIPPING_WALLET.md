# The shipping wallet and safe booking

Each shop pays ScaleEzy in advance into its own shipping wallet. ScaleEzy keeps the courier accounts (Shiprocket,
iThink) and recharges them. This page says how it works, what happens in every case, and which endpoints the screens
use. Design: `PLAN-logistics.md`, section 13.

**Built:** 10 Dec 2026, branch `satish/shipping-wallet`. Tested offline only; no real parcel has been booked with it.
**It is off.** After a deploy every shop ships as before until someone switches the wallet on. Safe booking
(below) works for every shop at once.

In plain words, for the owner and staff: [GUIDE.md](GUIDE.md).

## 1. In one minute

1. The packer sees one final price before closing the box: courier rate + our margin + GST.
2. The price is **set aside** in the wallet. Money set aside cannot pay for another parcel.
3. The cheapest courier is booked. **Yes:** the money is charged. **A clear no:** the other partner is tried, or the
   money is free again. **No answer:** the money stays set aside, and we ask until we know.
4. Later charges and refunds (return, extra weight, cancel, lost) follow the parcel by themselves or through staff.

What a wallet can spend = **balance − set aside + extra limit**.

## 2. Parcel states

| State | Meaning | What happens next |
|---|---|---|
| `READY` | Received, not booked yet | Booked within seconds |
| `BOOKING` | A partner is being asked | If the server stops here, it is checked after 5 minutes |
| `BOOKED` | It has a courier and a tracking number | `status` follows the journey |
| `NEEDS_ATTENTION` | Something to fix (address, PIN, HSN, ...) | The shop fixes it and books again |
| `UNKNOWN` | No clear answer from the partner | We ask after 30 s, then 1, 2, 4 ... 30 min. After an hour staff are told |
| `WAITING_FOR_MONEY` | The shop's wallet is short | Books by itself after a recharge |
| `WAITING_FOR_SCALEEZY` | Our own account is short, or the only courier left is too dear | Books by itself after we recharge, or staff approve |
| `WAITING_FOR_COURIER` | Sent with `choose_courier: true` | The shop looks at the prices, picks one and presses Book |
| `CANCELLED` | Unpacked before it was booked | Finished |

## 3. Every case

All of these are tests in `resources/tests/test_shipping_wallet.py`. "Staff" means a line in `GET /staff/money/issues`.

**The price and the wallet**

| Case | What happens |
|---|---|
| Wallet ₹59, parcel ₹60, extra limit ₹100 | Booked; the wallet is −₹1. The next leaves −₹61. The third waits: "Add ₹21 or more" |
| Wallet ₹59, parcel ₹60, new shop (limit ₹0) | Waits: "Add ₹1 or more" |
| Money arrives | Waiting parcels go, oldest first. One too dear does not hold up a cheaper one behind it |
| Waited over 24 hours and the price went up | The new price is shown. Nothing is booked until the shop accepts it |
| Waited over 24 hours and the price fell | Booked at the lower price |
| Waited for money 3 days | `remind_owner` is true. The shop recharges or cancels (unpacks) |
| The partner's rate moves after the price was shown | The price shown is the price charged (valid 30 minutes) |
| Our margin changes | New parcels only |
| Two parcels packed at the same second, money for one | One books, the other waits |
| The same event, click or recharge twice | Counts once |

**The shop picks the courier** (`choose_courier: true` in `parcel.ready`; without it, the cheapest is booked as above)

| Case | What happens |
|---|---|
| The parcel arrives | It waits. Nothing is priced, set aside or booked, however long it takes |
| Prices | Every courier that can collect and deliver, cheapest first, the same courier once at its lower price |
| Book | That courier, at the price shown (30 minutes). Pressed twice, or two prices at once: booked once |
| Not enough money | "Add ₹0.80 or more". Nothing is set aside; a recharge does not book it by itself |
| That courier refuses | The money is free and the shop picks again. No other courier is asked |
| That courier does not answer | `UNKNOWN`, as for every parcel. Only that courier is asked again |
| Our own account is empty | Waits for us. `book-again` goes back to the prices; after 24 hours it goes back by itself |
| The server stops after Book | The picked courier is booked after the restart, once |

**On the way**

| Case | What happens |
|---|---|
| A delivery fails (`can_retry_delivery`) | The client chooses: try again on a day, or send it back. It goes to the courier (iThink or Shiprocket) at once |
| The courier does not take that answer, or cannot be asked | The client is told, and so are staff (`delivery-failed`). It settles itself when the courier takes an answer or moves the parcel on |

**Paying online (Razorpay)**

| Case | What happens |
|---|---|
| Paid | Added once, less Razorpay's fee (`razorpay_fee_paid_by`), whoever tells us first: the browser, the webhook, or our own check |
| The window is closed before paying | Nothing. It can be paid later, or started again |
| The bank refuses | Nothing is added; Razorpay's window lets them try again |
| Paid, and the browser or internet dies | We ask Razorpay every 5 minutes for 48 hours and add it |
| Paid twice for one recharge | Added once; staff are told to refund the second one |
| A forged result, another shop's recharge, a wrong amount | Refused; nothing is added |
| Refunded in Razorpay's dashboard, whole or in parts | Taken back once each, never more than was added. The wallet may go below ₹0 |
| Refunded, in part or whole, before we had added it | Only what is left is added. A refund still "pending" at Razorpay is taken once it is done |
| Refunded in part, then staff press reverse | Only the rest is taken |
| Refunded after the money was spent | The wallet goes below ₹0; new parcels wait until it is recharged |
| The bank only holds the money ("authorized") | Nothing is added until Razorpay has taken it |
| Paid after more than 48 hours | Added by Razorpay's message, or when someone presses *Check* |
| Its number typed in as a bank payment | Refused: it is added by itself |
| A disputed payment | Staff are told. Lost: taken back. Won: nothing |
| Test keys on the live server | Refused: test money must not pay for real parcels |

**While booking**

| Case | What happens |
|---|---|
| The partner says no | The other partner is tried with the same money set aside. We pay up to ₹30 more ourselves |
| Both say no | Money free again; `NEEDS_ATTENTION` with the reason |
| Shiprocket makes the order but refuses the courier | That order is cancelled **before** the other partner is asked |
| It cannot be cancelled | Nobody else is asked until it is |
| No answer, and it did book | Found by our own number; charged once |
| No answer, and it did not book | Believed after 5 minutes, then sent again under a new number. After 3 such tries a person looks |
| The partner cannot be asked for an hour | Staff look in the partner's panel and say which it is |
| The server stops in the middle | Same check after the restart. Never sent twice |
| A partner answers something odd, or lists wrong fields | Its own words are kept, and staff read them |
| Two shops with the same dispatch number | Each booking has a number of its own, so they can never be mixed up |
| No courier serves the PIN | Nothing set aside, nothing charged |

**Our own account is empty**

| Case | What happens |
|---|---|
| One partner is empty | The other books it; the shop pays its own price |
| Both are empty | The parcel waits for us. The shop reads "Booking is delayed. ScaleEzy is on it" and is never asked for money |
| The shop is short too | The shop's money first, then ours |
| Still waiting after 24 hours | The money is free again; the shop may unpack or keep waiting |
| The only courier left costs over ₹30 more | Staff approve the extra, or it waits |
| Our balance is under 3 days (1 day) of spending | Staff are warned (urgently) |
| A partner refuses our login | Staff are told. The other partner carries on. The refused password is tried again only after 6 hours, a restart, or *log in* on the admin screen, so the account is not locked |

**After booking**

| Case | What happens |
|---|---|
| Cancelled before pickup | The full price comes back once the courier confirms |
| Cancelled after pickup | Refused. If the partner cancels it, nothing comes back and staff are told |
| Came back undelivered | The return charge is taken, at the rate shown beforehand |
| The courier found more weight | Staff charge the difference with the proof. The shop has 3 days to dispute; won = money back |
| A late charge on an empty wallet | Still taken, even below the limit. New parcels wait; moving ones are never stopped |
| Lost or damaged | The shipping charge comes back. Staff claim the goods; a paid claim is owed to the shop |
| The partner returns the COD fee, or bills less weight | Staff refund it; never more than was paid |

**Recharges and mistakes**

| Case | What happens |
|---|---|
| The shop paid | It enters the UTR number; nothing is added until staff see the money in the bank |
| The same UTR again, typed differently, or by another shop | Refused |
| Another amount arrived | Staff confirm the real one |
| Typed ₹5,000 for ₹500 | A second line takes back ₹4,500, with a reason and a name. No line is ever changed: the database refuses it |
| The wrong shop was credited | Moved: both lines or none |
| The bank takes a payment back | So do we, even below zero |
| Logistics switched off | Refused while parcels or disputes are open. Money left goes to staff to settle |

**Cash on delivery.** It has its own book and never enters the wallet: expected → received → paid out.

| Case | What happens |
|---|---|
| Paying a shop before the partner paid us | Refused |
| Paying the same money twice | Refused |
| The shop owes us for shipping | Taken from its cash only if it agreed, and only the debt |
| Returned, lost or cancelled | No longer expected |
| The partner paid another amount, or nothing 10 days after delivery | Staff are told |

**Every night after 2:00** (Indian time): do all the books add up, do the partners' bills match ours (within ₹1), is any
cash late, and did a booking we had given up on turn up after all?

## 4. For the screens (the sales session builds these in Inventory)

Inventory's server calls these with its `X-API-Key`. Amounts are **whole paise**: `6136` = ₹61.36.
Answers never name a partner and never show our cost, so they can be shown as they are.
`S` = `/api/v1/inventory/shops/{client_id}`; take `client_id` from the signed-in session, never from the browser.

| Screen | Call |
|---|---|
| Packing: the price | `POST S/shipping-price` → `price_paise`, `return_price_paise`, `enough`, `short_by_paise`, `price_id`. Put `price_id` into the `parcel.ready` payload as `shipping_price_id` (optional), so this price is the one charged |
| A store's address | `PUT S/stores/{location_id}` and `GET S/stores` → `status`, `message`, `changing` (README, *Pickup addresses that register themselves*) |
| Pick a courier | `GET S/parcels/{id}/prices` → `options` (`price_id`, `courier_name`, `price_paise`, `return_price_paise`, `estimated_delivery_days`, `cheapest`, `fastest`, `enough`, `short_by_paise`), `partial`, `valid_until`. 409: what to fix. 503: no courier answered |
| Book it | `POST S/parcels/{id}/book` `{price_id, by}` → the parcel; its `state` says how it ended. 409 with `{message, short_by_paise}`: not enough money. 409 with a text: look at the prices again |
| Tabs, with counts | `GET S/shipping-summary` (also the wallet and COD totals) |
| A tab's parcels | `GET S/parcels?tab=to_book` (`to_fix`, `being_booked`, `to_hand_over`, `on_the_way`, `failed_attempts`, `returning`, `delivered`), `q=` order / dispatch / tracking number |
| One parcel | `GET S/parcels/{id}`: `message` says what is wrong, `can` says which buttons to show, `timeline` |
| Buttons | `POST .../cancel`, `/book`, `/book-again`, `/accept-price`, `/pickup-request`, `/failed-delivery`, `/paid`; `PUT .../delivery-address?by=` |
| PDFs | `GET .../label`, `/manifest` |
| Wallet card and statement | `GET S/wallet`, `S/wallet/entries` (`text` is what to show; `next_before` for the next page) |
| Pay online | `POST S/wallet/recharges` `{amount, by}` (rupees) → open Razorpay Checkout with `checkout` → send its result to `.../{id}/verify`. `.../{id}/sync` asks Razorpay now. `recharge_enabled` and `recharge_message` in the wallet say whether it is on |
| "I have paid" by bank | `POST S/wallet/bank-recharges` `{amount_paise, utr, method, by}`; `GET` lists every payment, online ones too |
| Extra weight | `GET S/wallet/weight-charges`; `POST .../{id}/dispute` `{note}` |
| COD | `GET S/cod`: totals, and each parcel still waited for, with `late` |

An error is `{"detail": "a sentence for the shop"}` (409 = not possible now, 404 = not this shop's, 422 = a wrong field).
`tracking_url` is empty when the link is a partner's own page (its address names the partner): show the `timeline`.
`message` changes while a parcel waits, so read it again instead of keeping it. Inventory is **not** told about the waiting
states through its updates (it accepts only courier statuses): the screens read them here. A parcel cancelled before
booking does send `CANCELLED`.

**Boutiques (CRM-B):** nothing to change. With a wallet, `rate` in quotes and shipments is our price, and a booking the
wallet cannot pay answers 402 with what to add. Quotes for cash on delivery while it is switched off answer 400 (the CRM reads
404 and 409 on quotes as "no pickup address"). The wallet calls (`/api/v1/boutiques/{id}/wallet...`, in rupees) are in the README.

## 5. For staff (the Platform Console)

`/api/v1/staff/money/...` and `/api/v1/staff/wallets/...` (boutiques, in rupees) need a key from **`LOGISTICS_MONEY_KEYS`**; the ordinary key gets 403. Every change asks for `by`
(a name), and corrections for a `reason` and a `request_id` (your own number, so a double click counts once).

| Need | Call |
|---|---|
| All wallets, and the safety check (our bank + partner balances ≥ all shop wallets) | `GET /wallets` |
| Switch one shop's wallet on | `PUT /wallets/by-owner` `{kind, owner_id}`, then `PATCH /wallets/{id}` `{enforced: true, by}` |
| Extra limit, low line, COD agreement | `PATCH /wallets/{id}` |
| Bank recharges to confirm | `GET /recharges?state=PENDING`; `POST /recharges/{id}/confirm`, `/reject`, `/reverse` |
| Enter a payment, correct, move, settle | `POST /wallets/{id}/recharges`, `/corrections`, `/move`, `/settle` |
| A client with a shop and a boutique: one wallet | `POST /wallets/{id}/owners` |
| Settings, margins | `GET`, `PUT /settings`; `POST /margins` (for everyone or one wallet, from a day on) |
| Our accounts | `GET /accounts`; `POST /accounts/{account}/balance`, `/recharge` (iThink and the bank are typed in) |
| Refund, extra weight, a paid claim | `POST /parcel/{parcel_id}/refund`, `/weight-charge`, `/claim-paid` (`/shipment/{order_number}/...` for boutiques) |
| Disputes | `GET /weight-charges?state=DISPUTED`; `POST /weight-charges/{id}/decide` |
| A booking that stays unclear; a dearer courier | `POST /parcels/{id}/decide`, `/approve-extra` |
| COD | `GET /cod`; `POST /cod/import/{day}` (iThink, once the money is in our bank); `POST /cod/{wallet_id}/payouts` |
| What needs a person | `GET /issues`; `POST /issues/{id}/close`; `POST /nightly` runs the check now |

## 6. Settings

Starting values are in `src/config/wallet_config.py`. **The owner has not confirmed these amounts.** Each is changed with
`PUT /staff/money/settings`, without a deploy.

| Setting | Now | |
|---|---|---|
| `enabled` | off | On = every shop and boutique pays from its wallet |
| `margin_paise` | 1000 | ₹10 per parcel |
| `gst_percent` | 18 | Ask the CA |
| `ithink_rate_includes_gst` | yes | Seen in its answers on 11 December 2026: rate = (freight + 7.5% + COD fee) × 1.18. GST is added on our margin only |
| `shiprocket_rate_includes_gst` | no | **Not known: check a Shiprocket invoice.** If its rates have GST in them and this stays "no", shops pay GST twice |
| `auto_extra_limit_paise` | 10000 | After the first recharge; a new wallet has ₹0 |
| `absorb_cap_paise` | 3000 | What we pay ourselves for a dearer courier |
| `min_recharge_paise`, `low_wallet_paise` | 50000, 20000 | |
| `razorpay_fee_paid_by` | shop | `shop`: ₹500 paid adds ₹500 less Razorpay's fee (about 2% + GST). `scaleezy`: adds ₹500, we pay the fee |
| `return_percent` | 100 | Of the way there, when the partner's quote has no return price |
| `cod_enabled`, `cod_limit_paise` | on, none | |

## 7. Before it is switched on

1. **Set `LOGISTICS_MONEY_KEYS`** on the server, or no one can confirm a recharge. New tables are made at startup, and
   columns that are missing are added (`ADDED_COLUMNS` in `src/core/db.py`); nothing that exists is changed.
2. **The server must never sleep.** Waiting parcels, unclear bookings and the nightly check run inside it. A free hosting plan
   that sleeps when idle stops them.
3. **`MAX_ITEM_PRICE` is still ₹1** (`src/config/order_config.py`), so no real order can book. Raise it only with the owner's yes.
4. **Type in the iThink and bank balances** (`/accounts`), so the warnings and the safety check mean something.
5. **Check with one real parcel, with the owner's yes:** that both partners find an order by our number (`_find`), and the exact
   words for "not enough balance" (`NO_BALANCE_WORDS`; today's are a guess, and a miss only means `NEEDS_ATTENTION`).
6. **The first nights' "bill differs" lines:** if every Shiprocket parcel differs by about 18%, its quotes have no GST in them and
   its bills do. That answers the GST question above.
7. **`RATE_LIMIT_PER_MINUTE`** is 120 calls per key. Inventory's server sends every shop's screens with one key: raise it before
   the screens go live.
8. **Razorpay:** the live keys, `RAZORPAY_ENVIRONMENT=live`, and the webhook with its secret (README). Without the webhook,
   payments still arrive but a refund made in Razorpay's dashboard is not taken back.
9. Written permission from both partners to ship for many shops on one account, and the CA's answers.

## 8. Not built

- Tracking by webhook (statuses are read every 30 minutes).
- Extra-weight charges are entered by staff: the nightly check points at the parcels, it does not charge them.
- iThink's balance is typed in (no call for it is known), and Shiprocket's COD payouts are recorded by hand.
- The direct booking endpoints (`/logistics/shipments`, `/shiprocket/courier/assign-awb`, `/ithink/orders`) do not use
  wallets. Keep them for staff.

## 9. Where the code is

| File | Does |
|---|---|
| `src/wallet_app/ledger.py` | The book. The only place wallet money moves |
| `src/wallet_app/services.py` | Recharges, corrections, refunds, return and weight charges |
| `src/wallet_app/online.py`, `razorpay_client.py` | Online recharges: start, check, add once, take back |
| `src/wallet_app/controller.py`, `boutique_route.py`, `boutique_schemas.py` | A boutique's wallet and online recharges, as the CRM and the admin page call them |
| `src/wallet_app/rules.py` | Settings, margins, the price |
| `src/wallet_app/cod.py` | Cash on delivery |
| `src/wallet_app/balances.py`, `nightly.py`, `worker.py`, `issues.py` | Our accounts, the nightly check, the loop, staff's list |
| `src/inventory_app/booking.py` | Booking a shop's parcel safely |
| `src/inventory_app/parcel_actions.py` | What a shop sees and does |
| `src/boutique_app/shipments.py` | The same wallet for boutiques |

```bash
python resources/tests/test_real_connectors.py    # the real Shiprocket and iThink code, with only the internet faked
python resources/tests/test_shipping_wallet.py
python resources/tests/test_boutique_wallet.py    # the CRM's wallet calls and online recharges
# and on a throwaway Postgres, which also runs the "same moment" tests (its tables are dropped):
WALLET_TEST_DATABASE_URL=postgresql://... python resources/tests/test_shipping_wallet.py
```
