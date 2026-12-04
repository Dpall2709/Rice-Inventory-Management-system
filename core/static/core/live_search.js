/* ==========================================================================
   Live search - suggestions from the server as you type.

   <input data-live-search="customer|supplier|broker|product|sale|purchase|all"
          [data-live-search-mode="pick"]      fire an event instead of navigating
          [data-live-search-url="/search/suggest/"]
          [data-live-search-min="1"]>

   * 220 ms debounce; a newer keystroke aborts the request still in flight.
   * Dropdown under the box with the matching text highlighted, grouped by
     kind for "all".
   * Keyboard: Up / Down move, Enter opens (or picks), Esc closes, Tab closes.
   * Mouse / touch: tap a result. On phones the list is full width.
   * ARIA combobox + listbox; a polite live region announces the count.
   * Selecting navigates to the result's page, or - with
     data-live-search-mode="pick" - dispatches a "live-search-select"
     CustomEvent (bubbles) on the input with the result in event.detail.

   Text comes from <script type="application/json" id="live-search-config">
   (core/partials/global_search.html), so it is translated by the server.
   ========================================================================== */

(function () {
  "use strict";

  var config = {};
  try {
    var el = document.getElementById("live-search-config");
    if (el) config = JSON.parse(el.textContent || "{}");
  } catch (e) { config = {}; }
  var T = config.i18n || {};
  var DEFAULT_URL = config.url || "/search/suggest/";
  var DELAY = 220;
  var uid = 0;

  function t(key, fallback) { return T[key] || fallback; }

  /* -------------------------------------------------------------- helpers */

  // Put <mark> around every typed word, without ever using innerHTML on
  // server text (names come from users and must not become markup).
  function highlight(target, text, query) {
    text = text == null ? "" : String(text);
    var words = query.toLowerCase().split(/\s+/).filter(Boolean)
      .map(function (w) { return w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); });
    if (!words.length) { target.appendChild(document.createTextNode(text)); return; }
    var re = new RegExp("(" + words.join("|") + ")", "ig");
    var last = 0;
    text.replace(re, function (match, _g, offset) {
      if (offset > last) target.appendChild(document.createTextNode(text.slice(last, offset)));
      var mark = document.createElement("mark");
      mark.textContent = match;
      target.appendChild(mark);
      last = offset + match.length;
      return match;
    });
    if (last < text.length) target.appendChild(document.createTextNode(text.slice(last)));
  }

  function placeList(input, list) {
    var rect = input.getBoundingClientRect();
    var vw = window.innerWidth || document.documentElement.clientWidth;
    var vh = window.innerHeight || document.documentElement.clientHeight;
    var phone = vw <= 640;
    var width = phone ? vw - 16 : Math.max(rect.width, Math.min(380, vw - 16));
    var left = phone ? 8 : Math.min(Math.max(8, rect.left), vw - width - 8);
    var below = vh - rect.bottom - 12;
    var above = rect.top - 12;
    list.style.left = left + "px";
    list.style.width = width + "px";
    if (below < 220 && above > below) {
      list.style.top = "";
      list.style.bottom = (vh - rect.top + 4) + "px";
      list.style.maxHeight = Math.min(420, above) + "px";
    } else {
      list.style.bottom = "";
      list.style.top = (rect.bottom + 4) + "px";
      list.style.maxHeight = Math.max(160, Math.min(420, below)) + "px";
    }
  }

  /* ------------------------------------------------------------ component */

  function attach(input) {
    if (input._liveSearch) return input._liveSearch;

    var kind = input.getAttribute("data-live-search") || "all";
    var mode = input.getAttribute("data-live-search-mode") || "navigate";
    var url = input.getAttribute("data-live-search-url") || DEFAULT_URL;
    var minChars = parseInt(input.getAttribute("data-live-search-min") || "1", 10) || 1;
    var id = "ls-" + (++uid);

    var list = document.createElement("div");
    list.className = "ls-list";
    list.id = id + "-list";
    list.setAttribute("role", "listbox");
    list.hidden = true;
    document.body.appendChild(list);

    var status = document.createElement("div");
    status.className = "sr-only";
    status.setAttribute("role", "status");
    status.setAttribute("aria-live", "polite");
    document.body.appendChild(status);

    input.setAttribute("role", "combobox");
    input.setAttribute("aria-autocomplete", "list");
    input.setAttribute("aria-expanded", "false");
    input.setAttribute("aria-controls", list.id);
    input.setAttribute("autocomplete", "off");
    input.setAttribute("spellcheck", "false");

    var timer = null;
    var controller = null;
    var results = [];
    var options = [];       // option elements, same order as results
    var active = -1;
    var lastQuery = null;
    var cache = {};

    function isOpen() { return !list.hidden; }

    function open() {
      if (isOpen()) return;
      list.hidden = false;
      input.setAttribute("aria-expanded", "true");
      placeList(input, list);
      window.addEventListener("scroll", reposition, true);
      window.addEventListener("resize", reposition);
    }

    function close() {
      if (!isOpen()) return;
      list.hidden = true;
      input.setAttribute("aria-expanded", "false");
      input.removeAttribute("aria-activedescendant");
      active = -1;
      window.removeEventListener("scroll", reposition, true);
      window.removeEventListener("resize", reposition);
    }

    function reposition(e) {
      if (e && e.type === "scroll" && list.contains(e.target)) return;
      if (isOpen()) placeList(input, list);
    }

    function message(text, cls) {
      list.innerHTML = "";
      options = [];
      results = [];
      active = -1;
      var row = document.createElement("div");
      row.className = "ls-msg " + (cls || "");
      row.textContent = text;
      list.appendChild(row);
      status.textContent = text;
      open();
    }

    function setActive(index) {
      if (active > -1 && options[active]) {
        options[active].classList.remove("is-active");
        options[active].setAttribute("aria-selected", "false");
      }
      active = index;
      if (index > -1 && options[index]) {
        var opt = options[index];
        opt.classList.add("is-active");
        opt.setAttribute("aria-selected", "true");
        input.setAttribute("aria-activedescendant", opt.id);
        // keep it in view without scrolling the page
        var top = opt.offsetTop, bottom = top + opt.offsetHeight;
        if (top < list.scrollTop) list.scrollTop = top;
        else if (bottom > list.scrollTop + list.clientHeight) list.scrollTop = bottom - list.clientHeight;
      } else {
        input.removeAttribute("aria-activedescendant");
      }
    }

    function render(items, query) {
      list.innerHTML = "";
      options = [];
      results = items;
      active = -1;

      if (!items.length) {
        message(t("noResults", "No matches for") + " “" + query + "”", "is-empty");
        return;
      }

      var groups = config.groups || {};
      var lastKind = null;
      items.forEach(function (item, index) {
        if (kind === "all" && item.kind !== lastKind) {
          var head = document.createElement("div");
          head.className = "ls-group";
          head.setAttribute("role", "presentation");
          head.textContent = groups[item.kind] || item.kind;
          list.appendChild(head);
          lastKind = item.kind;
        }
        var opt = document.createElement("div");
        opt.className = "ls-option";
        opt.id = id + "-opt-" + index;
        opt.setAttribute("role", "option");
        opt.setAttribute("aria-selected", "false");
        opt.setAttribute("data-index", String(index));

        var label = document.createElement("div");
        label.className = "ls-label";
        highlight(label, item.label, query);
        opt.appendChild(label);

        if (item.sub) {
          var sub = document.createElement("div");
          sub.className = "ls-sub";
          highlight(sub, item.sub, query);
          opt.appendChild(sub);
        }
        list.appendChild(opt);
        options.push(opt);
      });

      status.textContent = items.length + " " + t("results", "results");
      open();
      placeList(input, list);
    }

    function choose(index, newTab) {
      var item = results[index];
      if (!item) return;
      close();
      if (mode === "pick") {
        input.value = item.label;
        input.dispatchEvent(new CustomEvent("live-search-select", { bubbles: true, detail: item }));
        return;
      }
      if (newTab) window.open(item.url, "_blank");
      else window.location.href = item.url;
    }

    function search(query) {
      if (controller) controller.abort();
      controller = null;

      if (cache.hasOwnProperty(query)) {
        input.classList.remove("is-searching");
        render(cache[query], query);
        return;
      }

      if (!results.length) message(t("loading", "Searching…"), "is-loading");
      input.classList.add("is-searching");

      var ctrl = typeof AbortController === "function" ? new AbortController() : null;
      controller = ctrl;
      var address = url + (url.indexOf("?") === -1 ? "?" : "&")
        + "kind=" + encodeURIComponent(kind) + "&q=" + encodeURIComponent(query);

      fetch(address, {
        credentials: "same-origin",
        headers: { "Accept": "application/json", "X-Requested-With": "fetch" },
        signal: ctrl ? ctrl.signal : undefined,
      }).then(function (response) {
        var type = response.headers.get("Content-Type") || "";
        if (!response.ok || type.indexOf("application/json") === -1) throw new Error("bad response");
        return response.json();
      }).then(function (data) {
        if (controller !== ctrl) return;          // a newer search took over
        controller = null;
        input.classList.remove("is-searching");
        if (data.groups) config.groups = data.groups;
        cache[query] = data.results || [];
        if (normalise(input.value) === query && document.activeElement === input) {
          render(cache[query], query);
        }
      }).catch(function (err) {
        if (err && err.name === "AbortError") return;
        if (controller !== ctrl) return;
        controller = null;
        input.classList.remove("is-searching");
        if (document.activeElement === input) {
          message(t("error", "Could not search right now. Check the connection and try again."), "is-error");
        }
      });
    }

    function normalise(value) {
      return String(value || "").replace(/\s+/g, " ").trim();
    }

    function schedule() {
      clearTimeout(timer);
      var query = normalise(input.value);
      if (query.length < minChars) {
        if (controller) controller.abort();
        controller = null;
        input.classList.remove("is-searching");
        lastQuery = null;
        close();
        return;
      }
      if (query === lastQuery && isOpen()) return;
      // Abort the request in flight at once; the new one waits for the pause.
      if (controller) { controller.abort(); controller = null; }
      timer = setTimeout(function () {
        lastQuery = query;
        search(query);
      }, cache.hasOwnProperty(query) ? 0 : DELAY);
    }

    input.addEventListener("input", schedule);

    input.addEventListener("focus", function () {
      var query = normalise(input.value);
      if (query.length >= minChars && cache.hasOwnProperty(query)) render(cache[query], query);
    });

    input.addEventListener("keydown", function (e) {
      if (e.isComposing) return;
      switch (e.key) {
        case "ArrowDown":
          e.preventDefault();
          if (!isOpen()) { lastQuery = null; schedule(); return; }
          if (options.length) setActive(active < options.length - 1 ? active + 1 : 0);
          break;
        case "ArrowUp":
          e.preventDefault();
          if (isOpen() && options.length) setActive(active > 0 ? active - 1 : options.length - 1);
          break;
        case "Enter":
          if (!isOpen()) return;
          if (options.length) {
            e.preventDefault();
            choose(active > -1 ? active : 0, e.ctrlKey || e.metaKey);
          }
          break;
        case "Escape":
          if (isOpen()) {
            e.preventDefault();
            e.stopPropagation();
            close();
          } else if (input.value) {
            input.value = "";
          } else {
            input.blur();
          }
          break;
        case "Tab":
          close();
          break;
        default:
      }
    });

    // mousedown keeps the focus in the box, so the list does not close first.
    list.addEventListener("mousedown", function (e) { e.preventDefault(); });
    list.addEventListener("click", function (e) {
      var opt = e.target.closest(".ls-option");
      if (opt) choose(parseInt(opt.getAttribute("data-index"), 10), e.ctrlKey || e.metaKey);
    });
    list.addEventListener("mousemove", function (e) {
      var opt = e.target.closest(".ls-option");
      if (opt) {
        var index = parseInt(opt.getAttribute("data-index"), 10);
        if (index !== active) setActive(index);
      }
    });

    input.addEventListener("blur", function () {
      // a tap on the list keeps focus (mousedown above); anything else closes
      setTimeout(function () { if (document.activeElement !== input) close(); }, 120);
    });

    var api = { input: input, close: close, refresh: function () { lastQuery = null; schedule(); } };
    input._liveSearch = api;
    return api;
  }

  function attachAll(root) {
    if (root.matches && root.matches("input[data-live-search]")) attach(root);
    if (root.querySelectorAll) root.querySelectorAll("input[data-live-search]").forEach(attach);
  }

  window.LiveSearch = { attach: attach, attachAll: attachAll };

  function start() {
    attachAll(document);
    // Boxes added later (list refreshes, pop-ups) get the behaviour too.
    if (typeof MutationObserver === "function") {
      new MutationObserver(function (records) {
        records.forEach(function (record) {
          record.addedNodes.forEach(function (node) {
            if (node.nodeType === 1) attachAll(node);
          });
        });
      }).observe(document.body, { childList: true, subtree: true });
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
