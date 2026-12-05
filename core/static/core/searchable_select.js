/* ==========================================================================
   Searchable select - type to filter a long dropdown.

   Applied automatically to every
       select[data-quick-kind]   (customer / supplier / product on sale and purchase)
       select[data-broker]       (broker on the sale)
       select[data-searchable]   (opt in anywhere; data-searchable="off" opts out)

   Progressive enhancement: the real <select> stays in the form (invisible,
   under the text box) and keeps the value that is submitted. The text box
   only filters its options:

   * partial, case-insensitive, any order of words: "vard" and "sri ind"
     both find "Sri Vardhman Industries"; names starting with the text first;
   * Up / Down / Enter / Esc / Tab and mouse or touch;
   * picking sets select.value and fires "input" + "change" on the select,
     so the page scripts (buyer card, GST, pack size...) react as before;
   * when page code sets select.value, adds options (quick create) or
     clones a new item line from a <template>, the box follows by itself;
   * disabled selects stay disabled; a required select is still checked by
     the browser, and an empty required box is not accepted.
   ========================================================================== */

(function () {
  "use strict";

  var SELECTOR = 'select[data-quick-kind], select[data-broker], select[data-searchable]:not([data-searchable="off"])';
  var MAX_SHOWN = 150;
  var config = {};
  try {
    var el = document.getElementById("live-search-config");
    if (el) config = JSON.parse(el.textContent || "{}");
  } catch (e) { config = {}; }
  var T = config.i18n || {};
  function t(key, fallback) { return T[key] || fallback; }

  var nativeValue = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value");
  var nativeIndex = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "selectedIndex");
  var enhanced = typeof WeakMap === "function" ? new WeakMap() : null;
  var uid = 0;

  function fold(text) {
    text = String(text || "").toLowerCase();
    return text.normalize ? text.normalize("NFD").replace(/[̀-ͯ]/g, "") : text;
  }

  function isPlaceholderText(text) {
    return !text || /^[-–—\s]*$/.test(text);
  }

  function highlight(target, text, words) {
    if (!words.length) { target.textContent = text; return; }
    var escaped = words.map(function (w) { return w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); });
    var re = new RegExp("(" + escaped.join("|") + ")", "ig");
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
    var width = phone ? vw - 16 : Math.min(Math.max(rect.width, 240), vw - 16);
    var left = phone ? 8 : Math.min(Math.max(8, rect.left), vw - width - 8);
    var below = vh - rect.bottom - 12;
    var above = rect.top - 12;
    list.style.left = left + "px";
    list.style.width = width + "px";
    if (below < 200 && above > below) {
      list.style.top = "";
      list.style.bottom = (vh - rect.top + 4) + "px";
      list.style.maxHeight = Math.min(320, above) + "px";
    } else {
      list.style.bottom = "";
      list.style.top = (rect.bottom + 4) + "px";
      list.style.maxHeight = Math.max(140, Math.min(320, below)) + "px";
    }
  }

  /* --------------------------------------------------------- one select */

  function enhance(select) {
    if (select.multiple || (select.size && select.size > 1)) return;
    if (enhanced && enhanced.get(select)) return;

    // A line cloned from an enhanced line carries a dead copy of the box:
    // take the select out of it and start again.
    var stale = select.parentNode;
    if (stale && stale.classList && stale.classList.contains("ss")) {
      stale.parentNode.insertBefore(select, stale);
      stale.parentNode.removeChild(stale);
      select.classList.remove("ss-native");
      select.removeAttribute("aria-hidden");
      select.removeAttribute("tabindex");
    }

    // An autofocus select may get its focus before or after this runs; the
    // focus handler below covers "after", this covers "before / never".
    var hadFocus = document.activeElement === select
      || (select.autofocus && (!document.activeElement || document.activeElement === document.body));
    var id = "ss-" + (++uid);

    var wrap = document.createElement("span");
    wrap.className = "ss";
    var input = document.createElement("input");
    input.type = "text";
    input.className = "select ss-input";
    input.id = select.id ? select.id + "_search" : id + "-input";
    input.setAttribute("role", "combobox");
    input.setAttribute("aria-autocomplete", "list");
    input.setAttribute("aria-expanded", "false");
    input.setAttribute("autocomplete", "off");
    input.setAttribute("autocapitalize", "off");
    input.setAttribute("spellcheck", "false");

    // The <label for="id_customer"> now names the text box too.
    var label = select.id ? document.querySelector('label[for="' + select.id + '"]') : null;
    if (label) {
      if (!label.id) label.id = id + "-label";
      input.setAttribute("aria-labelledby", label.id);
    } else if (select.getAttribute("aria-label")) {
      input.setAttribute("aria-label", select.getAttribute("aria-label"));
    }

    var list = document.createElement("div");
    list.className = "ls-list ss-list";
    list.id = id + "-list";
    list.setAttribute("role", "listbox");
    list.hidden = true;
    input.setAttribute("aria-controls", list.id);

    select.parentNode.insertBefore(wrap, select);
    wrap.appendChild(select);
    wrap.appendChild(input);
    document.body.appendChild(list);

    select.classList.add("ss-native");
    select.setAttribute("tabindex", "-1");
    select.setAttribute("aria-hidden", "true");

    var shown = [];        // option elements of the <select> currently listed
    var rows = [];         // their rows in the list
    var active = -1;
    var typed = false;     // has the user typed since the list opened?
    var validating = false;

    function selectedOption() {
      var index = nativeIndex.get.call(select);
      return index > -1 ? select.options[index] : null;
    }

    function placeholder() {
      var empty = select.querySelector('option[value=""]');
      var text = empty ? empty.textContent.trim() : "";
      return isPlaceholderText(text) ? t("typeToSearch", "Type to search…") : text;
    }

    function sync() {
      var opt = selectedOption();
      input.value = opt && opt.value !== "" ? opt.textContent.trim() : "";
      input.placeholder = placeholder();
      input.disabled = select.disabled;
      wrap.classList.toggle("is-disabled", select.disabled);
      if (select.required) input.setAttribute("aria-required", "true");
      else input.removeAttribute("aria-required");
      if (select.value) input.removeAttribute("aria-invalid");
    }

    function isOpen() { return !list.hidden; }

    function open() {
      if (isOpen() || select.disabled) return;
      list.hidden = false;
      input.setAttribute("aria-expanded", "true");
      wrap.classList.add("is-open");
      placeList(input, list);
      window.addEventListener("scroll", reposition, true);
      window.addEventListener("resize", reposition);
    }

    function close(restore) {
      if (isOpen()) {
        list.hidden = true;
        input.setAttribute("aria-expanded", "false");
        input.removeAttribute("aria-activedescendant");
        wrap.classList.remove("is-open");
        window.removeEventListener("scroll", reposition, true);
        window.removeEventListener("resize", reposition);
      }
      active = -1;
      typed = false;
      if (restore !== false) sync();
    }

    function reposition(e) {
      if (e && e.type === "scroll" && list.contains(e.target)) return;
      if (isOpen()) placeList(input, list);
    }

    function setActive(index) {
      if (rows[active]) {
        rows[active].classList.remove("is-active");
        rows[active].setAttribute("aria-selected", "false");
      }
      active = index;
      var row = rows[index];
      if (row) {
        row.classList.add("is-active");
        row.setAttribute("aria-selected", "true");
        input.setAttribute("aria-activedescendant", row.id);
        var top = row.offsetTop, bottom = top + row.offsetHeight;
        if (top < list.scrollTop) list.scrollTop = top;
        else if (bottom > list.scrollTop + list.clientHeight) list.scrollTop = bottom - list.clientHeight;
      } else {
        input.removeAttribute("aria-activedescendant");
      }
    }

    // Options that match what was typed, best first.
    function matches(query) {
      var words = fold(query).split(/\s+/).filter(Boolean);
      var whole = fold(query).trim();
      var found = [];
      Array.prototype.forEach.call(select.options, function (opt, index) {
        // The empty choice ("---------") is offered only when browsing an
        // optional select, never while typing or on a required one.
        if (opt.value === "" && (words.length || select.required)) return;
        if (opt.hidden) return;
        var text = fold(opt.textContent);
        if (!words.length) { found.push({ opt: opt, rank: 0, index: index }); return; }
        for (var i = 0; i < words.length; i++) {
          if (text.indexOf(words[i]) === -1) return;
        }
        var rank = text.indexOf(whole) === 0 ? 0
          : (text.indexOf(" " + whole) !== -1 ? 1 : (text.indexOf(whole) !== -1 ? 2 : 3));
        found.push({ opt: opt, rank: rank, index: index });
      });
      if (words.length) found.sort(function (a, b) { return a.rank - b.rank || a.index - b.index; });
      return found.map(function (f) { return f.opt; });
    }

    function render(query) {
      var words = query.split(/\s+/).filter(Boolean);
      var found = matches(query);
      list.innerHTML = "";
      rows = [];
      shown = found.slice(0, MAX_SHOWN);
      active = -1;
      var current = selectedOption();

      if (!shown.length) {
        var none = document.createElement("div");
        none.className = "ls-msg is-empty";
        none.textContent = t("noMatches", "No matches");
        list.appendChild(none);
      }

      shown.forEach(function (opt, index) {
        var row = document.createElement("div");
        row.className = "ls-option";
        row.id = id + "-opt-" + index;
        row.setAttribute("role", "option");
        row.setAttribute("aria-selected", "false");
        row.setAttribute("data-index", String(index));
        var text = opt.textContent.trim();
        if (opt.value === "") {
          row.classList.add("is-none");
          text = isPlaceholderText(text) ? t("none", "— None —") : text;
        }
        if (opt.disabled) {
          row.classList.add("is-disabled");
          row.setAttribute("aria-disabled", "true");
        }
        if (opt === current && opt.value !== "") row.classList.add("is-current");
        var labelEl = document.createElement("div");
        labelEl.className = "ls-label";
        highlight(labelEl, text, words);
        row.appendChild(labelEl);
        if (opt.parentNode && opt.parentNode.tagName === "OPTGROUP") {
          var sub = document.createElement("div");
          sub.className = "ls-sub";
          sub.textContent = opt.parentNode.label;
          row.appendChild(sub);
        }
        list.appendChild(row);
        rows.push(row);
      });

      if (found.length > shown.length) {
        var more = document.createElement("div");
        more.className = "ls-msg";
        more.textContent = (found.length - shown.length) + " " + t("more", "more - keep typing to narrow down");
        list.appendChild(more);
      }

      open();
      // Typing highlights the best match; opening without typing shows the
      // current choice.
      var start = -1;
      if (words.length) {
        for (var i = 0; i < shown.length; i++) { if (!shown[i].disabled) { start = i; break; } }
      } else if (current) {
        start = shown.indexOf(current);
      }
      setActive(start);
    }

    function pick(index) {
      var opt = shown[index];
      if (!opt || opt.disabled) return;
      var changed = select.value !== opt.value;
      nativeValue.set.call(select, opt.value);
      close();
      if (changed) {
        select.dispatchEvent(new Event("input", { bubbles: true }));
        select.dispatchEvent(new Event("change", { bubbles: true }));
      }
    }

    function moveActive(step) {
      if (!rows.length) return;
      var index = active;
      for (var n = 0; n < rows.length; n++) {
        index = (index + step + rows.length) % rows.length;
        if (!shown[index].disabled) { setActive(index); return; }
      }
    }

    /* ---- the text box ---- */

    input.addEventListener("focus", function () {
      if (!isOpen()) sync();      // in case page code changed the value silently
      // typing replaces the shown name instead of adding to it
      try { input.select(); } catch (e) {}
    });

    input.addEventListener("mousedown", function () {
      if (select.disabled) return;
      if (isOpen()) { if (!typed) close(); }
      else { typed = false; setTimeout(function () { render(""); }, 0); }
    });

    input.addEventListener("input", function (e) {
      // the page scripts listen to the form; this box has no name and must
      // not look like a change of any real field
      e.stopPropagation();
      typed = true;
      render(input.value);
    });
    input.addEventListener("change", function (e) { e.stopPropagation(); });

    input.addEventListener("keydown", function (e) {
      if (e.isComposing) return;
      switch (e.key) {
        case "ArrowDown":
          e.preventDefault();
          if (!isOpen()) render(e.altKey ? "" : (typed ? input.value : ""));
          else moveActive(1);
          break;
        case "ArrowUp":
          e.preventDefault();
          if (isOpen()) moveActive(-1);
          break;
        case "Enter":
          e.preventDefault();
          e.stopPropagation();
          if (isOpen()) {
            if (active > -1) pick(active);
            else close();
          } else {
            // Let the page's own "Enter moves to the next field" logic see
            // the real select, as it did before this box existed.
            select.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
          }
          break;
        case "Escape":
          if (isOpen()) {
            e.preventDefault();
            e.stopPropagation();
            close();
            input.select();
          }
          break;
        case "Tab":
          // Like a native list: Tab keeps the highlighted match the user typed for.
          if (isOpen() && typed && active > -1) pick(active);
          else close();
          break;
        default:
      }
    });

    input.addEventListener("blur", function () {
      setTimeout(function () {
        if (document.activeElement === input) return;
        // An emptied box clears an optional select; a required one keeps its value.
        if (!input.value.trim() && typed && !select.required && select.value !== "") {
          var empty = select.querySelector('option[value=""]');
          if (empty) {
            nativeValue.set.call(select, "");
            select.dispatchEvent(new Event("input", { bubbles: true }));
            select.dispatchEvent(new Event("change", { bubbles: true }));
          }
        }
        close();
      }, 120);
    });

    list.addEventListener("mousedown", function (e) { e.preventDefault(); });
    list.addEventListener("click", function (e) {
      var row = e.target.closest(".ls-option");
      if (row) pick(parseInt(row.getAttribute("data-index"), 10));
    });
    list.addEventListener("mousemove", function (e) {
      var row = e.target.closest(".ls-option");
      if (!row) return;
      var index = parseInt(row.getAttribute("data-index"), 10);
      if (index !== active && !shown[index].disabled) setActive(index);
    });

    /* ---- keep in step with the real select ---- */

    select.addEventListener("change", function () { if (!isOpen()) sync(); });
    select.addEventListener("invalid", function () {
      validating = true;
      input.setAttribute("aria-invalid", "true");
      wrap.classList.add("is-invalid");
      setTimeout(function () { validating = false; }, 300);
    });
    select.addEventListener("focus", function () {
      // Code that focuses the select (new line, Enter to next field,
      // autofocus) lands in the text box. The browser's "please select"
      // bubble is left where it is.
      if (!validating && !select.disabled) input.focus();
    });

    // Page code writing select.value / selectedIndex directly fires no event.
    try {
      Object.defineProperty(select, "value", {
        configurable: true,
        get: function () { return nativeValue.get.call(this); },
        set: function (v) { nativeValue.set.call(this, v); sync(); },
      });
      Object.defineProperty(select, "selectedIndex", {
        configurable: true,
        get: function () { return nativeIndex.get.call(this); },
        set: function (v) { nativeIndex.set.call(this, v); sync(); },
      });
    } catch (e) { /* very old browser: change events still keep it in step */ }

    if (typeof MutationObserver === "function") {
      new MutationObserver(function () {
        if (isOpen()) render(typed ? input.value : "");
        else sync();
      }).observe(select, {
        childList: true, subtree: true, characterData: true,
        attributes: true, attributeFilter: ["disabled", "required", "selected", "label"],
      });
    }

    if (select.form) {
      select.form.addEventListener("reset", function () { setTimeout(sync, 0); });
      select.form.addEventListener("change", function () { wrap.classList.remove("is-invalid"); });
    }

    sync();
    if (enhanced) enhanced.set(select, { input: input, list: list, sync: sync, close: close });
    if (hadFocus) input.focus();
  }

  function enhanceAll(root) {
    if (root.matches && root.matches(SELECTOR)) enhance(root);
    if (root.querySelectorAll) root.querySelectorAll(SELECTOR).forEach(enhance);
  }

  window.SearchableSelect = { enhance: enhance, enhanceAll: enhanceAll };

  function start() {
    enhanceAll(document);
    // New item lines cloned from a <template>, pop-ups, list refreshes.
    if (typeof MutationObserver === "function") {
      new MutationObserver(function (records) {
        records.forEach(function (record) {
          record.addedNodes.forEach(function (node) {
            if (node.nodeType === 1 && !(node.classList && node.classList.contains("ss"))) enhanceAll(node);
          });
        });
      }).observe(document.body, { childList: true, subtree: true });
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
