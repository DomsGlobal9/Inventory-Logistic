# ScaleEzy Logistics: the simple guide

For the owner and the staff. No technical words. Last updated: 11 December 2026.

Every rule with its technical details: [SHIPPING_WALLET.md](SHIPPING_WALLET.md). Who calls what: [README](../../README.md).

1. [What it does](#1-what-it-does)
2. [What a parcel costs](#2-what-a-parcel-costs)
3. [GST](#3-gst)
4. [The wallet](#4-the-wallet)
5. [Sending a parcel](#5-sending-a-parcel)
6. [After booking](#6-after-booking)
7. [Cash on delivery](#7-cash-on-delivery)
8. [What staff do](#8-what-staff-do)
9. [Settings](#9-settings)
10. [Still open before going live](#10-still-open-before-going-live)

---

## 1. What it does

Shops (from Inventory) and boutiques (from the CRM) send parcels through ScaleEzy's own accounts at two courier
companies, **Shiprocket** and **iThink**. They pay ScaleEzy from a wallet they fill beforehand.

- Clients see the courier's name (Delhivery, Blue Dart, ...), never Shiprocket or iThink, and never what we pay.
- Every parcel is booked once and charged once, also when the internet drops or somebody presses twice.

## 2. What a parcel costs

**The client's price = the courier's price + our margin (₹10) + GST.** It is one final number.

- The price shown is the price charged. It stays good for **30 minutes**.
- The cash-on-delivery fee is already inside the courier's price.
- **The box counts as much as the weight.** Couriers charge by whichever is more. A 0.7 kg parcel in a 35 × 30 × 6 cm box was
  priced as 1.26 kg, and by some couriers as 2 kg. A smaller box is cheaper.
- A new margin or GST setting is for new prices only. A price that is already set aside does not change.

## 3. GST

**GST is part of each parcel's price, for every courier. None is added when a wallet is recharged.** (Razorpay's own fee on an online
recharge has GST in it; a bank transfer has no fee.)

GST is 18%. **It is added only where it is not inside the price already**, and that differs by courier company.

| Hyderabad to Vijayawada, 0.7 kg, paid online | iThink (Xpressbees) | Shiprocket (Amazon Shipping) |
|---|---|---|
| Is GST inside their price? | **Yes** (checked on 36 real prices, 11 December 2026) | **Not known.** We treat it as no |
| Their price | ₹148.73 | ₹247.22 |
| Our margin | ₹10.00 | ₹10.00 |
| GST we add | ₹1.80 (18% of the margin) | ₹46.30 (18% of ₹257.22) |
| **The client pays** | **₹160.53** | **₹303.52** |

**Shiprocket: probably yes, but not proven** (looked at on 11 December 2026). Its support page gives plan prices without GST
(₹26.27, ₹24.58, ₹22.88, ₹20.34); with 18% they are exactly ₹31, ₹29, ₹27 and ₹24. So its own price lists seem to be round
numbers *with* GST, and the prices it answers us are round numbers too (₹247, ₹234, ₹293 and ₹0.22). Our account has no billed parcel
yet, so there was no bill to check. If we say "yes" and are wrong, we lose about 18% on every parcel: so it stays "no" until checked.

**To do: look at one Shiprocket invoice**, or at what the first real parcel takes from the Shiprocket balance.

- GST is added on top of the shipping price: nothing to do.
- GST is inside it: Settings → *Shiprocket's prices include GST* → **Yes**. That parcel then costs ₹259.02.

The same rule is used for:

| Charge | iThink | Shiprocket |
|---|---|---|
| A parcel that comes back | The same as the way there, without the cash-on-delivery fee. Our estimate: they do not tell us | Their return price + GST |
| Extra weight found later | The amount on their bill | The amount on their bill + GST |

"Cheapest" always means cheapest after GST, so the two companies are compared fairly. The same goes for the ₹30 we pay extra.

Whether 18% is right, whether GST is due already when a client recharges (an advance), and how GST stands on the bills ScaleEzy gives its clients, is for the CA to say.

## 4. The wallet

- **Filling it online:** UPI, card or bank, at least ₹500. It arrives in seconds. Razorpay's fee (about 2% and GST) is taken off.
- **Filling it by bank transfer:** the client enters the payment's UTR number; staff confirm once the money is in the bank.
- **What can be spent** = balance − money set aside + the extra limit.
- **Extra limit:** after the first recharge a wallet may go ₹100 below zero. A new one may not.
- **Every movement is a line** that is never changed or deleted. A mistake gets a second line with a reason and a name.

| What happens | The money |
|---|---|
| Book is pressed | The price is set aside |
| The courier says yes | It is charged |
| The courier says no | It is free again |
| Cancelled before pickup | All of it comes back |
| Came back undelivered | The return charge is taken |
| Lost or damaged | The shipping charge comes back, and staff claim the goods |
| The courier found more weight | The difference is taken, with the courier's proof. The client has 3 days to disagree |

## 5. Sending a parcel

**Two ways for a shop:**

1. **The shop picks the courier.** It packs; the parcel waits, and nothing is booked or charged. It sees every courier with price and
   days, cheapest first, picks one and presses **Book**.
2. **We pick.** The cheapest courier is booked by itself, usually within seconds.

Inventory says which way with each parcel. A boutique always picks its courier.

**When the shop picks the courier:**

| What happens | Result |
|---|---|
| That courier says no | The money is free and the shop picks again. No other courier is asked |
| Not enough money | It says how much to add. Nothing is booked. After a recharge the shop presses Book again |
| Book is pressed twice | Booked once |
| No answer from the courier | We keep asking that same courier until it is clear. Nobody else is asked |
| The shop changes its mind | It can cancel before Book |

**When we pick:** if the cheapest says no, the other company is tried at the same price for the shop; we pay up to ₹30 more
ourselves. If the wallet is short, the parcel waits and goes by itself after a recharge.

**A store or boutique needs a registered address** before anything can be booked from it. This happens by itself once it is switched on:

1. The shop or boutique fills in its address, PIN code, mobile number and email.
2. We register it with Shiprocket and iThink. It is free, and nobody has to approve it.
3. As soon as one of them can collect there, parcels can be booked.

A person is needed only when a courier refuses the address, or when Shiprocket wants the phone number verified. Staff see these on
**Today**. If the shop moves, the old address works until the new one is ready.

## 6. After booking

- **Label:** print it and stick it on the box.
- **Tracking:** read every 30 minutes.
- **Cancel:** only before the courier collects.
- **A delivery fails:** the client chooses **try again** on a day, or **send it back**. The answer goes to Shiprocket or iThink by
  itself. If it is refused, the client is told and it appears on **Today** for staff. It goes away by itself once the courier
  takes an answer or moves the parcel on.

Not every courier can do everything; the screens show only the buttons that work for that parcel.

## 7. Cash on delivery

The courier collects the cash and pays ScaleEzy; staff then pay the client. This money is kept apart and **never enters the wallet**.

- A client is paid only what has really reached us.
- A client's shipping debt is taken from this cash only if the client agreed.
- Cash that has not come 10 days after delivery appears on Today.

## 8. What staff do

On the admin page:

| Menu | For |
|---|---|
| **Today** | Everything that needs a person, each with its button. Start here every day |
| **Parcels** | All parcels of shops and boutiques |
| **Wallets** | Payments to confirm, corrections, limits, extra weight |
| **COD cash** | What each client is to be paid |
| **Clients** | Shops, and the addresses of stores and boutiques that need a person |
| **Couriers** | Looking things up, and booking by hand |
| **Settings** | Margin, GST, limits |
| **People** | Who may sign in. Owners can change money settings; staff cannot |

**Our own money at the couriers:** when it runs low, Today warns. If it is empty, parcels wait for us, the client is not asked for
money, and they go by themselves once you have recharged and said so on Today.

## 9. Settings

**These amounts are proposals until the owner confirms them.** They are changed on the Settings page, without new code.

| Setting | Now |
|---|---|
| Our margin | ₹10 a parcel; a client can have its own |
| GST | 18% |
| iThink's prices include GST | Yes |
| Shiprocket's prices include GST | No (to be checked) |
| We pay extra, up to | ₹30 |
| Price of a return, when the courier does not say | 100% of the way there |
| Smallest recharge | ₹500 |
| May go below ₹0 by | ₹100, after the first recharge |
| Low balance warning | Below ₹200 |
| Who pays Razorpay's fee | The client |
| Cash on delivery | On, no limit |
| Every client pays from a wallet | No: only those switched on one by one |

## 10. Still open before going live

1. **Shiprocket's GST:** check one invoice (section 3).
2. **The amounts** in section 9: confirm or change them.
3. **The CA:** GST on our service, on recharges, and on the clients' bills.
4. **One real parcel with each courier company.** So far everything was tested with pretend couriers; only the prices are real.
5. **The screen to pick a courier** is made by the Inventory team. It must not be switched on before this code is live: the
   older code would book the cheapest at once.
6. **Addresses that register themselves** are built, and switched off. Before switching on (`STORE_REGISTRATION=on`), try one real
   store: how long iThink takes to approve, and whether Shiprocket really wants the phone verified, is not known yet.
7. **A GST bill for clients** is not built. Other shipping platforms give one every month. What must be on it: ask the CA.
8. **Written permission** from both courier companies to ship for many shops on one account.
