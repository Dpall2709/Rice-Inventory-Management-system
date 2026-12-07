/* ==========================================================================
   Sale invoice entry - live totals.

   Mirrors core/services/sale_service.py:

       line taxable   = qty x pack size x rate
       line GST       = taxable x GST% (0 when the invoice has no GST)
       CGST/SGST or IGST from the chosen tax type (or as typed by hand)
       freight        = quantity x rate (per ton / bag / quintal); a typed
                        total follows the quantity it was typed for (on an
                        edit, fewer bags = proportionally less freight),
                        else what was paid to the transporter
       buyer's share  = by the freight arrangement (A-F, see freight_figures)
       invoice total  = goods + GST + freight on the invoice, rounded when round-off is on
       commission     = per pack / per unit / per quintal / per ton / % of taxable
       CD             = % of goods / fixed rupees / rupees per ton

   The server recalculates everything on save, and checks the stock - this is
   only so the person typing sees the invoice add up as they go.
   ========================================================================== */

(function () {
  "use strict";

  var form = document.getElementById("saleForm");
  if (!form) return;

  var data = JSON.parse(document.getElementById("sale-data").textContent || "{}");
  var text = JSON.parse(document.getElementById("sale-i18n").textContent || "{}");

  var rowsBody = document.getElementById("itemRows");
  var template = document.getElementById("emptyLine");
  var totalForms = form.querySelector('input[name$="-TOTAL_FORMS"]');
  var prefix = totalForms.name.replace("-TOTAL_FORMS", "");

  var taxSelect = form.querySelector("[data-tax-type]");
  var customerSelect = form.querySelector("[data-customer]");
  var brokerSelect = form.querySelector("[data-broker]");
  var commissionType = form.querySelector("[data-commission-type]");
  var commissionRate = form.querySelector("[data-commission-rate]");

  function money(n) {
    return (Math.round((Number(n) || 0) * 100) / 100).toFixed(2);
  }

  // Quantities keep up to 3 decimals, without trailing zeros: 12.345, 50.
  function qty(n) {
    return String(Math.round((Number(n) || 0) * 1000) / 1000);
  }

  function inr(n) {
    return window.formatINR ? window.formatINR(n) : money(n);
  }

  function num(el) {
    return parseFloat((el && el.value) || 0) || 0;
  }

  function setAll(selector, value) {
    form.querySelectorAll(selector).forEach(function (el) { el.textContent = value; });
  }

  function setText(scope, selector, value) {
    var el = scope.querySelector(selector);
    if (el) el.textContent = value;
  }

  // Manual GST typed from the bill replaces the calculated figure, only for
  // the heads this invoice has. The calculated figure is shown beside it.
  function manualGst(taxType, cgst, sgst, igst) {
    var calculated = { cgst: cgst, sgst: sgst, igst: igst };
    var result = { cgst: cgst, sgst: sgst, igst: igst };
    ["cgst", "sgst", "igst"].forEach(function (head) {
      var applies = taxType === "cgst_sgst" ? head !== "igst" : (taxType === "igst" && head === "igst");
      form.querySelectorAll('[data-manual-gst-field="' + head + '"]').forEach(function (el) {
        el.style.display = applies ? "" : "none";
      });
      setAll('[data-calculated-gst="' + head + '"]', money(calculated[head]));
      var input = form.querySelector('[data-manual-gst="' + head + '"]');
      if (applies && input && input.value !== "") result[head] = num(input);
    });
    return result;
  }

  /* ---------------------------------------------------------- per line */

  function lineInfo(row) {
    var product = row.querySelector("[data-product]");
    var weight = row.querySelector('[data-cell="bag_weight"]');
    return {
      productId: product ? product.value : "",
      product: product && data.products ? data.products[product.value] : null,
      weight: weight ? qty(weight.value) : "0",
    };
  }

  // Lots of one product that still have stock, oldest first.
  function lotsOf(productId, weight) {
    var result = [];
    Object.keys(data.lots || {}).forEach(function (id) {
      var lot = data.lots[id];
      if (String(lot.product) !== String(productId)) return;
      if (weight && String(lot.bag_weight) !== String(weight)) return;
      result.push(Object.assign({ id: id }, lot));
    });
    return result;
  }

  // Only lots of the chosen product and bag size make sense for a line.
  function refreshLots(row) {
    var select = row.querySelector("[data-lot]");
    if (!select) return;

    var info = lineInfo(row);
    var current = select.value;

    Array.prototype.forEach.call(select.options, function (opt) {
      if (!opt.value) return;
      var lot = data.lots && data.lots[opt.value];
      var fits = lot && String(lot.product) === info.productId && String(lot.bag_weight) === info.weight;
      if (lot) opt.textContent = lot.label;
      // Keep the saved lot visible on edit even if it no longer has stock.
      opt.hidden = !fits && opt.value !== current;
      opt.disabled = !lot && opt.value !== current;
    });

    if (current) {
      var chosen = data.lots && data.lots[current];
      if (chosen && (String(chosen.product) !== info.productId || String(chosen.bag_weight) !== info.weight)) {
        select.value = "";
      }
    }

    // Say which mill "oldest first" will take from, so the choice is visible.
    var auto = select.querySelector('option[value=""]');
    if (auto) {
      var fitting = info.productId ? lotsOf(info.productId, info.weight) : [];
      if (!auto.dataset.base) auto.dataset.base = auto.textContent;
      if (!info.productId) {
        auto.textContent = auto.dataset.base;
      } else if (fitting.length) {
        var first = fitting[0];
        auto.textContent = auto.dataset.base + " → " + first.mill + " · " + first.date +
          (fitting.length > 1 ? " (+" + (fitting.length - 1) + ")" : "");
      } else {
        auto.textContent = text.noLot || "No stock of this bag size";
      }
    }
  }

  function onProductChange(row) {
    var info = lineInfo(row);

    // The bag size must be one you actually have: if this product has no
    // stock in the size typed, switch to the size of its oldest lot.
    if (info.productId) {
      var weightInput = row.querySelector('[data-cell="bag_weight"]');
      var sameSize = lotsOf(info.productId, info.weight);
      var any = lotsOf(info.productId);
      if (weightInput && !sameSize.length && any.length) {
        weightInput.value = any[0].bag_weight;
        info = lineInfo(row);
      } else if (weightInput && !any.length && !weightInput.dataset.touched && info.product && info.product.pack_size) {
        weightInput.value = qty(info.product.pack_size);
        info = lineInfo(row);
      }
    }
    var unitHint = row.querySelector('[data-cell="unit_hint"]');
    if (unitHint) {
      var p = info.product;
      unitHint.textContent = !p ? "" : (p.unit === p.rate_unit
        ? p.unit
        : p.unit + " · " + qty(p.pack_size) + " " + p.rate_unit + "/" + p.unit + " · ₹/" + p.rate_unit);
    }
    var gst = row.querySelector('[data-cell="gst"]');
    if (info.product && gst && !gst.dataset.touched) {
      gst.value = info.product.gst;
    }
    refreshLots(row);
    recalculate();
  }

  /* ---------------------------------------------------------- totals */

  function recalculate() {
    var taxType = taxSelect ? taxSelect.value : "cgst_sgst";

    var bags = 0, kg = 0, taxable = 0, gstTotal = 0, cost = 0;
    var askedPerStock = {};

    rowsBody.querySelectorAll("[data-line]").forEach(function (row) {
      var del = row.querySelector('input[type="checkbox"][name$="-DELETE"]');
      if (del && del.checked) {
        row.style.display = "none";
        return;
      }

      var info = lineInfo(row);
      var weight = num(row.querySelector('[data-cell="bag_weight"]'));
      var count = num(row.querySelector('[data-cell="bag_count"]'));
      var rate = num(row.querySelector('[data-cell="rate"]'));
      var gstPct = taxType === "none" ? 0 : num(row.querySelector('[data-cell="gst"]'));

      var lineKg = weight * count;
      var lineTaxable = Math.round(lineKg * rate * 100) / 100;
      var lineGst = Math.round(lineTaxable * gstPct) / 100;

      bags += count;
      kg += lineKg;
      taxable += lineTaxable;
      gstTotal += lineGst;

      setText(row, '[data-cell="kg"]', lineKg ? qty(lineKg) : "0");
      setText(row, '[data-cell="taxable"]', inr(lineTaxable));
      setText(row, '[data-cell="line_total"]', inr(lineTaxable + lineGst));

      // Stock left for this rice and bag size, minus what earlier lines ask for.
      var stockCell = row.querySelector('[data-cell="stock"]');
      var hint = row.querySelector('[data-cell="hint"]');
      if (info.product) {
        var key = info.productId + ":" + info.weight;
        var unit = info.product.unit || "";
        var inStock = (info.product.stock && info.product.stock[info.weight]) || 0;
        var usedBefore = askedPerStock[key] || 0;
        askedPerStock[key] = usedBefore + count;
        var left = inStock - usedBefore;

        if (stockCell) {
          var otherSizes = Object.keys(info.product.stock || {})
            .filter(function (w) { return w !== info.weight && info.product.stock[w] > 0; })
            .map(function (w) { return qty(info.product.stock[w]) + " × " + w; });
          stockCell.textContent = left > 0
            ? qty(left) + " " + unit + " " + (text.bags || "left")
            : (text.noStock || "none") + (otherSizes.length ? " (" + (text.inOther || "have") + " " + otherSizes.join(", ") + ")" : "");
          stockCell.classList.toggle("is-short", count > left);
          stockCell.title = count > left ? (text.notEnough || "") : "";
        }
        if (hint) {
          hint.textContent = info.product.cost_per_kg
            ? (text.suggested || "Your cost") + " ₹" + money(info.product.cost_per_kg) + "/" + (info.product.rate_unit || "") + " · " +
              (text.sellAt || "sell at least") + " ₹" + money(info.product.suggested_per_kg)
            : "";
        }
        cost += lineKg * (info.product.cost_per_kg || 0);
      } else {
        if (stockCell) { stockCell.textContent = "—"; stockCell.classList.remove("is-short"); }
        if (hint) hint.textContent = "";
      }
    });

    var cgst = 0, sgst = 0, igst = 0;
    if (taxType === "cgst_sgst") {
      cgst = Math.round(gstTotal / 2 * 100) / 100;
      sgst = gstTotal - cgst;
    } else if (taxType === "igst") {
      igst = gstTotal;
    }
    var taxes = manualGst(taxType, cgst, sgst, igst);
    cgst = taxes.cgst; sgst = taxes.sgst; igst = taxes.igst;

    // Freight - mirrors freight_figures() / normalize_freight() in sale_service.py.
    var weighbridgeKg = num(form.querySelector("[data-loading-weight]"));
    var dispatchedKg = weighbridgeKg || kg;
    var ton = dispatchedKg / 1000;
    var paidByUs = num(form.querySelector('[data-transport="dealer"]'));
    var paidByParty = num(form.querySelector('[data-transport="customer"]'));
    var basisSel = form.querySelector('[data-transport="basis"]');
    var basis = basisSel ? basisSel.value || "ton" : "ton";
    var divisor = basis === "bag" ? 1 : (basis === "quintal" ? 100 : 1000);
    // Measured in the bill's own units: packs for a per-bag rate, else kg.
    var freightBase = basis === "bag" ? bags : dispatchedKg;
    var measure = freightBase / divisor;
    var amountInput = form.querySelector('[data-transport="amount"]');
    var rateInput = form.querySelector('[data-transport="rate"]');
    var baseInput = form.querySelector('[data-transport="basis-qty"]');
    var typedFreight = num(amountInput);
    // A typed total follows the quantity: on an edit, when the bags or the
    // weight change, the total is re-worked in proportion and the quantity
    // it now stands for is remembered (the server does the same).
    if (typedFreight > 0 && baseInput) {
      var agreedFor = parseFloat(baseInput.value) || 0;
      if (data.editing && agreedFor > 0 && freightBase > 0 && Math.abs(agreedFor - freightBase) > 0.0005 && !amountInput.dataset.typing) {
        typedFreight = Math.round(typedFreight * freightBase / agreedFor * 100) / 100;
        amountInput.value = typedFreight.toFixed(2);
      }
      if (freightBase > 0) baseInput.value = String(Math.round(freightBase * 1000) / 1000);
    } else if (baseInput) {
      baseInput.value = "";
    }
    var rateFreight = Math.round(measure * num(rateInput) * 100) / 100;
    var freight = typedFreight || rateFreight || (paidByUs + paidByParty);
    var rateInForce = typedFreight && measure ? typedFreight / measure : num(rateInput);
    var freightBy = form.querySelector("[data-freight-by]");
    freightBy = freightBy ? freightBy.value : "us";

    var share = 0;
    var recoverBox = form.querySelector("[data-advance-recover]");
    if (freightBy === "customer" || freightBy === "bill") share = freight;
    else if (freightBy === "shared") share = Math.min(num(form.querySelector('[data-transport="share"]')), freight);
    else if (freightBy === "advance") share = (recoverBox && !recoverBox.checked) ? Math.max(freight - paidByUs, 0) : freight;
    var inBooks = freightBy !== "separate" && freightBy !== "supplier";
    // F: the buyer pays the driver what is left after our advance.
    var payableByBuyer = freightBy === "advance" ? Math.max(freight - paidByUs, 0) : share;
    var freightOutstanding = freightBy === "advance" ? Math.max(payableByBuyer - paidByParty, 0) : 0;
    if (!inBooks) share = 0;
    var freightOnInvoice = (freightBy === "customer" || freightBy === "shared") ? share : 0;
    var freightAdj = inBooks ? share - paidByParty : 0;
    var freightCost = inBooks ? freight - share : 0;

    // Hamali - mirrors core/services/hamali.py. With a rate, the loading
    // charge is quantity x rate x times; billed = also added to the invoice.
    var loadingInput = form.querySelector("[data-loading]");
    var loading = window.LekhaHamali
      ? window.LekhaHamali.sync(form, loadingInput, dispatchedKg, bags)
      : num(loadingInput);
    var billedBox = form.querySelector('[data-hamali="billed"]');
    var hamaliOnInvoice = (billedBox && billedBox.checked) ? Math.round(loading * 100) / 100 : 0;

    var goodsBeforeRound = taxable + cgst + sgst + igst;
    var beforeRound = goodsBeforeRound + freightOnInvoice + hamaliOnInvoice;
    var roundBox = form.querySelector("[data-round-off]");
    var total = (!roundBox || roundBox.checked) ? Math.round(beforeRound) : Math.round(beforeRound * 100) / 100;
    var goodsTotal = total - freightOnInvoice - hamaliOnInvoice;
    var advance = num(form.querySelector("[data-advance]"));

    setAll('[data-total="bags"]', qty(bags));
    setAll('[data-total="kg"]', qty(kg));
    setAll('[data-total="taxable"]', inr(taxable));
    setAll('[data-total="lines"]', inr(goodsBeforeRound));

    setAll('[data-sum="bags"]', qty(bags));
    setAll('[data-sum="kg"]', qty(kg));
    setAll('[data-sum="taxable"]', inr(taxable));
    setAll('[data-sum="cgst"]', inr(cgst));
    setAll('[data-sum="sgst"]', inr(sgst));
    setAll('[data-sum="igst"]', inr(igst));
    setAll('[data-sum="freight_invoice"]', inr(freightOnInvoice));
    setAll('[data-sum="hamali_invoice"]', inr(hamaliOnInvoice));
    form.querySelectorAll("[data-show-hamali-invoice]").forEach(function (el) { el.style.display = hamaliOnInvoice ? "" : "none"; });
    setAll('[data-sum="freight_bill"]', inr(freightBy === "bill" ? share : 0));
    setAll('[data-sum="round"]', money(total - beforeRound));
    setAll('[data-sum="total"]', inr(total));
    setAll('[data-sum="advance"]', inr(advance));

    form.querySelectorAll("[data-tax-label]").forEach(function (el) {
      var which = el.getAttribute("data-tax-label");
      var show = (which === "igst" && taxType === "igst") ||
                 (which !== "igst" && taxType === "cgst_sgst");
      el.style.display = show ? "" : "none";
    });
    form.querySelectorAll("[data-show-freight-invoice]").forEach(function (el) { el.style.display = freightOnInvoice ? "" : "none"; });
    form.querySelectorAll("[data-show-transport-bill]").forEach(function (el) { el.style.display = freightBy === "bill" && share ? "" : "none"; });

    setAll('[data-sum="ton"]', ton.toFixed(3));
    setAll('[data-sum="freight"]', inr(freight));
    setAll('[data-sum="freight_rate"]', String(Math.round(rateInForce * 1000) / 1000));
    setAll('[data-sum="freight_unit"]', (text.units && text.units[basis]) || basis);
    form.querySelectorAll("[data-show-freight-rate]").forEach(function (el) { el.style.display = rateInForce ? "" : "none"; });
    form.querySelectorAll("[data-freight-implied]").forEach(function (el) { el.hidden = !typedFreight; });
    setAll('[data-sum="freight_share"]', inr(share));
    setAll('[data-sum="freight_cost_box"]', inr(freightCost));
    setAll('[data-sum="freight_due"]', inr(Math.max(freight - paidByUs - paidByParty, 0)));

    // Only the boxes that matter for this arrangement are shown.
    var shareBox = form.querySelector('[data-freight-field="freight_customer_share"]');
    if (shareBox) shareBox.style.display = freightBy === "shared" ? "" : "none";
    var recoverField = form.querySelector('[data-freight-field="freight_advance_recover"]');
    if (recoverField) recoverField.style.display = freightBy === "advance" ? "" : "none";
    setAll('[data-sum="freight_payable_buyer"]', inr(payableByBuyer));
    setAll('[data-sum="freight_outstanding"]', inr(freightOutstanding));
    setAll('[data-sum="freight_paid_us"]', inr(paidByUs));
    form.querySelectorAll("[data-show-advance]").forEach(function (el) { el.style.display = freightBy === "advance" ? "" : "none"; });
    var explain = form.querySelector("[data-freight-explain]");
    if (explain && text.freight) explain.textContent = text.freight[freightBy] || "";

    // Broker commission (on the dispatched weight here; settled on the received weight).
    var commission = 0;
    var hasBroker = brokerSelect && brokerSelect.value;
    if (hasBroker) {
      var rate = num(commissionRate);
      var type = commissionType ? commissionType.value : "per_bag";
      if (type === "per_kg") commission = rate * kg;
      else if (type === "per_bag") commission = rate * bags;
      else if (type === "per_quintal") commission = rate * kg / 100;
      else if (type === "per_ton") commission = rate * kg / 1000;
      else if (type === "percent") commission = taxable * rate / 100;
    }
    form.querySelectorAll("[data-broker-only]").forEach(function (el) {
      el.style.display = hasBroker ? "" : "none";
    });
    setAll('[data-sum="commission"]', inr(commission));

    // What the party will actually pay, and your profit on the truck.
    var cdRate = num(form.querySelector("[data-cd]"));
    var cdTypeEl = form.querySelector("[data-cd-type]");
    var cdType = cdTypeEl ? cdTypeEl.value : "percent";
    var cd;
    if (cdType === "fixed") cd = Math.min(cdRate, goodsTotal);
    else if (cdType === "per_ton") cd = Math.round(cdRate * ton * 100) / 100;
    else cd = Math.round(goodsTotal * cdRate) / 100;
    var brokerPaidBy = form.querySelector("[data-broker-paid-by]");
    var collectFrom = form.querySelector("[data-collect-from]");
    var brokerCollects = hasBroker && collectFrom && collectFrom.value === "broker";
    var partyPaysBroker = hasBroker && ((brokerPaidBy && brokerPaidBy.value === "customer") || brokerCollects);
    var brokerageCut = partyPaysBroker ? commission : 0;
    var commissionUs = partyPaysBroker ? 0 : commission;
    var net = goodsTotal - cd - brokerageCut + freightAdj + hamaliOnInvoice;
    var income = taxable - cd - brokerageCut + hamaliOnInvoice;

    setAll('[data-sum="cd"]', inr(cd));
    setAll('[data-sum="brokerage_cut"]', inr(brokerageCut));
    setAll('[data-sum="freight_adj"]', (freightAdj < 0 ? "− " : "+ ") + inr(Math.abs(freightAdj)));
    setAll('[data-sum="net"]', inr(net));
    setAll('[data-sum="due"]', inr(Math.max(net - advance, 0)));
    form.querySelectorAll("[data-show-cd]").forEach(function (el) { el.style.display = cd ? "" : "none"; });
    form.querySelectorAll("[data-show-brokerage-cut]").forEach(function (el) { el.style.display = brokerageCut ? "" : "none"; });
    form.querySelectorAll("[data-show-freight-adj]").forEach(function (el) { el.style.display = freightAdj ? "" : "none"; });

    var profit = income - cost - loading - freightCost - commissionUs;
    setAll('[data-sum="income"]', inr(income));
    setAll('[data-sum="cost"]', inr(cost));
    setAll('[data-sum="loading"]', inr(loading));
    setAll('[data-sum="freight_cost"]', inr(freightCost));
    setAll('[data-sum="commission2"]', inr(commissionUs));
    setAll('[data-sum="profit"]', inr(profit));
    var profitLine = form.querySelector('[data-sum="profit"]');
    if (profitLine) profitLine.closest(".sell-line").classList.toggle("is-loss", profit < 0);
  }

  /* ---------------------------------------------------------- customer */

  function showCustomer(fillTax) {
    var card = form.querySelector("[data-buyer]");
    var customer = customerSelect && data.customers ? data.customers[customerSelect.value] : null;
    if (!card) return;

    if (!customer) {
      card.hidden = true;
      return;
    }

    card.hidden = false;
    setText(card, "[data-buyer-name]", customer.name);
    setText(card, "[data-buyer-address]", customer.address || "—");
    setText(card, "[data-buyer-gst]", customer.gst || "—");
    setText(card, "[data-buyer-state]", customer.state || "—");
    setText(card, "[data-buyer-shipping]", customer.shipping || customer.address || "—");

    var cdInput = form.querySelector("[data-cd]");
    var viaBroker = brokerSelect && brokerSelect.value;
    var cdIsPercent = !form.querySelector("[data-cd-type]") || form.querySelector("[data-cd-type]").value === "percent";
    if (fillTax && cdInput && !cdInput.dataset.touched && !viaBroker && cdIsPercent) {
      cdInput.value = customer.cd || 0;
    }

    // Same state -> CGST + SGST, other state -> IGST. Never undo "No GST".
    if (fillTax && taxSelect && taxSelect.value !== "none" && customer.tax_type) {
      taxSelect.value = customer.tax_type;
    }
  }

  // Print CD / brokerage below the invoice total: the broker's (or the
  // business) default, unless the user ticked or unticked the box.
  function fillPrintBoxes(broker) {
    var defaults = broker || data.print_defaults || {};
    [["cd", defaults.show_cd], ["brokerage", defaults.show_brokerage]].forEach(function (pair) {
      var box = form.querySelector('[data-show-on-invoice="' + pair[0] + '"]');
      if (box && !box.dataset.touched) box.checked = !!pair[1];
    });
  }

  function onBrokerChange(fill) {
    var broker = brokerSelect && data.brokers ? data.brokers[brokerSelect.value] : null;
    var collectFrom = form.querySelector("[data-collect-from]");
    var cdInput = form.querySelector("[data-cd]");
    var cdTypeSel = form.querySelector("[data-cd-type]");
    var cdFree = cdInput && !cdInput.dataset.touched && !(cdTypeSel && cdTypeSel.dataset.touched);
    if (fill) {
      if (broker) {
        // His usual deal: commission type + rate, CD type + rate.
        if (commissionType && !commissionType.dataset.touched) commissionType.value = broker.type;
        if (commissionRate && !commissionRate.dataset.touched) commissionRate.value = broker.rate;
        // A broker sale: he collects, cuts his brokerage and the CD.
        if (collectFrom) collectFrom.value = "broker";
        if (cdFree) {
          if (cdTypeSel) cdTypeSel.value = broker.cd_type || "percent";
          cdInput.value = broker.cd || 0;
        }
      } else {
        // Direct sale: the customer pays, no brokerage; CD only if the customer takes one.
        if (collectFrom) collectFrom.value = "customer";
        var customer = customerSelect && data.customers ? data.customers[customerSelect.value] : null;
        if (cdFree && (!cdTypeSel || cdTypeSel.value === "percent")) cdInput.value = customer ? (customer.cd || 0) : 0;
      }
      fillPrintBoxes(broker);
    }
    recalculate();
  }

  /* ---------------------------------------------------------- add/remove lines */

  function addLine() {
    var index = parseInt(totalForms.value, 10);
    var html = template.innerHTML.replace(/__prefix__/g, index);
    var tmp = document.createElement("tbody");
    tmp.innerHTML = html.trim();
    var row = tmp.firstElementChild;
    rowsBody.appendChild(row);
    totalForms.value = index + 1;
    refreshLots(row);
    recalculate();
    var first = row.querySelector("select, input");
    if (first) first.focus();
  }

  form.addEventListener("click", function (e) {
    if (e.target.closest("[data-add-line]")) {
      e.preventDefault();
      addLine();
      return;
    }
    var remove = e.target.closest("[data-remove-line]");
    if (remove) {
      e.preventDefault();
      var row = remove.closest("[data-line]");
      var del = row.querySelector('input[type="checkbox"][name$="-DELETE"]');
      var visible = rowsBody.querySelectorAll('[data-line]:not([style*="display: none"])').length;
      if (visible <= 1) {
        row.querySelectorAll("input:not([type=hidden]):not([type=checkbox]), select").forEach(function (el) {
          if (el.matches('[data-cell="bag_weight"]')) el.value = 1;
          else el.value = "";
        });
      } else if (del) {
        del.checked = true;
      }
      recalculate();
    }
  });

  form.addEventListener("input", function (e) {
    if (e.target.matches('[data-cell="gst"]') || e.target.matches('[data-cell="bag_weight"]') || e.target.matches("[data-cd]") || e.target.matches("[data-loading]") ||
        e.target.matches("[data-commission-rate]")) e.target.dataset.touched = "1";
    if (e.target.matches('[data-cell="bag_weight"]')) refreshLots(e.target.closest("[data-line]"));
    // Rate per unit is the source of truth: typing a rate drops a typed total.
    if (e.target.matches('[data-transport="rate"]')) {
      var amountBox = form.querySelector('[data-transport="amount"]');
      if (amountBox && amountBox.value) amountBox.value = "";
    }
    // A total typed now stands for the quantity on screen.
    if (e.target.matches('[data-transport="amount"]')) {
      e.target.dataset.typing = "1";
      recalculate();
      delete e.target.dataset.typing;
      return;
    }
    recalculate();
  });

  form.addEventListener("change", function (e) {
    var target = e.target;
    if (target.matches("[data-show-on-invoice]") || target.matches("[data-cd-type]") || target.matches("[data-commission-type]")) target.dataset.touched = "1";
    // A new rate basis: a typed total now stands for the quantity in the new unit.
    if (target.matches('[data-transport="basis"]')) {
      var agreed = form.querySelector('[data-transport="basis-qty"]');
      if (agreed) agreed.value = "";
    }
    if (target.matches("[data-product]")) onProductChange(target.closest("[data-line]"));
    else if (target === customerSelect) { showCustomer(true); recalculate(); }
    else if (target === brokerSelect) onBrokerChange(true);
    else recalculate();
  });

  // Rows coming back from a failed save (or an invoice being edited) keep
  // the GST already on them; a fresh row takes it from the product.
  rowsBody.querySelectorAll("[data-line]").forEach(function (row) {
    var gst = row.querySelector('[data-cell="gst"]');
    var product = row.querySelector("[data-product]");
    if (gst && product && product.value && gst.value !== "") gst.dataset.touched = "1";
    var size = row.querySelector('[data-cell="bag_weight"]');
    if (size && product && product.value) size.dataset.touched = "1";
    refreshLots(row);
    var unitHint = row.querySelector('[data-cell="unit_hint"]');
    var p = product && data.products ? data.products[product.value] : null;
    if (unitHint && p) {
      unitHint.textContent = p.unit === p.rate_unit ? p.unit
        : p.unit + " · " + qty(p.pack_size) + " " + p.rate_unit + "/" + p.unit + " · ₹/" + p.rate_unit;
    }
  });

  // A customer or product added from the pop-up: keep its details so the
  // buyer card, tax type, GST% and pack size fill in like any other.
  document.addEventListener("quick-created", function (e) {
    var d = e.detail;
    if (d.kind === "customer") {
      data.customers = data.customers || {};
      data.customers[d.id] = d.data;
    } else if (d.kind === "product") {
      data.products = data.products || {};
      data.products[d.id] = d.data;
    }
  });

  showCustomer(false);
  onBrokerChange(brokerSelect && brokerSelect.value && commissionRate && commissionRate.value === "");
  recalculate();
})();
