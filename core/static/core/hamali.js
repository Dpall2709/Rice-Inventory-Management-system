/*
 * Automatic hamali - the same rule as core/services/hamali.py:
 *
 *   amount = measure x rate x times
 *   measure: qty (rate units) | packs | qty / 100 (quintal) | qty / 1000 (ton)
 *
 * Rate 0 = the amount is typed by hand; so is an amount typed over the
 * worked-out one ("manual", kept as typed). The server works the amount
 * out again on save; this copy only keeps the totals on screen live.
 */
(function () {
  "use strict";

  var DIVISOR = { qty: 1, quintal: 100, ton: 1000 };

  function amount(basis, rate, times, qty, packs) {
    rate = Number(rate) || 0;
    times = parseInt(times, 10) || 1;
    if (rate <= 0) return 0;
    var measure = basis === "pack" ? (Number(packs) || 0) : (Number(qty) || 0) / (DIVISOR[basis] || 1);
    return Math.round(measure * rate * times * 100) / 100;
  }

  /*
   * Read the rule fields ([data-hamali="basis|rate|times|manual"]) inside
   * `scope`, and when a rate is set fill `target` (the amount input) with
   * the worked-out figure. The amount stays editable: typing over it ticks
   * "manual" and the typed figure is kept (the server keeps it too);
   * unticking "manual" works it out again. Returns the amount in force.
   */
  function sync(scope, target, qty, packs) {
    var rateEl = scope.querySelector('[data-hamali="rate"]');
    if (!rateEl || !target) return target ? Number(target.value) || 0 : 0;
    var basisEl = scope.querySelector('[data-hamali="basis"]');
    var timesEl = scope.querySelector('[data-hamali="times"]');
    var manualEl = scope.querySelector('[data-hamali="manual"]');
    var manualField = manualEl ? (manualEl.closest(".field") || manualEl.parentNode) : null;
    var rate = Number(rateEl.value) || 0;
    var hint = scope.querySelector("[data-hamali-hint]");

    if (!target.dataset.hamaliWatch) {
      target.dataset.hamaliWatch = "1";
      // Typing over a worked-out amount = "keep my figure".
      target.addEventListener("input", function () {
        var liveRate = Number(rateEl.value) || 0;
        if (liveRate > 0 && manualEl) manualEl.checked = true;
      });
    }

    if (manualField) manualField.style.display = rate > 0 ? "" : "none";
    target.readOnly = false;
    if (rate > 0 && !(manualEl && manualEl.checked)) {
      var value = amount(basisEl ? basisEl.value : "qty", rate, timesEl ? timesEl.value : 1, qty, packs);
      target.value = value.toFixed(2);
      target.classList.add("is-auto");
      if (hint) hint.hidden = false;
      return value;
    }
    target.classList.remove("is-auto");
    if (hint) hint.hidden = rate <= 0;
    if (rate <= 0 && manualEl) manualEl.checked = false;
    return Number(target.value) || 0;
  }

  window.LekhaHamali = { amount: amount, sync: sync };
})();
