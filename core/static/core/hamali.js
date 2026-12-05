/*
 * Automatic hamali - the same rule as core/services/hamali.py:
 *
 *   amount = measure x rate x times
 *   measure: qty (rate units) | packs | qty / 100 (quintal) | qty / 1000 (ton)
 *
 * Rate 0 = the amount is typed by hand. The server works the amount out
 * again on save; this copy only keeps the totals on screen live.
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
   * Read the rule fields ([data-hamali="basis|rate|times"]) inside `scope`,
   * and when a rate is set fill `target` (the amount input) and lock it.
   * Returns the amount in force (worked out or typed).
   */
  function sync(scope, target, qty, packs) {
    var rateEl = scope.querySelector('[data-hamali="rate"]');
    if (!rateEl || !target) return target ? Number(target.value) || 0 : 0;
    var basisEl = scope.querySelector('[data-hamali="basis"]');
    var timesEl = scope.querySelector('[data-hamali="times"]');
    var rate = Number(rateEl.value) || 0;
    var hint = scope.querySelector("[data-hamali-hint]");
    if (rate > 0) {
      var value = amount(basisEl ? basisEl.value : "qty", rate, timesEl ? timesEl.value : 1, qty, packs);
      target.value = value.toFixed(2);
      target.readOnly = true;
      target.classList.add("is-auto");
      if (hint) hint.hidden = false;
      return value;
    }
    target.readOnly = false;
    target.classList.remove("is-auto");
    if (hint) hint.hidden = true;
    return Number(target.value) || 0;
  }

  window.LekhaHamali = { amount: amount, sync: sync };
})();
