---
title: Lekha Management System — Production Module User Manual
subtitle: For owners, managers and production supervisors of rice and pulse mills
version: 1.0
date: 7 December 2026
---

# About this manual

This manual explains the **Production** module of Lekha Management System in plain words. It is written for the people who run a rice or dal mill every day: the owner, the manager and the production supervisor.

You do not need any computer knowledge beyond using the app for purchases and sales. Every screen name, button and field label in this manual is written exactly as it appears in the app, in **bold**.

How to read it:

- **Chapter 1** explains the ideas: what a batch is, what a by-product is, how cost is shared.
- **Chapter 2** is the one-time setup. Do it once, before your first batch.
- **Chapters 3 and 4** are full worked examples: one rice batch and one dal batch, from purchase to sale.
- **Chapter 5** explains every production report.
- **Chapter 6** has the daily checklist, common mistakes, questions and a Hindi–English word list.

> **Note:** All the figures in Chapters 3, 4 and 5 were produced by running the app's own production engine on a test company called *Shree Annapurna Rice & Dal Mill*. The purchase rates, expenses and market values are examples we chose; your mill will have its own. The method stays the same.

Money is written the Indian way: ₹1,23,456.00. Weights are in kg; 1 quintal = 100 kg; a bag is 50 kg unless stated otherwise.

# 1. What the Production module does

## 1.1 In one paragraph

You buy raw material (paddy, raw dal). You run it through the mill. Out come the main product (rice, clean dal) and by-products (broken, bran, husk, churi). The Production module records this. It takes the raw material **out of stock**, puts the products **into stock**, and works out **what each product cost you to make**. When you later sell that rice or dal through the normal **Sales** screen, the app already knows its cost, so it can show your real profit.

<!-- diagram:flow -->

## 1.2 Key ideas

| Term | What it means in the app | Rice mill example | Dal mill example |
|---|---|---|---|
| Raw material | What goes into the machine. Product type **Raw material**. | Paddy (dhaan) | Raw tur dal |
| Finished good | The main thing you make and sell. Product type **Finished good**. | Rice (chawal) | Clean dal |
| By-product | Comes out along with the main product. Has a lower value. Product type **By-product**. | Broken rice, bran, husk | Broken dal, churi, waste |
| Packaging material | Empty bags, labels, thread used for packing. Product type **Packaging material**. | Empty 50 kg PP bag | Empty 30 kg bag |
| Recipe | Your standard process: what goes in, what you expect to come out, usual expenses. Saves typing. | "Paddy milling" per 1,000 kg | "Tur dal milling" per 1,000 kg |
| Batch | One actual production run. Gets a number like **PRD-2026-0001**. | 10,000 kg paddy milled on 2 Dec | 5,000 kg raw dal on 4 Dec |
| Lot | One parcel of stock with its own cost. Every purchase line is a lot. Every batch output becomes a new lot. | Bill KAT-1187: 200 bags paddy | Output lot PRD-2026-0003 |
| Warehouse | The godown where a lot is kept. Every company has a default one called **Main**. | Main, Mill store | Main |
| Yield | Output as a percentage of input. | 6,700 kg rice from 10,000 kg = 67% | 3,900 kg clean dal from 5,000 kg = 78% |
| Processing loss | Input minus all outputs. Moisture, dust, stones. | 200 kg (2%) | 50 kg (1%) |
| Recorded wastage | The part of the loss you actually weighed and noted (stones, dust). The rest of the loss is unrecorded. | 50 kg stones and dust | – |
| Cost allocation | How the total cost of a batch is shared among the outputs. Four methods, below. | | |

## 1.3 The total cost of a batch

The app always works out the total cost the same way:

- **Raw material cost** – the real *landed cost* of the exact stock lots used. Landed cost = bill rate plus your own transport, hamali and other expenses on that purchase bill. GST is *not* part of cost, because you claim it back.
- **Packaging material cost** – the landed cost of the empty bags used, if any.
- **Expenses** of the batch – Labour, Electricity / power, Machine / maintenance, Processing charges, Packaging / packing, Transport, Other.

**Total production cost = raw material + packaging + expenses.**

Loss and wastage carry no cost of their own. The good output absorbs it. That is why rice costs more per kg than paddy.

## 1.4 The four ways to share the cost (cost allocation methods)

On every batch and recipe you choose **Share the cost by**. The choices are:

| Option on screen | Plain meaning | When to use |
|---|---|---|
| **Physical quantity (by weight / volume)** | Every kg of output costs the same. | Only when all outputs are worth about the same per kg. Rarely right for a rice or dal mill. |
| **Relative sales value** | Each output carries cost in proportion to what it will sell for (quantity × market value). | When all outputs are real products with steady prices. |
| **By-products at net realisable value, rest to main products** (NRV) | Each by-product is costed at what it will fetch (its NRV). That value is taken off the total. The rest goes to the main product. | **Recommended for rice and dal mills.** By-products show a sensible cost; the main product carries the real cost of production. |
| **Fixed percentages** | You decide the share of each output (for example 85%, 9%, 5%, 1%). Must add up to exactly 100%. | When your accountant has given you fixed ratios. |

For the sales value and NRV methods you must fill in **Market value / NRV per rate unit** for each output (for example ₹40 per kg for rice, ₹3 per kg for husk). For fixed percentages fill in **Cost share %**.

> **Tip:** NRV (net realisable value) means "what this by-product will bring in, minus any further cost to sell it". For husk sold at the mill gate for ₹3 a kg, the NRV is ₹3.

The app rounds each share to the paisa. The shares always add up exactly to the total cost; any rounding paisa goes to the main product.

## 1.5 Who can do what (roles)

Your login has a role: **Owner**, **Manager** or **Staff**.

| Action | Staff | Manager | Owner |
|---|---|---|---|
| See batches, recipes, warehouses and reports | Yes | Yes | Yes |
| Create a new batch and save it as a draft; edit a draft or running batch | Yes | Yes | Yes |
| **Start**, **Complete batch**, **Cancel batch**, delete a draft | No | Yes | Yes |
| **Save and complete** button on the batch form | Not shown | Yes | Yes |
| Create, edit or delete recipes | No | Yes | Yes |
| Add or edit warehouses | No | Yes | Yes |
| **Download PDF** / **Download Excel** of production reports | No | Yes | Yes |

A good habit: the supervisor (Staff) enters the batch as a draft on the floor. The manager checks it and presses **Complete batch**.

## 1.6 Batch status flow

<!-- diagram:status -->

| Status | What it means | Stock changed? | Can edit? |
|---|---|---|---|
| **Draft** | Entered but not started. Figures on screen are an *estimate*. | No | Yes |
| **In progress** | The run has started on the floor. Still only an estimate. | No | Yes |
| **Completed** | Raw material is taken out of stock. Outputs are added to stock with their cost. | **Yes** | No |
| **Cancelled** | The batch is switched off. If it was completed, the stock is put back exactly as before. | Reversed | No |

Rules the app follows:

- **Start** is only possible from Draft.
- **Complete batch** is possible from Draft or In progress. Starting is optional.
- A Completed or Cancelled batch cannot be edited. The app says: *"A completed or cancelled batch cannot be edited."*
- Only a Draft can be deleted (the bin icon on the batch page). Anything else must be cancelled, so the history is kept. The app says: *"Only a draft can be deleted. Cancel the batch instead."*
- When you press **Cancel batch**, the app asks *"Reason for cancelling?"*. The reason is saved and shown on the batch.

**What cancel does to a completed batch.** It removes the output lots and gives back the raw material and packaging that were used. Stock returns exactly to what it was before the batch.

**When cancel is refused.** If any output of the batch has already been sold, or used in another batch (for example the rice was packed), the app refuses:

> **Warning:** *"Some output of this batch has already been sold or used in another batch, so it cannot be cancelled. Cancel those sales / batches first."* On the batch page the **Cancel batch** button is greyed out with the hint *"Output already sold or used"*.

## 1.7 Where to find it

In the left menu, under the heading **Production**:

| Menu item | Opens |
|---|---|
| **Batches** | The list of production batches (**Production batches**) |
| **Packing** | The same list, showing packing batches only |
| **Recipes** | **Recipes / processes** |
| **Warehouses** | **Warehouses / godowns** |
| **Production reports** | The eight production reports |

The stock of raw material, finished goods and by-products is seen in **Reports → Stock** (also linked from the production reports page).

# 2. One-time setup

Do these steps once, in this order. It takes about 30 minutes.

## 2.1 Units and unit categories

Menu: **Buying → Units & categories**.

The app already creates the standard units for every new company. Check that you see them:

| Unit category | Type | Base unit | Other units (factor) |
|---|---|---|---|
| Weight | Measure | Kilogram (kg) | Gram 0.001 · Quintal (qtl) 100 · Ton 1000 |
| Count | Measure | Piece (pcs) | Dozen 12 |
| Volume | Measure | Litre | Millilitre 0.001 |
| Length | Measure | Metre | – |
| Pack | Packs | Bag | Box, Carton, Packet – factor 1 |

What this means for you:

- **Weight units convert into each other.** You can enter a batch input as **100 qtl** and the app understands 10,000 kg.
- **Bag is a pack unit.** A bag does not convert by itself. How many kg are in a bag comes from the product's pack size (for example 50 kg). So a 50 kg bag of paddy and a 30 kg bag of dal are both fine.
- A unit shown with an orange **none** badge has no category. It cannot be converted. Edit it and choose its **Unit category**.

To add your own unit, use the **Units** box on the same page: **Unit name**, **Short form**, **Unit category**, **Base units in one of this unit** (for example 100 for quintal) and **Allow decimals (12.345)**, then **Add unit**. The **Unit converter** button lets you check a conversion, for example 2.5 quintal to kg.

> **Tip:** Do not create a second "kg" unit. Use the one already there. Two kg units cannot both be the base of Weight.

## 2.2 Product types

Every product has a **Product type**. The production screens and reports use it.

| Product type | Use it for |
|---|---|
| **Trading goods** | Things you buy and sell as they are, without processing (default). |
| **Raw material** | Paddy, raw dal. |
| **Finished good** | Rice, clean dal, packed rice. |
| **By-product** | Broken rice, bran, husk, broken dal, churi, waste. |
| **Packaging material** | Empty bags, labels, stitching thread. |

## 2.3 Warehouses (godowns)

Menu: **Production → Warehouses**.

Every company starts with one warehouse called **Main**, marked **default**. If you have only one godown you need to do nothing.

If you have more than one (for example a paddy yard and a finished-goods store):

1. Fill in **Warehouse name** (for example *Mill store*), **Code** (optional), **Address** (optional).
2. Tick **Default warehouse** only for the one where most stock is kept.
3. Press **Add warehouse**.

The table shows **Lots in stock** for each warehouse. The default warehouse cannot be switched off.

Once you have more than one warehouse, a **Warehouse** box appears on each purchase line, and a batch can be limited to one warehouse (see 3.3).

## 2.4 Products

Menu: **Buying → Products → Add Product**. Fill in **Product name**, **Category**, **Product type**, **Counted in (pack unit)**, **Priced per (rate unit)**, **Rate units in one pack**, **HSN / SAC code** and **GST %**, then **Save product** (or **Save & add another**).

The products we use in this manual:

| Product name | Product type | Counted in | Priced per | Rate units in one pack |
|---|---|---|---|---|
| Paddy (Dhaan) | Raw material | Bag | Kg | 50 |
| Rice - loose | Finished good | Kg | Kg | 1 |
| Rice - 50 kg bag | Finished good | Bag | Kg | 50 |
| Broken Rice (Khanda) | By-product | Bag | Kg | 50 |
| Rice Bran (Chokar) | By-product | Bag | Kg | 50 |
| Husk (Bhusa) | By-product | Bag | Kg | 50 |
| Empty PP bag 50 kg | Packaging material | Piece | Piece | 1 |
| Raw Tur Dal | Raw material | Bag | Kg | 50 |
| Clean Tur Dal | Finished good | Bag | Kg | 50 |
| Broken Dal | By-product | Bag | Kg | 50 |
| Churi | By-product | Bag | Kg | 50 |
| Dal Waste | By-product | Bag | Kg | 50 |

Why two rice products? *Rice - loose* is the rice as it comes off the polisher, kept in bulk and counted in kg. *Rice - 50 kg bag* is the packed, stitched bag you sell. A **packing** batch turns one into the other and adds the cost of the empty bag and stitching (see 3.8). If you sell straight from the mill in 50 kg bags without a separate packing step, you can make the milling batch output *Rice - 50 kg bag* directly and skip packing.

> **Note:** A product that has been used in production cannot be deleted. If you try, the app switches it off instead: *"… is used in production records, so it was deactivated instead of deleted."*

## 2.5 Recipes

Menu: **Production → Recipes → New recipe**.

A recipe is your standard process. When you start a new batch from a recipe, the app fills in all the lines for you, scaled to the quantity you put in.

**The recipe form has four parts:**

1. **Recipe name**, **Type** (*Production / processing* or *Packing*), **Standard batch size**, **Batch unit**, **Share the cost by**, **Description**, **Active**.
2. **Inputs per batch** – **Material**, **Quantity**, **Unit**, **Pack size**.
3. **Expected outputs** – **Output**, **Main / by-product**, **Expected yield %** *or* **…or quantity per batch**, **Unit**, **Pack size**, **Market value / NRV per rate unit**, **Cost share %**. *"Yield % is of the total input, in the batch unit."*
4. **Standard expenses per batch** – **Expense**, **Amount (₹)**, **Note**.

Use **Add row** to add more lines. Press **Save recipe**.

**Recipe 1 – Paddy milling** (Standard batch size 1,000, Batch unit kg, Share the cost by: *By-products at net realisable value, rest to main products*)

| Line | Product | Role | Expected yield % | Pack size | Market value / NRV per kg |
|---|---|---|---|---|---|
| Input | Paddy (Dhaan) 1,000 kg | – | – | – | – |
| Output | Rice - loose | Main product | 67 | 1 | ₹40 |
| Output | Broken Rice (Khanda) | By-product | 10 | 50 | ₹22 |
| Output | Rice Bran (Chokar) | By-product | 8 | 50 | ₹18 |
| Output | Husk (Bhusa) | By-product | 13 | 50 | ₹3 |

Standard expenses per 1,000 kg: Labour ₹600, Electricity / power ₹450, Machine / maintenance ₹150. (The missing 2% is the normal processing loss.)

**Recipe 2 – Tur dal milling** (per 1,000 kg, NRV method)

| Line | Product | Role | Expected yield % | Market value / NRV per kg |
|---|---|---|---|---|
| Input | Raw Tur Dal 1,000 kg | – | – | – |
| Output | Clean Tur Dal | Main product | 78 | ₹130 |
| Output | Broken Dal | By-product | 10 | ₹70 |
| Output | Churi | By-product | 8 | ₹25 |
| Output | Dal Waste | By-product | 3 | ₹0 |

Standard expenses per 1,000 kg: Labour ₹800, Electricity / power ₹600, Processing charges ₹300, Machine / maintenance ₹200.

On the **Recipes / processes** page each recipe shows a summary (**In**, **Out**, **Expenses**) and the buttons **Use** (start a batch from it), **Edit** and the bin icon (delete). A recipe already used by batches is switched **off** instead of deleted.

# 3. Rice production – a complete example

In this example we buy 10,000 kg of paddy, mill it, pack some of the rice into 50 kg bags and sell it. Every figure below came from the app.

**Assumptions used in this example**

| Item | Value |
|---|---|
| Paddy purchase | 200 bags × 50 kg = 10,000 kg at ₹21.50 per kg, no GST (paddy is exempt) |
| Our own transport on that purchase | ₹5,000 |
| Batch expenses | Labour ₹6,000 · Electricity ₹4,500 · Machine / maintenance ₹1,500 |
| Market values used for costing | Rice ₹40/kg · Broken ₹22/kg · Bran ₹18/kg · Husk ₹3/kg |
| Empty bags | 500 PP bags at ₹12 each + 18% GST |
| Packing expense | ₹300 for filling and stitching 20 bags |

## 3.1 Step 1 – Buy the paddy (purchase entry)

Menu: **Buying → Purchases → Enter a bill**. This is the normal purchase screen; nothing special is needed for production.

| Field | Entered |
|---|---|
| Supplier | Kisan Agro Traders |
| Invoice no. | KAT-1187 · Date 01-12-2026 · No GST |
| Product / Pack size / Qty (paid) / Rate | Paddy (Dhaan) · 50 · 200 · 21.50 |
| Lot / batch no. (optional) | can be left blank |
| **Transport / freight (₹)** | 5,000 (not ticked "Mill charged this on the bill", so it is our own cost) |

What the app works out:

| Figure | Amount |
|---|---|
| Goods value (10,000 kg × ₹21.50) | ₹2,15,000.00 |
| Bill total owed to supplier | ₹2,15,000.00 |
| Our own transport | ₹5,000.00 |
| **Landed cost** | **₹2,20,000.00** |
| **Landed cost per kg** | **₹22.00** |

The ₹22.00 per kg is what production will charge for this paddy.

Also buy the empty bags: supplier *Raipur Packaging*, bill RP-552, **Empty PP bag 50 kg**, Pack size 1, Qty 500, Rate ₹12, GST 18%. Bill total ₹7,080.00 (₹6,000 + ₹1,080 GST). Landed cost per bag = **₹12.00** (GST is left out of cost).

## 3.2 Step 2 – Check the input stock

Menu: **Reports → Stock** (or on the production reports page, the tab **Raw material stock**).

| Product | Closing balance |
|---|---|
| Paddy (Dhaan) (50 kg bag) | 200 bags = 10,000 kg, average cost ₹22.00/kg |
| Empty PP bag 50 kg | 500 pcs, ₹12.00 each |

> **Tip:** Always check stock before entering a batch. A batch cannot use more than you have (see 6.2).

## 3.3 Step 3 – Create the batch

Menu: **Production → Batches → New batch**. The page is called **New production batch**.

**Fill in from the recipe.** At the top, in **Start from a recipe**, choose *Paddy milling (1000 kg)*. In **Input quantity (recipe's batch unit)** type **10000**. Press **Fill in from recipe**. The app fills every line, scaled ×10: inputs 10,000 kg paddy; outputs Rice 6,700, Broken 1,000, Bran 800, Husk 1,300; Labour ₹6,000, Electricity ₹4,500, Machine ₹1,500. You only correct what is different today.

**The Batch box:**

| Field | What to enter | Example |
|---|---|---|
| **Date** | The production date. | 02-12-2026 |
| **Type** | *Production / processing* (or *Packing*). | Production / processing |
| **Recipe** | Filled in for you. Optional. | Paddy milling |
| **Warehouse** | Leave **Any warehouse** to take stock from every godown. Choose one to take raw material only from that godown; the outputs are also stored there. | Any warehouse |
| **Share the cost by** | The allocation method (1.4). | By-products at net realisable value, rest to main products |
| **Allow more output than input (e.g. water added)** | Leave unticked for milling. | – |
| **Recorded wastage** / **Wastage unit** / **Wastage note** | What you actually weighed and threw away. | 50 · kg · Stones, dust |
| **Notes** | Anything useful. | – |

**Inputs – raw material and packaging used**

| Material | Quantity | Unit | Pack size | Lot (empty = oldest first) |
|---|---|---|---|---|
| Paddy (Dhaan) | 100 | qtl | (blank) | FIFO |

You can type the quantity in any weight unit (kg, quintal, ton) or in bags (choose **Unit** = bag and fill **Pack size** 50). Leave **Lot** on **FIFO** to use the oldest stock first, or pick a particular lot (for example a particular truck of paddy). The lot list shows bill number, date, bags left and warehouse.

**Expenses**

| Expense | Amount (₹) | Note |
|---|---|---|
| Labour | 6,000 | 12 workers, 2 shifts |
| Electricity / power | 4,500 | Huller + polisher |
| Machine / maintenance | 1,500 | Rubber roll change |
| **Total** | **12,000** | |

**Outputs – what was produced**

| Output | Main / by-product | Quantity | Unit | Pack size | Market value / NRV per rate unit |
|---|---|---|---|---|---|
| Rice - loose | Main product | 6,700 | kg | 1 | 40 |
| Broken Rice (Khanda) | By-product | 1,000 | kg | 50 | 22 |
| Rice Bran (Chokar) | By-product | 800 | kg | 50 | 18 |
| Husk (Bhusa) | By-product | 1,300 | kg | 50 | 3 |

**Pack size** is how many kg go in one bag of the new stock lot. 1,000 kg broken rice in 50 kg bags = 20 bags.

Press **Save draft**. The batch gets its number, **PRD-2026-0001**, and opens in **Draft** status. (A manager can instead press **Save and complete** to do everything in one go.)

## 3.4 Step 4 – Check the draft, start and complete

On the batch page you see three boxes at the top. In a draft they are an **estimate** based on the lots FIFO would use today:

| Box | Shows |
|---|---|
| **Total production cost** | ₹2,32,000.00 – material ₹2,20,000.00 + expenses ₹12,000.00 · estimate |
| **Input → output** | 10,000 → 9,800 kg, yield 98.00% |
| **Processing loss** | 200 kg, 2.00% · recorded wastage 50 |

If anything is wrong, press **Edit**. When the paddy goes into the machine, a manager may press **Start** (status becomes **In progress**). When the run is over and the outputs are weighed, the manager presses **Complete batch** and confirms *"Complete the batch now? Stock will be updated."* The app shows *"Batch PRD-2026-0001 completed: stock updated."*

The **History** box at the bottom records every step with user and time: created → draft, started → in_progress, completed → completed.

## 3.5 Step 5 – Consumption (what was taken out of stock)

The **Inputs** box on the completed batch shows:

| Material | Quantity | In rate unit | Cost |
|---|---|---|---|
| Paddy (Dhaan) | 100 qtl | 10,000 kg | ₹2,20,000.00 |

and below it: *Taken from lots: Paddy (Dhaan) · KAT-1187 · 200 × 50 @ ₹22.0000 = ₹2,20,000.00*.

If the paddy had come from two trucks at different rates, you would see two lots here, oldest first, each at its own landed cost.

## 3.6 Step 6 – Yield and loss

| Output | Quantity | Yield % |
|---|---|---|
| Rice - loose | 6,700 kg | 67.00 |
| Broken Rice (Khanda) | 1,000 kg | 10.00 |
| Rice Bran (Chokar) | 800 kg | 8.00 |
| Husk (Bhusa) | 1,300 kg | 13.00 |
| **Total output** | **9,800 kg** | **98.00** |
| Processing loss (input − output) | 200 kg | 2.00 |
| of which recorded wastage | 50 kg | 0.50 |
| of which unrecorded loss (moisture, dust) | 150 kg | 1.50 |

<!-- diagram:rice_split -->

**Yield %** = output ÷ input × 100. **Loss %** = (input − all outputs) ÷ input × 100.

## 3.7 Step 7 – Cost allocation, cost per kg and per bag

Total cost to share: **₹2,32,000.00** (paddy ₹2,20,000 + expenses ₹12,000).

This batch was completed with the **NRV** method. The box **Outputs and cost allocation** shows:

| Output | Quantity | Packs | Yield % | Cost share | Cost / rate unit | Cost / 50 kg bag |
|---|---|---|---|---|---|---|
| Rice - loose (main) | 6,700 kg | 6,700 × 1 | 67.00 | ₹1,91,700.00 (82.63%) | ₹28.6119 /kg | ₹1,430.60 |
| Broken Rice (by) | 1,000 kg | 20 × 50 | 10.00 | ₹22,000.00 (9.48%) | ₹22.0000 /kg | ₹1,100.00 |
| Rice Bran (by) | 800 kg | 16 × 50 | 8.00 | ₹14,400.00 (6.21%) | ₹18.0000 /kg | ₹900.00 |
| Husk (by) | 1,300 kg | 26 × 50 | 13.00 | ₹3,900.00 (1.68%) | ₹3.0000 /kg | ₹150.00 |
| **Total allocated** | | | | **₹2,32,000.00** | | |

How NRV worked: by-products at their NRV = 1,000 × ₹22 + 800 × ₹18 + 1,300 × ₹3 = ₹40,300. The rest, ₹2,32,000 − ₹40,300 = **₹1,91,700**, is the cost of 6,700 kg rice = **₹28.61 per kg**, or **₹1,430.60 per 50 kg** of loose rice (₹2,861.19 per quintal).

> **Note:** The screen shows **Cost / pack** using each lot's pack size. Loose rice has pack size 1, so it shows ₹28.61 per kg. The per-50-kg figure above (₹1,430.60) is simply ₹28.6119 × 50.

**The same batch with each method (figures from the app):**

| Output | Physical quantity | Relative sales value | NRV (used) | Fixed % (85 / 9 / 5 / 1) |
|---|---|---|---|---|
| Rice – total | ₹1,58,612.24 | ₹2,01,673.70 | ₹1,91,700.00 | ₹1,97,200.00 |
| Rice – per kg | ₹23.67 | ₹30.10 | ₹28.61 | ₹29.43 |
| Rice – per 50 kg | ₹1,183.68 | ₹1,505.03 | ₹1,430.60 | ₹1,471.64 |
| Broken – per kg | ₹23.67 | ₹16.56 | ₹22.00 | ₹20.88 |
| Bran – per kg | ₹23.67 | ₹13.55 | ₹18.00 | ₹14.50 |
| Husk – per kg | ₹23.67 | ₹2.26 | ₹3.00 | ₹1.78 |
| Husk – total | ₹30,775.51 | ₹2,934.80 | ₹3,900.00 | ₹2,320.00 |
| **Total (all methods)** | **₹2,32,000.00** | **₹2,32,000.00** | **₹2,32,000.00** | **₹2,32,000.00** |

How to read this:

- **Physical quantity** makes husk cost ₹23.67 per kg though it sells for ₹3. Every husk sale would then show a big loss and every rice sale a fake big profit. Avoid it for milling.
- **Relative sales value** and **NRV** both give sensible figures. NRV keeps each by-product at its market value, so by-product sales show near-zero profit and the main product shows the true margin. This is the usual accounting practice for mills.
- **Fixed %** is fine if your percentages are realistic. Here 1% for husk gives ₹1.78 per kg, a little below market.

> **Tip:** You can try different methods on a draft before completing. Change **Share the cost by**, press **Save draft**, and look at the **Outputs and cost allocation** box. Nothing in stock changes until you complete.

## 3.8 Step 8 – Output stock after completion

**Stock before and after batch PRD-2026-0001**

| Product | Before | After | Change |
|---|---|---|---|
| Paddy (Dhaan) | 200 bags (10,000 kg) | 0 | −10,000 kg (Used in production) |
| Rice - loose | 0 | 6,700 kg | +6,700 kg (Produced) |
| Broken Rice (Khanda) | 0 | 20 bags (1,000 kg) | +20 bags |
| Rice Bran (Chokar) | 0 | 16 bags (800 kg) | +16 bags |
| Husk (Bhusa) | 0 | 26 bags (1,300 kg) | +26 bags |

Each output is now a stock lot numbered with the batch (PRD-2026-0001), priced at its cost per kg, kept in the batch's warehouse. You can sell any of them through **Sales** at once.

The output does **not** appear in **Purchases**, in any supplier's ledger or in payables. It is your own production, filed under a hidden internal supplier called *Own production*.

## 3.9 Step 9 – Packing 1,000 kg rice into 20 bags of 50 kg

Menu: **Production → Batches → New packing** (or **Production → Packing**, then **New packing**). The page is called **New packing batch**: *"the bulk product and the packaging material (bags, labels) go in, the packed product comes out."*

| Part | Line |
|---|---|
| Batch | Date 03-12-2026 · Type *Packing* · Share the cost by *Physical quantity* |
| Input 1 | Rice - loose · 1,000 · kg |
| Input 2 | Empty PP bag 50 kg · 20 · pcs |
| Expense | Packaging / packing · ₹300 · Filling and stitching |
| Output | Rice - 50 kg bag · Main product · 20 · **Unit** bag · **Pack size** 50 |

After **Complete batch** (number **PRD-2026-0002**):

| Item | Amount |
|---|---|
| Rice - loose, 1,000 kg at ₹28.61 | ₹28,610.00 |
| Empty bags, 20 at ₹12.00 | ₹240.00 |
| Packing expense | ₹300.00 |
| **Total cost of 20 packed bags** | **₹29,150.00** |
| **Cost per 50 kg bag** | **₹1,457.50** |
| Cost per kg packed | ₹29.15 |

Packaging material is left out of the weight balance, so this batch shows input 1,000 kg → output 1,000 kg, yield 100%, loss 0.

Stock after packing: Rice - loose 6,700 → **5,700 kg**; Rice - 50 kg bag 0 → **20 bags**; Empty PP bag 50 kg 500 → **480 pcs**.

## 3.10 Step 10 – Sell the rice and see the profit

Menu: **Selling → Sales → New sale**. Nothing special: choose the product **Rice - 50 kg bag**, Pack size 50, Qty 10, Rate ₹40 per kg. In **Take stock from** leave it empty to sell the oldest lot first, or choose the lot PRD-2026-0002.

The app knows the cost of these bags from the packing batch. On the sale page, the owner-only box **Cost & profit (owner only)** shows:

| Figure | Amount |
|---|---|
| Sale value before GST (10 bags × 50 kg × ₹40) | ₹20,000.00 |
| Cost (10 bags × ₹1,457.50) | ₹14,575.00 |
| **Profit** | **₹5,425.00 (27.13%)** |

GST on the sale is collected for the government and is not part of profit.

Other sales made in the example (all through the normal sale screen):

| Product | Sold | Sale value | Cost from production | Profit |
|---|---|---|---|---|
| Broken Rice (Khanda) | 10 bags at ₹23/kg | ₹11,500.00 | ₹11,000.00 | ₹500.00 |
| Husk (Bhusa) | 26 bags at ₹3.20/kg | ₹4,160.00 | ₹3,900.00 | ₹260.00 |

Notice the by-products show a small, honest profit: their cost is their NRV. The real milling margin shows on the rice.

> **Warning:** You cannot sell more than you produced. Trying to sell 11 bags of *Rice - 50 kg bag* when 10 are left is refused: *"… only 10 bag in stock, you asked for 11."*

# 4. Pulse (dal) production – a complete example

## 4.1 Assumptions

| Item | Value |
|---|---|
| Purchase | Raw Tur Dal, 100 bags × 50 kg = 5,000 kg at ₹90.00/kg, bill VP-0931 from Vidarbha Pulses, 03-12-2026, no GST |
| Our own hamali on the purchase | **Labour / hamali (₹)** 2,000 |
| Landed cost | ₹4,50,000 + ₹2,000 = ₹4,52,000.00 → **₹90.40 per kg** |
| Batch date | 04-12-2026, recipe *Tur dal milling*, NRV method |
| Expenses | Labour ₹4,000 · Electricity ₹3,000 · Processing charges ₹1,500 (oil and water polishing) · Machine / maintenance ₹1,000 = **₹9,500** |
| Outputs | Clean Tur Dal 3,900 kg (main, ₹130/kg) · Broken Dal 500 kg (₹70/kg) · Churi 400 kg (₹25/kg) · Dal Waste 150 kg (₹0) |
| Loss | 50 kg |

## 4.2 About the waste line

Dal mills get some material that has little or no value: dust, stones, shrivelled grain, sweepings. You have two correct ways to enter it:

1. **Keep it as a by-product with NRV ₹0** (used in this example). It goes into stock as *Dal Waste* at zero cost. You can see how much is lying in the godown, and if you later sell it to a cattle-feed buyer, the whole sale is profit. It does not take any cost away from clean dal.
2. **If you throw it away**, do not make it an output. Enter it in **Recorded wastage** (150 kg, note "dust, stones"). Then the loss is 200 kg (4%), of which 150 kg is recorded.

With the NRV method both ways give clean dal exactly the same cost. With the physical quantity method they do not: a waste output would take ₹13,984.85 of cost, which is wrong. Another reason to use NRV.

Churi (husk and powder sold as cattle feed) has a real market, so give it its NRV (₹25/kg here).

## 4.3 Production entry

Menu: **Production → Batches → New batch** → **Start from a recipe**: *Tur dal milling* → **Input quantity** 5000 → **Fill in from recipe**. The recipe gives 3,900 / 500 / 400 / 150 kg and the four expenses. Check against the actual weights, then **Save draft** and **Complete batch**. The batch number is **PRD-2026-0003**.

| Inputs | Quantity | In rate unit | Cost |
|---|---|---|---|
| Raw Tur Dal | 5,000 kg | 5,000 kg | ₹4,52,000.00 |

| Box | Figure |
|---|---|
| Total production cost | ₹4,61,500.00 (material ₹4,52,000.00 + expenses ₹9,500.00) |
| Input → output | 5,000 → 4,950 kg, yield 99.00% |
| Processing loss | 50 kg, 1.00% |

## 4.4 Stock movement – before and after

| Product | Before batch | After batch | After selling 20 bags clean dal |
|---|---|---|---|
| Raw Tur Dal | 100 bags (5,000 kg) | 0 | 0 |
| Clean Tur Dal | 0 | 78 bags (3,900 kg) | 58 bags (2,900 kg) |
| Broken Dal | 0 | 10 bags (500 kg) | 10 bags |
| Churi | 0 | 8 bags (400 kg) | 8 bags |
| Dal Waste | 0 | 3 bags (150 kg) | 3 bags |

## 4.5 Cost calculation

**NRV method (used):**

| Output | Quantity | Yield % | Cost share | Cost / kg | Cost / 50 kg bag |
|---|---|---|---|---|---|
| Clean Tur Dal (main) | 3,900 kg | 78.00 | ₹4,16,500.00 (90.25%) | ₹106.79 | ₹5,339.75 |
| Broken Dal | 500 kg | 10.00 | ₹35,000.00 (7.58%) | ₹70.00 | ₹3,500.00 |
| Churi | 400 kg | 8.00 | ₹10,000.00 (2.17%) | ₹25.00 | ₹1,250.00 |
| Dal Waste | 150 kg | 3.00 | ₹0.00 | ₹0.00 | ₹0.00 |
| **Total** | **4,950 kg** | **99.00** | **₹4,61,500.00** | | |

Step by step: by-products at NRV = 500 × ₹70 + 400 × ₹25 + 150 × ₹0 = ₹45,000. Clean dal = ₹4,61,500 − ₹45,000 = ₹4,16,500 ÷ 3,900 kg = **₹106.79 per kg** (₹10,679.49 per quintal).

**Compared with the other methods (from the app):**

| Clean Tur Dal | Physical quantity | Relative sales value | NRV (used) |
|---|---|---|---|
| Total cost | ₹3,63,606.06 | ₹4,23,877.71 | ₹4,16,500.00 |
| Per kg | ₹93.23 | ₹108.69 | ₹106.79 |
| Per 50 kg bag | ₹4,661.62 | ₹5,434.33 | ₹5,339.75 |
| Churi per kg | ₹93.23 | ₹20.90 | ₹25.00 |

Again, the physical method makes churi cost ₹93 per kg when it sells for ₹25 – clearly wrong.

**Sale.** 20 bags of Clean Tur Dal at ₹135/kg (1,000 kg) = ₹1,35,000.00. Cost = ₹1,06,790.00. Profit = **₹28,210.00 (20.90%)**.

## 4.6 Which reports to open after a dal batch

| Question | Open |
|---|---|
| Did I get my normal 78% clean dal? | **Production reports → Yield & wastage** |
| What did the batch cost and what is clean dal costing per kg? | **Batch-wise costing** |
| How much raw dal did I use this month? | **Raw material consumption** |
| How much clean dal, broken and churi is in the godown, and its value? | Tabs **Finished goods stock** and **By-product stock** |
| Am I making money on clean dal? | **Product-wise profit / loss** |

# 5. Production reports

Menu: **Production → Production reports** (or the **Reports** button on the batches page).

## 5.1 How the reports page works

- Tabs across the top choose the report: **Daily production**, **Monthly production**, **Raw material consumption**, **Production expenses**, **Batch-wise costing**, **Yield & wastage**, **Product-wise profit / loss**, **Raw material vs finished goods**. Three more tabs, **Finished goods stock**, **By-product stock** and **Raw material stock**, open the Stock report filtered to that product type.
- Filters: **From** and **To** dates, then **Apply**. When you first open the page the period is from the start of the financial year (1 April) to today. The Product-wise profit / loss report also has a **Product type** filter.
- Only **completed** batches are counted. Drafts did nothing to stock; cancelled batches were reversed.
- **Download PDF** (landscape A4) and **Download Excel** are shown to owners and managers. The PDF and Excel show exactly the same table as the screen.
- Weights are in each batch's base unit (kg for a rice or dal mill).

All sample figures below are for 1–7 December 2026 with the three batches of Chapters 3 and 4: PRD-2026-0001 (rice milling), PRD-2026-0002 (packing), PRD-2026-0003 (dal milling).

> **Note:** Packing batches are counted in the period totals like any other batch. In the samples, the 1,000 kg of rice that was packed is counted once as output of the milling batch and again as input and output of the packing batch. Keep this in mind when you read the total input and output; see 5.10.

## 5.2 Daily production

One row per day: how many batches, input, output, loss, yield, and their cost.

| Date | Batches | Input (kg) | Output (kg) | Loss (kg) | Yield % | Material cost | Expenses | Total cost |
|---|---|---|---|---|---|---|---|---|
| 02 Dec 2026 | 1 | 10,000 | 9,800 | 200 | 98.00 | ₹2,20,000.00 | ₹12,000.00 | ₹2,32,000.00 |
| 03 Dec 2026 | 1 | 1,000 | 1,000 | 0 | 100.00 | ₹28,850.00 | ₹300.00 | ₹29,150.00 |
| 04 Dec 2026 | 1 | 5,000 | 4,950 | 50 | 99.00 | ₹4,52,000.00 | ₹9,500.00 | ₹4,61,500.00 |
| **Total** | **3** | **16,000** | **15,750** | **250** | **98.44** | **₹7,00,850.00** | **₹21,800.00** | **₹7,22,650.00** |

How to read it: look at the yield of each day. A day well below your usual figure needs a question to the supervisor (wet paddy? machine trouble? wrong weighing?).

## 5.3 Monthly production

The same columns, one row per month. Use it to compare months and for your monthly review.

| Month | Batches | Input (kg) | Output (kg) | Loss (kg) | Yield % | Material cost | Expenses | Total cost |
|---|---|---|---|---|---|---|---|---|
| Dec 2026 | 3 | 16,000 | 15,750 | 250 | 98.44 | ₹7,00,850.00 | ₹21,800.00 | ₹7,22,650.00 |

## 5.4 Raw material consumption

What production used, per material, with its cost.

| Material | Type | Quantity | Unit | Packs | Avg cost / unit | Cost |
|---|---|---|---|---|---|---|
| Empty PP bag 50 kg | Packaging material | 20 | pcs | 20 | ₹12.00 | ₹240.00 |
| Paddy (Dhaan) | Raw material | 10,000 | kg | 200 | ₹22.00 | ₹2,20,000.00 |
| Raw Tur Dal | Raw material | 5,000 | kg | 100 | ₹90.40 | ₹4,52,000.00 |
| Rice - loose | Finished good | 1,000 | kg | 1,000 | ₹28.61 | ₹28,610.00 |
| **Total** | | | | | | **₹7,00,850.00** |

How to read it: compare the average cost per kg month to month. A rise means you are buying dearer paddy or paying more transport. The *Rice - loose* line is the rice that went into packing.

## 5.5 Production expenses

Expenses of completed batches, by head, with each head's share.

| Expense | Amount | Share % |
|---|---|---|
| Labour | ₹10,000.00 | 45.87 |
| Electricity / power | ₹7,500.00 | 34.40 |
| Machine / maintenance | ₹2,500.00 | 11.47 |
| Processing charges | ₹1,500.00 | 6.88 |
| Packaging / packing | ₹300.00 | 1.38 |
| **Total** | **₹21,800.00** | |

How to read it: divide by the kg milled to get expense per quintal, and watch it month to month. Electricity rising faster than production usually means idle running or a worn machine.

## 5.6 Batch-wise costing

One row per batch: what came out, what it cost, and the cost per unit of its main product.

| Batch | Date | Type | Outputs | Material cost | Expenses | Total cost | Main product | Its cost / unit |
|---|---|---|---|---|---|---|---|---|
| PRD-2026-0001 | 02 Dec 2026 | Production / processing | Rice - loose 6700, Broken 1000, Bran 800, Husk 1300 | ₹2,20,000.00 | ₹12,000.00 | ₹2,32,000.00 | Rice - loose | ₹28.61 |
| PRD-2026-0002 | 03 Dec 2026 | Packing | Rice - 50 kg bag 1000 | ₹28,850.00 | ₹300.00 | ₹29,150.00 | Rice - 50 kg bag | ₹29.15 |
| PRD-2026-0003 | 04 Dec 2026 | Production / processing | Clean Tur Dal 3900, Broken Dal 500, Churi 400, Dal Waste 150 | ₹4,52,000.00 | ₹9,500.00 | ₹4,61,500.00 | Clean Tur Dal | ₹106.79 |
| **Total** | | | | **₹7,00,850.00** | **₹21,800.00** | **₹7,22,650.00** | | |

(The app shows the cost per unit with four decimals, for example 28.6119.)

How to read it: the last column is the figure to compare with your selling price. If rice costs ₹28.61 per kg loose and ₹29.15 packed, selling below about ₹30 per kg loses money once you add delivery.

## 5.7 Yield & wastage

One row per batch with input, output, loss and recorded wastage.

| Batch | Date | Unit | Input | Output | Loss | Recorded wastage | Yield % | Loss % |
|---|---|---|---|---|---|---|---|---|
| PRD-2026-0001 | 02 Dec 2026 | kg | 10,000 | 9,800 | 200 | 50 | 98.00 | 2.00 |
| PRD-2026-0002 | 03 Dec 2026 | kg | 1,000 | 1,000 | 0 | 0 | 100.00 | 0.00 |
| PRD-2026-0003 | 04 Dec 2026 | kg | 5,000 | 4,950 | 50 | 0 | 99.00 | 1.00 |
| **Total** | | | **16,000** | **15,750** | **250** | **50** | **98.44** | **1.56** |

How to read it: **Loss** is everything that did not come out as a product. **Recorded wastage** is the part you weighed. A large gap between them means unexplained loss – check moisture, weighbridge and theft. For per-product yield (rice 67%, broken 10% …) open the batch itself.

## 5.8 Product-wise profit / loss

Sales of each product in the period, the cost of what was sold (purchase cost for traded goods, production cost for goods you made) and the gross profit. Filter by **Product type** to see only finished goods or only by-products.

| Product | Type | Quantity sold | Unit | Sales (before GST) | Cost of goods sold | Gross profit | Margin % | Sales with unknown cost |
|---|---|---|---|---|---|---|---|---|
| Broken Rice (Khanda) | By-product | 500 | kg | ₹11,500.00 | ₹11,000.00 | ₹500.00 | 4.35 | ₹0.00 |
| Clean Tur Dal | Finished good | 1,000 | kg | ₹1,35,000.00 | ₹1,06,790.00 | ₹28,210.00 | 20.90 | ₹0.00 |
| Husk (Bhusa) | By-product | 1,300 | kg | ₹4,160.00 | ₹3,900.00 | ₹260.00 | 6.25 | ₹0.00 |
| Rice - 50 kg bag | Finished good | 500 | kg | ₹20,000.00 | ₹14,575.00 | ₹5,425.00 | 27.13 | ₹0.00 |
| **Total** | | | | **₹1,70,660.00** | **₹1,36,265.00** | **₹34,395.00** | **20.15** | **₹0.00** |

How to read it: **Sales with unknown cost** are old invoices made before stock lots were tracked; they are left out of the profit. Gross profit here is before freight, brokerage and loading on each sale – the sale page shows the full truck-wise profit.

## 5.9 Raw material vs finished goods

One row per month: raw material used and its cost, packaging, expenses, and what was made.

| Month | Raw material used | Raw material cost | Packaging cost | Expenses | Main products made | Main products cost | By-products made | By-products cost | Yield % |
|---|---|---|---|---|---|---|---|---|---|
| Dec 2026 | 16,000 | ₹7,00,610.00 | ₹240.00 | ₹21,800.00 | 11,600 | ₹6,37,350.00 | 4,150 | ₹85,300.00 | 98.44 |

How to read it: money in (raw material + packaging + expenses = ₹7,22,650) equals money out (main products + by-products = ₹7,22,650). The split between main and by-products shows how much cost your by-products carry.

## 5.10 Reading totals when you also pack

In the samples above, the packed rice is counted twice in the totals: the 1,000 kg of *Rice - loose* is an output of the milling batch, and then again an input (raw material used ₹28,610) and an output (main product made 1,000 kg) of the packing batch. Real paddy and raw dal milled were 15,000 kg, not 16,000 kg.

For true milling figures, read the milling batch rows in **Daily production**, **Batch-wise costing** and **Yield & wastage**, and ignore the rows whose Type is *Packing*.

## 5.11 Stock reports (finished goods, by-products, raw material)

The three stock tabs open **Reports → Stock** with the **Product type** filter set. The Stock report has the columns **Opening stock**, **Purchased**, **Produced**, **Sold**, **Used in production**, **Closing balance**, **Avg cost** and **Stock value**. It has its own **Download PDF** and **Download Excel** buttons.

Stock on 7 December 2026 in the example (all values at cost):

| Product | Purchased | Produced | Sold | Used in production | Closing balance | Avg cost | Stock value |
|---|---|---|---|---|---|---|---|
| Paddy (Dhaan) (50 kg bag) | 200 | 0 | 0 | 200 | 0 | ₹22.00 | ₹0.00 |
| Rice - loose | 0 | 6,700 | 0 | 1,000 | 5,700 kg | ₹28.61 | ₹1,63,077.00 |
| Rice - 50 kg bag (50 kg bag) | 0 | 20 | 10 | 0 | 10 bags | ₹29.15 | ₹14,575.00 |
| Broken Rice (Khanda) (50 kg bag) | 0 | 20 | 10 | 0 | 10 bags | ₹22.00 | ₹11,000.00 |
| Rice Bran (Chokar) (50 kg bag) | 0 | 16 | 0 | 0 | 16 bags | ₹18.00 | ₹14,400.00 |
| Husk (Bhusa) (50 kg bag) | 0 | 26 | 26 | 0 | 0 | ₹3.00 | ₹0.00 |
| Empty PP bag 50 kg | 500 | 0 | 0 | 20 | 480 pcs | ₹12.00 | ₹5,760.00 |
| Raw Tur Dal (50 kg bag) | 100 | 0 | 0 | 100 | 0 | ₹90.40 | ₹0.00 |
| Clean Tur Dal (50 kg bag) | 0 | 78 | 20 | 0 | 58 bags | ₹106.79 | ₹3,09,691.00 |
| Broken Dal (50 kg bag) | 0 | 10 | 0 | 0 | 10 bags | ₹70.00 | ₹35,000.00 |
| Churi (50 kg bag) | 0 | 8 | 0 | 0 | 8 bags | ₹25.00 | ₹10,000.00 |
| Dal Waste (50 kg bag) | 0 | 3 | 0 | 0 | 3 bags | ₹0.00 | ₹0.00 |
| **Total stock value** | | | | | | | **₹5,63,503.00** |

Quantities are in packs (bags, pieces), except loose rice which is counted in kg.

# 6. Daily routine, mistakes, questions and glossary

## 6.1 Daily routine checklist

**Morning (supervisor)**

- Check that every paddy / raw dal truck received yesterday is entered in **Purchases** with its transport and hamali.
- Open **Reports → Stock**, product type *Raw material*, and confirm there is enough for today's run.
- Create today's batch from the recipe (**New batch → Start from a recipe → Fill in from recipe**) and **Save draft**.

**During the run**

- Manager presses **Start** when the material goes in (optional, but it shows the floor what is running).
- Note any stones / dust removed in **Recorded wastage** with a **Wastage note**.

**End of the run**

- Weigh every output. Edit the draft with the real weights. Check the pack size matches the bags filled.
- Enter the real expenses (labour, electricity reading, repairs).
- Check the three boxes on the batch page: total cost, yield %, loss %. Compare with your normal figures.
- Manager presses **Complete batch**.

**End of the day (manager / owner)**

- **Production reports → Daily production**: today's yield and cost.
- **Yield & wastage**: any batch with unusual loss?
- No batch left in **Draft** or **In progress** by mistake: on **Batches**, filter **Status**.

**End of the month**

- **Monthly production**, **Production expenses**, **Product-wise profit / loss** – download PDF for your file.

## 6.2 Common mistakes and how to fix them

| Problem / message | Why it happens | Fix |
|---|---|---|
| *"Paddy (Dhaan): only 10000 kg in stock, the batch needs 12000 kg."* | The batch uses more than is in stock (or in the chosen warehouse / lot). The app never lets stock go negative. Nothing is saved. | Enter the missing purchase bill first, or correct the input quantity, or choose **Any warehouse**. |
| *"Outputs (10000 kg) plus wastage (50 kg) are more than the input (10000 kg). Check the quantities, or tick "allow more output than input" (e.g. water added in processing)."* | Outputs plus recorded wastage add up to more than the input. Usually a typing or weighing mistake. | Re-check the weights. Tick **Allow more output than input** only when something really adds weight (for example water in parboiling). |
| *"Broken Rice (Khanda): 1010 kg is not a whole number of 30 kg packs. Change the quantity or the pack size."* | The output quantity does not fill the bags evenly. | Correct the quantity or the **Pack size**. |
| *"The fixed percentages add up to 101%; they must add up to 100%."* | Fixed % method with shares not totalling 100. | Correct the **Cost share %** of the outputs. |
| *"Enter the net realisable value per unit of …"* | NRV or sales-value method without a market value on an output. | Fill **Market value / NRV per rate unit** (use 0 for true waste). |
| *"Mark at least one output as the main product for the NRV method."* | Every output is marked by-product. | Set the rice / clean dal line to **Main product**. |
| *"… is not measured in the same unit category as the other outputs, so the cost cannot be shared by quantity."* | Physical method with an output counted in pieces or litres. | Use NRV, sales value or fixed %. |
| Cancel refused: *"Some output of this batch has already been sold or used in another batch…"* | Part of the output was sold or packed. | Cancel (or edit) those sales or the packing batch first, then cancel this batch. If those sales cannot be undone, leave the batch as it is. |
| *"A completed or cancelled batch cannot be edited."* | Completed batches are locked so stock and cost stay correct. | Cancel the batch (if its output is unsold) and enter a new, correct one. |
| Editing a raw-material purchase after a batch used it: *"… packs of this line are already sold (PRD-2026-0001); the quantity received cannot be less than that."* | The bill's quantity, product or pack size cannot go below what production already used. The message says "sold" but here it means "used by batch PRD-2026-0001". | Cancel the batch first if the bill really was wrong. |
| You corrected the **rate** or **transport** of a paddy bill after milling, but the batch cost did not change. | A batch keeps the cost of the lots *as they were when it was completed*. Sales are re-costed when a bill changes; production batches are not. | While the batch's outputs are still unsold, **Cancel batch** and enter it again: it will pick up the new cost. Otherwise the difference stays in that batch. |
| Rice cost per kg looks far too low and by-products far too high. | The batch used **Physical quantity**. | Use NRV for milling. Change it on drafts; for completed unsold batches, cancel and redo. |

## 6.3 Frequently asked questions

**Do I have to use recipes?**
No. A recipe only fills in the lines for you. You can type every batch by hand.

**Do I have to press Start?**
No. **Complete batch** works from Draft too. Start just shows others that the run is going on.

**Why does a draft say "estimate"?**
Until you complete, the app works out the material cost from the lots it *would* use today (oldest first). If someone sells some of that paddy first, the final figure may differ.

**Can two people use the same paddy at the same time?**
No. When a batch is completed or a sale is saved, the app locks the stock for a moment. Whoever is second gets the "only … in stock" message.

**Can I enter the input in quintals or bags?**
Yes. Choose **Unit** qtl (100 qtl = 10,000 kg) or bag with **Pack size** 50 (200 bags = 10,000 kg).

**Which lot does the batch use?**
The oldest first (FIFO), unless you choose a lot in **Lot (empty = oldest first)**. If the batch has a **Warehouse**, only lots in that warehouse are used.

**Why does my rice cost more per kg than paddy?**
Because 10,000 kg of paddy gives only 6,700 kg of rice, the rest is lower-value by-products and loss, and you add milling expenses. The good output carries the whole cost.

**What GST is included in production cost?**
None. Input GST on purchases is claimable, so cost is always before GST. GST on your sales is added on the invoice as usual.

**Does production appear in my purchase register or supplier balances?**
No. Output lots are filed under a hidden internal supplier *Own production*. They never appear in Purchases, supplier ledgers or payables. On a sale, the lot will show "Own production" as its source.

**Can I mill bought rice again (re-polishing) or pack bought rice?**
Yes. Any product in stock can be an input. Its cost is its landed purchase cost.

**What happens to by-products I do not sell?**
They stay in stock at their cost. They are counted in **By-product stock** and in your stock value.

**Can I see production on my phone?**
Yes. The screens work on mobile; tables turn into cards.

## 6.4 Glossary (Hindi – English)

Hindi words are written in Roman letters.

| Hindi / local word | English | In the app |
|---|---|---|
| Dhaan | Paddy | Raw material |
| Chawal | Rice | Finished good |
| Khanda / tukda | Broken rice | By-product |
| Kanki / kinki | Small broken rice (brewers' rice) | By-product |
| Chokar / kunda | Rice bran | By-product |
| Bhusa / bhusi / chhilka | Husk | By-product |
| Dal | Split pulse (clean dal) | Finished good |
| Kachi dal / sabut | Raw (unprocessed) pulse | Raw material |
| Dal ka tukda / dal khanda | Broken dal | By-product |
| Churi | Pulse husk and powder, sold as cattle feed | By-product |
| Kachra / mitti-kankar | Waste, dust, stones | Waste (NRV ₹0) or Recorded wastage |
| Chhijat / ghata / ghatti | Processing loss, shortage | Processing loss |
| Utaar / out-turn | Yield | Yield % |
| Bori / katta | Bag / PP bag | Bag (pack unit); empty bag = Packaging material |
| Silai | Stitching of bags | Packing expense |
| Quintal / kuntal | 100 kg | Unit "qtl" |
| Godown | Warehouse | Warehouse |
| Hamali / mazdoori | Labour (loading, unloading) | Labour / hamali; expense head Labour |
| Bijli | Electricity | Expense head Electricity / power |
| Bhada / gaadi bhada | Freight, transport | Transport / freight; expense head Transport |
| Lagat | Cost | Cost, landed cost |
| Munafa | Profit | Profit |
| Maal | Goods, stock | Stock lot |

**English terms used in the app**

| Term | Meaning |
|---|---|
| Batch | One production run, numbered PRD-year-0001 |
| Lot | One parcel of stock with its own cost (a purchase line or a batch output) |
| FIFO | First in, first out: the oldest stock is used first |
| Landed cost | Bill rate plus your transport, hamali and other costs on that purchase, without GST |
| NRV | Net realisable value: what a by-product will fetch, less any cost to sell it |
| Rate unit | The unit the price is per (kg) |
| Pack unit / pack size | What you count (bag) and how many rate units are in it (50 kg) |
| Yield % | Output ÷ input × 100 |
| Loss % | (Input − total output) ÷ input × 100 |
