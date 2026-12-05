/* ==========================================================================
   Lekha Management System - interface behaviour
   Plain JavaScript, no framework, no build step.

   Handles: light/dark theme, sidebar collapse, mobile drawer, user menu,
   toasts, confirm dialogs, instant table search, Indian money formatting,
   and the "saving..." state on submit buttons.
   ========================================================================== */

(function () {
  "use strict";

  var root = document.documentElement;
  var body = document.body;

  function on(selector, event, handler) {
    document.addEventListener(event, function (e) {
      var el = e.target.closest(selector);
      if (el) handler(e, el);
    });
  }

  function store(key, value) {
    try { localStorage.setItem(key, value); } catch (e) {}
  }

  function read(key) {
    try { return localStorage.getItem(key); } catch (e) { return null; }
  }

  /* ---------------------------------------------------------------- theme */

  function currentTheme() {
    var set = root.getAttribute("data-theme");
    if (set) return set;
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  function paintThemeButton() {
    var dark = currentTheme() === "dark";
    document.querySelectorAll("[data-toggle-theme]").forEach(function (btn) {
      btn.textContent = dark ? "☀️" : "🌙";
      // The template supplies the translated titles; English is the fallback.
      btn.title = dark
        ? (btn.getAttribute("data-title-light") || "Switch to light mode")
        : (btn.getAttribute("data-title-dark") || "Switch to dark mode");
    });
  }

  on("[data-toggle-theme]", "click", function () {
    var next = currentTheme() === "dark" ? "light" : "dark";
    root.setAttribute("data-theme", next);
    store("theme", next);
    paintThemeButton();
  });

  /* ------------------------------------------------------------ back button */

  // Back goes ONE LEVEL UP - to the parent page named in the breadcrumb
  // ("Dashboard › Purchases › Bill 245" -> "← Purchases") - never to some
  // page in your history. The template's back_url is the fallback.
  var backLink = document.querySelector("[data-back]");
  if (backLink) {
    var crumbs = document.querySelectorAll(".page-head .crumbs a");
    var parent = crumbs.length ? crumbs[crumbs.length - 1] : null;
    if (parent && parent.getAttribute("href")) {
      backLink.setAttribute("href", parent.getAttribute("href"));
      var label = backLink.querySelector(".back-label");
      if (label) label.textContent = parent.textContent.trim();
      backLink.title = parent.textContent.trim();
    }
  }

  // Alt + ArrowLeft goes up one level from the keyboard.
  document.addEventListener("keydown", function (e) {
    if (e.altKey && e.key === "ArrowLeft" && !e.target.matches("input, textarea, select") && backLink) {
      e.preventDefault();
      window.location.href = backLink.getAttribute("href");
    }
  });

  /* -------------------------------------------------------------- sidebar */

  if (read("sidebar") === "collapsed") body.classList.add("sidebar-collapsed");

  on("[data-toggle-sidebar]", "click", function () {
    body.classList.toggle("sidebar-collapsed");
    store("sidebar", body.classList.contains("sidebar-collapsed") ? "collapsed" : "open");
  });

  // Mobile drawer
  on("[data-toggle-nav]", "click", function () {
    body.classList.toggle("nav-open");
  });

  on("[data-close-nav]", "click", function () {
    body.classList.remove("nav-open");
  });

  /* ------------------------------------------------------------ user menu */

  var userMenu = document.getElementById("userMenu");

  on("[data-toggle-user-menu]", "click", function (e) {
    e.stopPropagation();
    if (userMenu) userMenu.hidden = !userMenu.hidden;
  });

  document.addEventListener("click", function (e) {
    if (!userMenu || userMenu.hidden) return;
    if (!e.target.closest(".user-menu-wrap")) userMenu.hidden = true;
  });

  document.addEventListener("keydown", function (e) {
    if (e.key !== "Escape") return;
    if (userMenu) userMenu.hidden = true;
    body.classList.remove("nav-open");
    closeConfirm();
  });

  /* --------------------------------------------------------------- toasts */

  on("[data-close-toast]", "click", function (e, btn) {
    btn.closest(".msg").remove();
  });

  // Success and info messages disappear on their own; errors and warnings stay
  // until the user dismisses them, because they usually need an action.
  document.querySelectorAll(".msg").forEach(function (msg) {
    if (msg.classList.contains("error") || msg.classList.contains("warning")) return;
    setTimeout(function () {
      msg.style.transition = "opacity 300ms, transform 300ms";
      msg.style.opacity = "0";
      msg.style.transform = "translateX(16px)";
      setTimeout(function () { msg.remove(); }, 300);
    }, 5000);
  });

  /* ------------------------------------------------------- confirm dialog */

  var modal = document.getElementById("confirmModal");
  var confirmTitle = document.getElementById("confirmTitle");
  var confirmText = document.getElementById("confirmText");
  var pending = null;

  function closeConfirm() {
    if (modal) modal.hidden = true;
    pending = null;
  }

  // Any element with data-confirm="message" asks first.
  on("[data-confirm]", "click", function (e, el) {
    if (!modal) return;
    e.preventDefault();
    pending = el;
    confirmTitle.textContent = el.getAttribute("data-confirm-title")
      || modal.getAttribute("data-default-title")
      || "Please confirm";
    confirmText.textContent = el.getAttribute("data-confirm");
    modal.hidden = false;
  });

  on("[data-confirm-cancel]", "click", closeConfirm);

  on("[data-confirm-ok]", "click", function () {
    if (!pending) return closeConfirm();
    var el = pending;
    pending = null;
    if (modal) modal.hidden = true;

    el.removeAttribute("data-confirm");

    if (el.tagName === "FORM") {
      el.submit();
      return;
    }

    if (el.form) {
      // form.submit() does not include the clicked button's name/value, so a
      // button like <button name="action" value="delete"> would lose its
      // instruction. Carry it across in a hidden field.
      if (el.name) {
        var hidden = document.createElement("input");
        hidden.type = "hidden";
        hidden.name = el.name;
        hidden.value = el.value || "";
        el.form.appendChild(hidden);
      }
      el.form.submit();
      return;
    }

    el.click();
  });

  /* -------------------------------------------------- instant table search */

  // <input data-filter="#tableId"> hides rows that do not match as you type.
  on("[data-filter]", "input", function (e, input) {
    var table = document.querySelector(input.getAttribute("data-filter"));
    if (!table) return;

    var needle = input.value.trim().toLowerCase();
    var shown = 0;

    table.querySelectorAll("tbody tr").forEach(function (row) {
      if (row.hasAttribute("data-empty-row")) return;
      var match = row.textContent.toLowerCase().indexOf(needle) !== -1;
      row.hidden = !match;
      if (match) shown++;
    });

    var counter = document.querySelector("[data-filter-count]");
    if (counter) counter.textContent = shown;
  });

  /* ------------------------------------------------------ money formatting */

  // Indian grouping: 12,34,567.89 - applied to any <span class="inr" data-value="...">
  function formatINR(value) {
    var number = Number(value || 0);
    if (isNaN(number)) return value;
    return number.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  window.formatINR = formatINR;

  function formatMoney(scope) {
    scope.querySelectorAll(".inr[data-value]").forEach(function (el) {
      el.textContent = "₹ " + formatINR(el.getAttribute("data-value"));
    });

    // The same, without the sign - for an advance, which is shown as "₹ X adv".
    scope.querySelectorAll(".inr-abs[data-value]").forEach(function (el) {
      el.textContent = formatINR(Math.abs(Number(el.getAttribute("data-value"))));
    });
  }

  formatMoney(document);

  /* --------------------------------------------------- submit button state */

  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (form.hasAttribute("data-no-loading")) return;

    var button = form.querySelector('button[type="submit"], input[type="submit"]');
    if (!button || button.classList.contains("is-loading")) return;

    // Let the browser's own required-field check win first.
    if (typeof form.checkValidity === "function" && !form.checkValidity()) return;

    button.classList.add("is-loading");
    button.disabled = true;

    // If the page does not navigate (validation error returned), release it.
    setTimeout(function () {
      button.classList.remove("is-loading");
      button.disabled = false;
    }, 8000);
  });

  /* ------------------------------------------------------------- shortcuts */

  document.addEventListener("keydown", function (e) {
    if (e.target.matches("input, textarea, select")) return;

    // "/" focuses the search box in the top bar (or, without one, the
    // first search box on the page).
    if (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey && !e.target.isContentEditable) {
      var search = document.querySelector('[data-global-search], [data-filter], input[name="q"]');
      if (search) {
        e.preventDefault();
        search.focus();
      }
    }
  });

  /* ------------------------------------- keep typed values across EN / हिं */

  // Switching language reloads the page so the server can draw it in the
  // other language. Without this, everything typed into a form was lost.
  // Just before switching we keep the forms' values in this tab, and put
  // them back after the reload - including extra item lines added by hand.
  // Passwords and files are never kept.
  var LANG_KEY = "formsBeforeLanguageSwitch";

  function keepable(field) {
    if (!field.name || field.disabled) return false;
    var type = (field.type || "").toLowerCase();
    if (type === "password" || type === "file" || type === "hidden" || type === "submit" || type === "button") return false;
    return !field.closest(".lang-switch");
  }

  function snapshotForms() {
    var forms = [];
    document.querySelectorAll("form:not(.lang-switch)").forEach(function (form, index) {
      var values = {};
      var lines = {};
      form.querySelectorAll('input[name$="-TOTAL_FORMS"]').forEach(function (total) {
        lines[total.name] = total.value;
      });
      form.querySelectorAll("input, select, textarea").forEach(function (field) {
        if (!keepable(field)) return;
        var type = (field.type || "").toLowerCase();
        if (type === "checkbox" || type === "radio") {
          values[field.name + (type === "radio" ? "=" + field.value : "")] = field.checked;
        } else {
          values[field.name] = field.value;
        }
      });
      forms.push({ index: index, id: form.id || "", values: values, lines: lines });
    });
    return forms;
  }

  function fill(form, values, fire) {
    form.querySelectorAll("input, select, textarea").forEach(function (field) {
      if (!keepable(field)) return;
      var type = (field.type || "").toLowerCase();
      var key = field.name + (type === "radio" ? "=" + field.value : "");
      if (!(key in values)) return;
      if (type === "checkbox" || type === "radio") field.checked = values[key];
      else field.value = values[key];
      if (fire) {
        field.dispatchEvent(new Event(field.tagName === "SELECT" || type === "checkbox" || type === "radio" ? "change" : "input", { bubbles: true }));
      }
    });
  }

  function restoreForms() {
    var saved;
    try {
      saved = JSON.parse(sessionStorage.getItem(LANG_KEY) || "null");
      sessionStorage.removeItem(LANG_KEY);
    } catch (e) { return; }
    if (!saved || saved.path !== window.location.pathname + window.location.search) return;

    var forms = document.querySelectorAll("form:not(.lang-switch)");
    saved.forms.forEach(function (entry) {
      var form = (entry.id && document.getElementById(entry.id)) || forms[entry.index];
      if (!form || form.tagName !== "FORM") return;

      // Re-create item lines that were added by hand before the switch.
      Object.keys(entry.lines).forEach(function (name) {
        var total = form.querySelector('input[name="' + name + '"]');
        var add = form.querySelector("[data-add-line]");
        var guard = 0;
        while (total && add && parseInt(total.value, 10) < parseInt(entry.lines[name], 10) && guard++ < 100) {
          add.click();
        }
      });

      fill(form, entry.values, true);    // let the page react (lot lists, buyer card…)
      fill(form, entry.values, false);   // then make sure every value is exactly as typed
      var any = form.querySelector('input[type="number"], input[type="text"]');
      if (any) any.dispatchEvent(new Event("input", { bubbles: true }));   // recalculate totals
    });
  }

  document.addEventListener("submit", function (e) {
    if (!e.target.classList || !e.target.classList.contains("lang-switch")) return;
    try {
      sessionStorage.setItem(LANG_KEY, JSON.stringify({
        path: window.location.pathname + window.location.search,
        forms: snapshotForms(),
      }));
    } catch (err) {}
  }, true);

  // After the page's own scripts (sale and purchase forms) have set up.
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () { setTimeout(restoreForms, 0); });
  } else {
    setTimeout(restoreForms, 0);
  }

  // ------------------------------------------------------------------
  // List filters (form[data-filter-form]) all behave the same way:
  //  - choosing an option or a date applies it at once (no extra click);
  //  - typing in the search box applies on Enter or the Search button;
  //  - empty boxes are left out of the address, so links stay short and
  //    one filter never drags stale empty values along with it.
  // ------------------------------------------------------------------
  function submitFilter(form) {
    form.querySelectorAll("input, select").forEach(function (field) {
      if (field.name && !field.value && field.type !== "hidden" && !field.disabled) {
        field.disabled = true;
        field.setAttribute("data-filter-off", "");
      }
    });
    form.classList.add("is-filtering");
    form.submit();
  }

  // ------------------------------------------------------------------
  // Filter as you type. The text box of a list filter refreshes the list
  // 300 ms after the last key: the page is fetched with the new filter and
  // everything around the box is swapped in, so the box keeps its focus,
  // cursor and any half-typed text. The address bar follows (replaceState),
  // so Reload and Back show the same list. If anything goes wrong the form
  // is simply submitted the old way.
  // ------------------------------------------------------------------
  var LIVE_FILTER_DELAY = 300;
  var canLiveFilter = typeof fetch === "function" && typeof DOMParser === "function" && !!window.history.replaceState;

  function isLiveText(field) {
    return !!field && field.tagName === "INPUT" && !field.hasAttribute("data-no-live")
      && (field.type === "search" || field.type === "text" || field.name === "q");
  }

  function filterUrl(form) {
    var params = new URLSearchParams();
    new FormData(form).forEach(function (value, key) {
      if (key === "page" || typeof value !== "string") return;   // a new filter starts at page 1
      if (value.trim() !== "") params.append(key, value.trim());
    });
    var query = params.toString();
    return (form.getAttribute("action") || window.location.pathname) + (query ? "?" + query : "");
  }

  function depthIn(node, top) {
    var depth = 0;
    while (node && node !== top) { node = node.parentNode; depth++; }
    return node === top ? depth : -1;
  }

  // Replace everything in <main> except `anchor` (the box being typed in)
  // and the elements that contain it, which are kept as they are.
  function swapAround(anchor, freshAnchor, main, freshMain) {
    var live = anchor, fresh = freshAnchor;
    while (live !== main) {
      var parent = live.parentNode, freshParent = fresh.parentNode;
      while (parent.firstChild && parent.firstChild !== live) parent.removeChild(parent.firstChild);
      while (live.nextSibling) parent.removeChild(live.nextSibling);
      var before = [], after = [], seen = false;
      Array.prototype.forEach.call(freshParent.childNodes, function (node) {
        if (node === fresh) { seen = true; return; }
        (seen ? after : before).push(node);
      });
      before.forEach(function (node) { parent.insertBefore(document.importNode(node, true), live); });
      after.forEach(function (node) { parent.appendChild(document.importNode(node, true)); });
      live = parent;
      fresh = freshParent;
    }
  }

  function liveRefresh(form) {
    var main = document.querySelector("main.content");
    if (!canLiveFilter || !main || !main.contains(form)) { submitFilter(form); return; }

    if (form._liveRequest) form._liveRequest.abort();
    var ctrl = typeof AbortController === "function" ? new AbortController() : null;
    form._liveRequest = ctrl;
    var url = filterUrl(form);
    form.classList.add("is-refreshing");
    form.setAttribute("aria-busy", "true");

    fetch(url, { credentials: "same-origin", signal: ctrl ? ctrl.signal : undefined })
      .then(function (response) {
        var type = response.headers.get("Content-Type") || "";
        if (!response.ok || response.redirected || type.indexOf("text/html") === -1) throw new Error("bad response");
        return response.text();
      })
      .then(function (html) {
        if (form._liveRequest !== ctrl) return;      // a newer refresh is on its way
        var doc = new DOMParser().parseFromString(html, "text/html");
        var freshMain = doc.querySelector("main.content");
        var forms = Array.prototype.slice.call(main.querySelectorAll("form[data-filter-form]"));
        var freshForm = freshMain && freshMain.querySelectorAll("form[data-filter-form]")[forms.indexOf(form)];
        if (!freshForm) throw new Error("page changed shape");

        var focused = document.activeElement;
        var anchor = focused && form.contains(focused) && focused.name ? focused : form;
        var freshAnchor = anchor === form ? freshForm
          : freshForm.querySelector('[name="' + (window.CSS && CSS.escape ? CSS.escape(anchor.name) : anchor.name) + '"]');
        if (!freshAnchor || depthIn(anchor, main) !== depthIn(freshAnchor, freshMain)) throw new Error("page changed shape");

        swapAround(anchor, freshAnchor, main, freshMain);
        if (doc.title) document.title = doc.title;
        window.history.replaceState(window.history.state, "", url);
        formatMoney(main);
        form._liveRequest = null;
        form.classList.remove("is-refreshing");
        form.removeAttribute("aria-busy");
        document.dispatchEvent(new CustomEvent("list-filter-updated", { detail: { form: form, url: url } }));
      })
      .catch(function (err) {
        if (err && err.name === "AbortError") return;
        if (form._liveRequest !== ctrl) return;
        form._liveRequest = null;
        form.classList.remove("is-refreshing");
        form.removeAttribute("aria-busy");
        submitFilter(form);                          // the old, always-working way
      });
  }

  document.querySelectorAll("form[data-filter-form]").forEach(function (form) {
    form.addEventListener("change", function (e) {
      var field = e.target;
      if (field.tagName === "SELECT" || field.type === "date" || field.type === "month") {
        // a half-typed date fires no change; a cleared one submits "show all"
        clearTimeout(form._liveTimer);
        if (form._liveRequest) { form._liveRequest.abort(); form._liveRequest = null; }
        submitFilter(form);
      }
    });
    form.addEventListener("input", function (e) {
      if (!isLiveText(e.target)) return;
      clearTimeout(form._liveTimer);
      // Drop the answer for the text before this key at once.
      if (form._liveRequest) { form._liveRequest.abort(); form._liveRequest = null; }
      form._liveTimer = setTimeout(function () { liveRefresh(form); }, LIVE_FILTER_DELAY);
    });
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      clearTimeout(form._liveTimer);
      // Enter in the search box: refresh in place, keep typing.
      if (isLiveText(document.activeElement) && form.contains(document.activeElement)) liveRefresh(form);
      else submitFilter(form);
    });
  });

  // Coming back with the browser's Back button: switch the boxes on again.
  window.addEventListener("pageshow", function () {
    document.querySelectorAll("[data-filter-off]").forEach(function (field) {
      field.disabled = false;
      field.removeAttribute("data-filter-off");
    });
    document.querySelectorAll("form.is-filtering").forEach(function (form) { form.classList.remove("is-filtering"); });
  });

  // Filter period chips (<a data-period-from=.. data-period-to=..>) fill the dates.
  on("[data-period-from]", "click", function (e, el) {
    var form = el.closest("form[data-filter-form]");
    if (!form) return;
    e.preventDefault();
    form.querySelector("[name=from]").value = el.getAttribute("data-period-from");
    form.querySelector("[name=to]").value = el.getAttribute("data-period-to");
    submitFilter(form);
  });

  paintThemeButton();
})();
