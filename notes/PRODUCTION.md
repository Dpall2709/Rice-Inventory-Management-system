# Unit categories and production / manufacturing

*Written 4 December 2026.*

## 1. Unit categories (fixes "Unit Categories are not being created or functioning")

**Root cause.** There was no unit-category concept at all. The "Units &
categories" page managed `Unit` rows (name, symbol, decimals) and *product*
categories. Units had no family and no conversion factor, so nothing could
say "1 quintal = 100 kg", and there was nothing to create.

**Now:**

| Model | Fields |
|---|---|
| `UnitCategory` (per company) | `name` (unique per company), `kind` = `measure` / `pack`, `base_unit`, `description`, `is_active` |
| `Unit` | + `category` (nullable), `factor` = base units in one of this unit |

Defaults (seeded for new companies by `seed_company_catalog`, and for existing
companies by migration `0019`):

| Category | Base | Units (factor) |
|---|---|---|
| Weight | Kilogram | Gram 0.001 · Quintal 100 · Ton 1000 |
| Volume | Litre | Millilitre 0.001 |
| Count | Piece | Dozen 12 |
| Length | Metre | – |
| Pack (`pack`) | Bag | Box, Carton, Packet - all factor 1, never converted |

Pack units never convert into each other: how much a bag holds is the
product's pack size. Custom units are placed by name/symbol (`KNOWN_UNITS` in
`core/services/catalog.py`); unknown ones stay without a category (factor 1)
and the page shows a warning.

`core/services/units.py`: `convert(qty, from, to)` (raises
`UnitConversionError` across categories, between pack units, or for a unit
without category), `to_base`, `to_rate_units(product, qty, unit, pack_size)`
(bags -> kg via pack size), `best_unit`, `fmt`, `sync_base_unit`.

Validation (`UnitForm`, `UnitCategoryForm`): names and short forms unique per
company, case-insensitive; factor > 0; a measure category has exactly one
factor-1 unit (its base); the first unit of a category must be the base; the
base unit's factor stays 1; pack units have factor 1. Delete only when unused
(products / production lines), otherwise switched off; a category with units
is switched off, not deleted. Owner/manager change, staff view. Screens:
`/products/units/` (+ `unit-categories/<id>/`, `units/<id>/edit/`,
`units/convert/`).

## 2. Products, warehouses, lots

* `Product.kind`: trading (default) / raw / finished / byproduct / packaging.
  Filter on the product list and the stock report (`?kind=`).
* `Warehouse` (per company, default "Main"). A lot with no warehouse is in the
  default warehouse.
* `PurchaseItem.lot_number`, `PurchaseItem.warehouse` - optional. **The
  purchase form does not set them yet**; the purchase-form owner should add
  two optional per-line fields: *Lot / batch no.* (`lot_number`, text) and
  *Warehouse* (`warehouse`, dropdown of active company warehouses, empty =
  default). The API purchase serializer can expose the same two fields.

## 3. Stock lots - design and invariants

Every stock lot is a `PurchaseItem`. A completed production batch files its
outputs as `PurchaseItem`s of one **internal purchase** per batch:

* `Purchase.source = "production"`, supplier = the company's hidden
  `Mill(is_internal=True, mill_name="Own production")`.
* `Purchase.objects` / `Mill.objects` (default managers) **exclude** them;
  `Purchase.all_objects` / `Mill.all_objects` include them. FK access
  (`lot.purchase`) uses the unfiltered base manager.

So every existing list, ledger, payable, dashboard figure, API endpoint and
detail view (which all go through `Purchase.objects` / `Mill.objects` /
`mill.purchase_set` / `tenant_object_or_404`) skips production without code
changes, while the sales FIFO (which reads `PurchaseItem`) sells production
lots like any other.

Stock leaves a lot in two ways: `SaleLot` (sale) and `StockConsumption`
(production consumption, with lot cost snapshot). `core/services/stock_moves.py`
is the single place that sums them; `sale_service._sold_per_lot /
_sold_per_product` (hence `stock_lots`, `product_stock`, `allocate`, dashboard,
product list), the stock report and the product page use it.

Invariants:

1. lot stock = `bag_count` − Σ SaleLot.bag_count − Σ StockConsumption.bag_count ≥ 0;
   both writers (`save_sale`, `complete_batch`) lock the company's lots with
   `select_for_update` inside one transaction before counting.
2. A production purchase exists iff its batch is completed; it has
   `total_amount = Σ output allocated cost`, never payments, never appears in
   `Purchase.objects`.
3. Σ output `allocated_cost` = batch `total_cost` = material cost + expenses
   (exact to the paisa).
4. An output lot's landed cost per rate unit (`line_costing`) = allocated cost /
   quantity, so `SaleLot.cost_per_kg` and sale profit use the production cost.
5. `StockConsumption` and `SaleLot` both PROTECT their lot: a lot that has been
   sold or consumed cannot be deleted (purchase deletion raises
   `ProtectedError`, as it already did for sold lots).
6. Cancel of a completed batch is refused when any output lot has a SaleLot or
   StockConsumption; otherwise it deletes the batch's consumption rows and its
   internal purchase - stock returns exactly to its earlier state.

Audited places that read purchases directly: `core/views.py` product report
(now supplier purchases + produced + consumed), `insights.py` (cheapest
supplier excludes production), `costing.product_costing` (uses `all_objects`
on purpose - production cost counts for suggested prices), stock report
(purchased vs produced columns). Trade register / sale screens show "Own
production" as the source of a lot sold from production - intended.

Known limit: a batch's material cost is a snapshot. Editing a raw-material
purchase after a batch consumed it does not re-cost the batch (cancel and
complete again while the outputs are unsold).

## 4. Production app (`production/`)

* `ProductionRecipe` (+ inputs, outputs with yield % or qty, role, market
  value / NRV, fixed %, standard expenses) - per `batch_size` in `batch_unit`.
* `ProductionBatch` - `PRD-<year>-0001` (own series in `InvoiceSequence`,
  yearly per `Company.numbering_year`), type process / packing, status
  draft → in progress → completed → cancelled, warehouse, allocation method,
  recorded wastage, inputs (qty in any unit, optional pack size and chosen
  lot), expenses (labour, electricity, machine, processing, packaging,
  transport, other), outputs, `BatchEvent` audit trail (created / edited with
  before/after / started / completed / cancelled, user and time).
* Engine `production/services/engine.py`: `complete_batch`, `cancel_batch`,
  `start_batch`, `calculate` (preview), `next_batch_no`.
* Costing `production/services/costing.py` (pure): physical, sales value, NRV,
  fixed %; rounding paise to the main/largest output.
* Mass balance: in the base unit of the first non-packaging input; packaging
  and other unit categories are left out. outputs + wastage > input is refused
  unless "allow more output than input".
* Packing = the same engine: bulk + packaging material in, packed product out
  (1,000 kg rice + 20 empty bags + ₹200 → 20 × 50 kg bags at ₹1,520 each).

Screens under `/production/`: batches, new/edit, detail (inputs, lots used,
expenses, outputs with yield, cost share, cost per unit / pack, history),
packing, recipes, warehouses, reports. Roles: everyone views and drafts;
start / complete / cancel / delete draft, recipes, warehouses and report
downloads need owner or manager.

Reports (`/production/reports/`, PDF + Excel): daily, monthly, raw material
consumption, expenses, batch-wise costing, yield & wastage, product-wise
profit / loss (sales before GST − SaleLot cost snapshots), raw material vs
finished goods; finished / by-product / raw stock link to the stock report
with `?kind=`.

API: `/api/v1/production/recipes/` (read-only), `/api/v1/production/batches/`
(list, detail, create draft), `.../<id>/complete/`, `.../<id>/cancel/`
(owner / manager).
