# Generic trading platform — what changed and how it works

*Written 29 October 2026, on branch `saas-phase1-2`.*

The app started as rice-only billing. It now serves any trading business —
rice, biscuits/FMCG, grocery wholesale, packaging, building material, agri
commodities — without code changes per industry.

## 1. Products, units and categories

| Model | Purpose |
|---|---|
| `Unit` (per company) | Bag, Box, Carton, Packet, Piece, Kg, Quintal, Ton, Litre + any custom unit. `allow_decimal` marks units that can be split. |
| `ProductCategory` (per company) | Free grouping; seeded from the company's `industry`. |
| `Product` | `name` (was `rice_name`), `sku`, `category`, `unit` (pack unit), `rate_unit`, `default_pack_size`, `hsn_code`, `gst_percent` (now decimal), `description`. |

Every line follows one rule:

```
line value = quantity (packs) × pack size (rate units per pack) × rate (per rate unit)
```

| Business | Pack unit | Rate unit | Pack size |
|---|---|---|---|
| Rice, 50 kg bags priced per kg | Bag | Kg | 50 |
| Biscuits, cartons of 24 priced per piece | Carton | Piece | 24 |
| Cement priced per bag | Bag | Bag | 1 |
| Oil, tins priced per litre | Tin (custom) | Litre | 15 |

**Column names kept on purpose.** To avoid rewriting every ledger, report and
test, the database still says `bag_count` (= quantity), `bag_weight`
(= pack size), `rate_per_kg` / `purchase_price` (= rate), `total_kg` /
`total_weight` / `total_quantity_kg` (= total in rate units), `total_bags`
(= total quantity), and `Mill` (= supplier). Screens, PDFs and the API use
the generic words. The API never exposes the old names.

New companies get default units and categories on sign-up
(`core/services/catalog.py`). Migration `0015` gives existing companies the
defaults and marks their products as *Bag, priced per Kg* with the bag size
they buy most.

Screens: **Products → Units & categories** (`/products/units/`).

## 2. Precision

* Quantities, pack sizes, rates, freight rate per ton, commission rate and
  CD %: **3 decimals** (`12.345`).
* Money stays at 2 decimals (paise). Line values are worked out at full
  precision and rounded once per line, half-up.
* Display: `{{ value|qty }}` (template) / `core.utils.qty_str()` — up to 3
  decimals, no trailing zeros.

## 3. Freight arrangements (`Sale.freight_borne_by`)

| Value | Scenario | On the goods invoice | Buyer's share | Your cost |
|---|---|---|---|---|
| `us` | **A** Seller pays (FOR delivery) | nothing | 0 | all freight |
| `customer` | **B** Buyer pays | freight added | all | 0 |
| `shared` | **C** Shared | buyer's share added | `freight_customer_share` | the rest |
| `bill` | **D** Separate transport invoice | nothing (own `TRN-…` invoice) | all | 0 |
| `included` | **E** Included in the rate | nothing shown | 0 | all freight |
| `separate` | Buyer ↔ transporter directly | nothing | — not in books — | 0 |

The stored values `us`, `customer` and `separate` are unchanged from the
first version, so old sales keep their meaning.

The calculation lives in `sale_service.freight_figures()`:

```
total freight  = freight_amount typed in, else weight/1000 × rate per ton,
                 else what was paid to the transporter
adjustment     = buyer's share − what the buyer paid the transporter
net receivable = goods payable (after CD, brokerage, shortage) + adjustment
your cost      = total freight − buyer's share        (used in profit)
```

Freight on the invoice (B, C) is never reduced by a transit shortage and
never gets cash discount. The transport invoice PDF is at
`/sales/<id>/transport-invoice.pdf`. Each company picks its usual
arrangement in **Business profile** (`Company.default_freight_mode`).

## 4. Manual GST adjustment

Sales and purchases have `manual_cgst`, `manual_sgst`, `manual_igst` and
`gst_adjust_reason`. Empty = automatic. When a figure is typed:

1. It replaces the calculated head (only the heads valid for the tax type).
2. The total and round-off are worked out again.
3. A reason is required.
4. `TaxAdjustment` stores calculated vs entered, user, reason and time. It
   is shown as *GST adjustments (audit trail)* on the sale page.

Code: `core/services/gst.py`.

## 5. Quick create from sale / purchase

The “➕ New” buttons next to the customer, supplier and product dropdowns open
a pop-up (`core/static/core/quick_create.js`). It loads a form from
`/quick/customer/`, `/quick/supplier/` or `/quick/product/`. On save, the
server answers with JSON. The new record is then added to every matching
dropdown, including new lines added later, and selected. A `quick-created`
event lets the page fill in GST %, state and pack size.

## 6. REST API for the mobile app (`/api/v1/`)

JWT login (`auth/token/`, `auth/token/refresh/`), company-scoped, with the
same roles as the web: staff read + create, manager/owner also edit/delete.
An expired subscription makes the API read-only. The endpoint list is in
`api/urls.py` and the tests are in `api/tests.py`. Sales and purchases are
created through the same services as the web, so numbering, stock checks,
freight and GST match. Editing an existing sale or purchase is web-only for
now.

The Flutter app lives on the separate branch **`flutter-app`**. See its README.

## 7. Running tests without Postgres

```
python manage.py test core accounts billing api --settings=<module that swaps DATABASES to sqlite>
```

The suite passes on SQLite. Production stays on PostgreSQL.

---

# Round 2 — rice trading rules (8 November 2026)

## 8. Customer invoice is clean
The invoice PDF prints only: product, HSN, quantity, rate, amount, GST, total,
vehicle number and the **broker's name**. Cash discount, brokerage, freight
settlement (advance, what the buyer pays the driver), received and balance
are never printed. The one exception: freight that is *part of the invoice
total* (B, C) shows as a "Freight" row, otherwise the total would not add up.

The net amount after CD, brokerage and freight is on the sale page
("Net amount to receive") and on the settlement statement PDF.

## 9. Freight F — advance by seller, balance by buyer (`advance`)
`transport_paid_by_dealer` = our advance to the driver,
`transport_paid_by_customer` = what the buyer actually paid the driver.

```
payable by buyer   = total freight - advance
outstanding        = payable by buyer - actually paid      (never below 0)
buyer's share      = total            (advance recovered, default)
                   = total - advance  ("Recover our advance" unticked)
net receivable     = goods payable + buyer's share - paid by buyer
```
Outstanding freight is added to what the buyer owes, shown in red on the
sale page and statement, and holds back earned profit until it is paid.
Any trip with freight in the books can print an optional **transport slip**
(`/sales/<id>/transport-invoice.pdf`; mode D still prints a transport invoice).

## 10. Brokerage and CD options
Brokerage: per bag, per quintal, per ton, % of value (per kg kept).
CD (`Sale.cash_discount_type`, rate in `cash_discount_percent`):
`percent` | `fixed` (rupees) | `per_ton` (× tons received).

## 11. Round-off is optional
`round_off_enabled` on every sale and purchase; new bills start from
`Company.default_round_off` (Business profile). Off = total kept to the paisa.

## 12. Purchase: editable taxable amount, schemes
* `manual_taxable`: the taxable value from the supplier's bill. It is spread
  over the lines by value, GST is recalculated on it (unless GST is typed
  too), and `TaxAdjustment` records calculated vs entered taxable.
* Free quantity: `PurchaseItem.free_bags`. **`bag_count` stores packs
  received (paid + free)**, so stock, FIFO and reports need no change; only
  the paid part is charged. The form and API show paid qty and free qty
  separately.
* `scheme_discount` — cashback / credit note: off the supplier's bill and
  off cost. `bonus_value` — benefit outside the bill: off cost only.
  Costing spreads both like a negative expense, so stock value and profit
  include them.

## 13. Yearly numbering
`SAL-2026-0001`, `PUR-2026-0001`, `TRN-2026-0001`, restarting each
financial year (April) or calendar year — `Company.numbering_year`. A
supplier bill without its own number is filed under its PUR- number (the
old per-supplier BILL-001 series is no longer used for new bills).

## 14. Stock report, units & categories, PIN lock
* `/stock/` with PDF and Excel: opening, purchased, sold, closing, unit,
  category, value at landed cost (see `core/services/stock_report.py`).
  API: `/api/v1/reports/stock/`.
* Every product needs a unit and a category (migration 0017 put old ones in
  "General"); a used unit/category cannot be switched off.
* PIN lock (`accounts/pin.py`, `accounts/middleware.py`): 4-digit PIN after
  login; closing the browser, the Lock button or idle time asks for it; 5
  wrong tries log out. Owners manage it at `/account/security/`. Site-wide
  switch: `PIN_LOCK_ENABLED` environment variable (default on).

# Round 3 — Lekha Management System

## 15. Automatic hamali
* Rule = basis (per kg/unit, per bag/packet, per quintal, per ton) × rate ×
  times (once / twice). Company defaults: `Company.purchase_hamali_*`,
  `sale_hamali_*`, `sale_hamali_billed` (business profile). Each purchase /
  sale stores its own `hamali_basis/rate/times` (sale also `hamali_billed`).
* One server rule, `core/services/hamali.py`; `static/core/hamali.js` mirrors
  it for the live totals. **Rate 0 = typed by hand** (old bills unchanged).
* Purchase: the amount becomes the labour amount — on the supplier's bill
  (`labour_charge`, raises the bill total) or your own `PurchaseExpense`
  LABOUR. Measured on packs received (free packs too). Either way it is in
  the landed cost per kg exactly once.
* Sale: the amount is `loading_charge` (your cost in profit). Billed to the
  buyer → also `hamali_on_invoice`, added after GST, no CD on it, part of
  net receivable; profit-neutral (income + hamali − loading).
* The old `default_loading_rate_per_kg` was moved into the sale rule by
  migration 0018 (field kept, no longer shown).

## 16. Purchase edits flow to sales
`core/services/purchase_sync.py`, called inside the edit transaction:
* `check_sold_lines` (lines locked with select_for_update): a line that has
  sales cannot be deleted, change product or pack size, or go below the
  quantity sold. Deleting a bill with sales is refused.
* `resync_sale_costs` re-costs every `SaleLot` from the bill
  (`buy_rate_per_kg`, `cost_per_kg`, `cost_amount`) and writes a
  `CostRevision` (old/new, user, reason). Also run when a purchase expense
  is added or removed. **Sale price, qty, GST, totals and customer balance
  are never touched**; profit is computed from SaleLot so it follows.
* Shown on the purchase and the sale page ("Sale costs updated…").

## 17. Starting invoice numbers
`/settings/numbering/` (owner only): set where the current year's SAL
(company prefix), PUR and TRN series continue from, e.g. 51 →
`MBB-2026-0051`, `0052`… `invoice_number.set_next_number` locks the counter
row, refuses a number ≤ the highest already printed in that series, keeps
the format and 4-digit padding, and logs `InvoiceSequenceChange`.

## 18. Branding
Product name from `settings.APP_NAME` ("Lekha Management System",
`APP_SHORT_NAME` "Lekha"; both env-overridable) via the `brand` context
processor. Logo: `static/core/brand/lekha-mark.svg` (sidebar, login, favicon
`favicon.svg`), wordmark `lekha-logo.svg`.

## 19. Free-access mode (subscriptions switched off)
* One switch: `settings.SUBSCRIPTIONS_ENABLED` (env `SUBSCRIPTIONS_ENABLED`,
  default **false**). Read through `billing.services.subscriptions_enabled()`
  / `access_blocked(company)`.
* Off: `SubscriptionMiddleware` sets no subscription and never makes a
  company read-only; the API write permission never blocks; `/billing/` and
  checkout go back to the dashboard; the Subscription menu, day badges,
  expiry/trial banners and "free trial" wording are hidden.
* Kept as-is: billing app, Plan/Subscription/SubscriptionPayment tables and
  migrations, Razorpay code, staff "manage companies" screen. New companies
  still get a trial row, so turning the switch on later resumes normally.
* Roles, company isolation and the PIN lock are not affected.

## 20. Forgot password with an emailed code
`/password-reset/` → `/account/password/verify/` → `/account/password/new/`
→ `/account/password/done/` (`accounts/password_views.py`, rules in
`accounts/password_reset.py`).
* 6-digit code from `secrets`, stored only as an HMAC (`EmailOTP`, purpose
  `password_reset`, bound to the user), valid **5 minutes**, single use;
  a new request closes older codes. 5 wrong tries kill it; 60 s resend
  cooldown, 5 codes/email/hour, per-IP caps on sending and checking.
* Unknown emails get the same screens, messages and cooldown, and no mail.
* A right code gives a 10-minute session grant for that email's logins only;
  the password is set with Django's `SetPasswordForm` (validators + hashing).
  All open codes are then closed, other sessions are signed out (password
  hash changes) and a "password changed" notice is emailed.
* Links already emailed by the old link-based reset still work.
* E-mail: set `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`,
  `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`/`EMAIL_USE_SSL`, `DEFAULT_FROM_EMAIL`
  (see `.env.example`). Without `EMAIL_HOST` mail is only printed in the
  terminal. Check delivery with `python manage.py send_test_email you@x.in`.

## 21. Features that need paid API keys are hidden
* Bill scanning (Anthropic API key): `BILL_SCAN_ENABLED` (env, default
  false). Off = no "Scan bill" buttons (dashboard, purchase list, purchase
  form, login page pitch) and `/purchase/scan/` redirects to the normal
  purchase form. Code kept; set `BILL_SCAN_ENABLED=true` + `ANTHROPIC_API_KEY`.
* Razorpay payments: only reachable when `SUBSCRIPTIONS_ENABLED=true` (§19).

## 22. Running without an email service
`EMAIL_VERIFICATION_ENABLED` (env, default **false**):
* Off: sign-up creates the account immediately (no code; the user's
  `AccountSecurity.email_verified` stays false); `/password-reset/` explains
  that the administrator resets passwords (Django admin or
  `python manage.py changepassword <username>`); the code screens redirect
  there. Logged-in users change their own password at
  `/account/password/change/` (current password required).
* On: the emailed-code sign-up (§ accounts) and forgot password (§20).
  Needs the SMTP settings; check with `send_test_email`.

## 23. Payment corrections and cancelled sales / purchases
* **Payments** (customer receipts incl. on-account and broker-collected,
  supplier payments incl. "paid with the bill", broker commission): Edit
  (amount, mode, date, notes, the invoice/bill it is against - same party,
  never a cancelled one) and Delete (confirmation + reason) from the sale,
  purchase, customer, supplier and broker pages; owner/manager only.
  `core/services/payment_corrections.py`, one transaction with
  `select_for_update`; every change writes `PaymentAudit` (before/after JSON,
  changed fields, reason, user). Delete removes the row, so balances are as if
  it never existed. The advance typed on a sale (`advance_received`) is
  corrected the same way (`/sales/<id>/advance/edit/`, recomputes
  `balance_amount`). Log: `/payments/corrections/` (filter by party/date).
  API: `PATCH`/`DELETE /api/v1/payments/<id>/` with `reason`,
  `payments/<id>/history/`, `payments/corrections/`.
* **Cancellation** (`core/services/cancellation.py`, owner/manager, reason
  ≥ 5 chars, irreversible): `Sale/Purchase.status` = active/cancelled +
  `cancelled_at/_by`, `cancel_reason`; `DocumentCancellation` keeps a snapshot.
  Cancelled documents stay listed (badge, status filter), detail page banner,
  PDF watermark; numbers are never reused (they stay in `Sale.objects`).
  **Every total uses `Sale.objects.active()` / `Purchase.objects.active()`**
  (`DocumentQuerySet` in `core/tenancy.py`); lookups through relations use
  `.exclude(sale__status="cancelled")` / `purchase__status`.
  - Sale: its `SaleLot` rows are snapshotted and deleted (stock comes back via
    `stock_moves`); payments against it and the advance become on-account
    money of the same customer (or the broker on a broker-collected truck),
    audited. A sale without customer and with money is refused.
  - Purchase: refused while any lot was sold or consumed (blockers listed);
    otherwise its lots leave stock (`stock_moves.lots()` excludes them) and
    its payments become on-account payments to the supplier. Production
    entries cannot be cancelled here. API: `POST sales|purchases/<id>/cancel/`.

# Round 4 — transport settlement, broker CD / brokerage, hamali automation

## 24. Freight follows the quantity
* `Sale.freight_rate_basis`: the rate in `transport_rate_per_ton` is per
  `ton` (default, old meaning), per `bag` or per `quintal`.
* The per-unit rate is the source of truth (`sale_service.freight_for`):
  rate × quantity, or a typed `freight_amount` in proportion to the
  quantity it was agreed for (`freight_basis_qty`, stored in kg — or packs
  for a per-bag rate). On save (`normalize_freight`) a typed total is
  re-derived when the quantity changed (sale edit: 20 → 16 bags turns
  5,000 into 4,000) and the implied rate (total ÷ tons) is stored. Editing
  only the rate drops the old typed total. Sales saved before this fall
  back to their last-saved quantity, so unchanged edits keep every total.
* Settlement: "Pay freight on the quantity received"
  (`freight_on_received`, ticked by default on a first unloading) reworks
  the freight on `received_weight_kg` (or `received_bags` for per-bag).
  Freight printed on the invoice (B, C) stays as loaded; the buyer's share,
  adjustment and your cost follow the received figure.
* New arrangement `supplier` (**S** — supplier pays the transporter): not in
  your books (like `separate`), shown for tracking only. The freight choice
  is grouped by who pays: us (A, E), split (C, F), customer (B, D,
  separate), supplier (S). Purchases already map supplier-paid freight to
  "Supplier charged this" (on the bill) or no amount (FOR, in the rate).

## 25. Transporter account
`sale_service.transport_account`: total freight − `transport_deduction`
(shortage / damage / late, entered at settlement) = payable; − paid
(advance `transport_paid_by_dealer` + `transport_paid_by_customer` + later
`TransportPayment` rows) = balance (e.g. 10,000 − 500 − 5,000 = 4,500).
"Pending" is total − paid. The deduction lowers your freight cost only
when you carry freight; it never changes what the buyer owes. Later
payments (`/sales/<id>/transport-payment/add/`, delete = manager+) settle
a cost already counted, so profit does not move. Shown on the sale page,
the settlement page and in the API (`transport_account`).

## 26. Broker defaults and printing CD / brokerage
* Broker: `default_cash_discount_type` (% / fixed ₹ / ₹ per ton) next to
  the rate (now 3 decimals, no 100 cap for fixed / per-ton).
* Sale form (and API): a broker sale with an empty commission rate or CD
  takes the broker's type + rate; JS fills them on change unless edited.
* `show_cd_on_invoice`, `show_brokerage_on_invoice` on Sale; defaults from
  the broker (`None` = business setting) else `Company` (off). Ticked, the
  invoice PDF and sale page show "Less: Cash discount", "Less: Brokerage"
  (only what the party cuts) and "Net payable" below the invoice total —
  taxable value, GST and the total are unchanged.

## 27. Hamali: manual override, switches, pending labour
* `hamali_manual` (Sale, Purchase): the amount typed over the worked-out
  hamali is kept; JS ticks it when the amount is edited.
* `Company.purchase_hamali_enabled` / `sale_hamali_enabled` (default on):
  off = no rule fields, nothing worked out, amounts typed by hand.
* `PurchaseExpense.is_paid` (default True) / `paid_date`: "Hamali paid now"
  on the purchase form (unticked = pending, still in cost); "Mark paid"
  (manager+) on the purchase page and on **Purchases → Unloading / hamali
  charges** (`/purchase/hamali/`, filters: date, supplier, status).
