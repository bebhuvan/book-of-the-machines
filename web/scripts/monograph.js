/* ==========================================================================
   THE BOOK OF THE MACHINES — SWISS MONOGRAPH INTERACTION CONTROLLER
   Zero dependencies. Progressive enhancement over semantic HTML5.
   ========================================================================== */

(function () {
  "use strict";

  var THEME_KEY = "botm-theme";
  var LENS_KEY = "botm-lens";

  function safeGetStorage(key) {
    try {
      return window.localStorage.getItem(key);
    } catch (_err) {
      return null;
    }
  }

  function safeSetStorage(key, val) {
    try {
      window.localStorage.setItem(key, val);
    } catch (_err) {
      /* ignore storage errors in restricted contexts */
    }
  }

  /* 1. Light / Dark Edition Switch */
  function applyTheme(theme) {
    var normalized = theme === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", normalized);
    var buttons = document.querySelectorAll('[data-action="toggle-theme"]');
    for (var i = 0; i < buttons.length; i++) {
      var btn = buttons[i];
      var isDark = normalized === "dark";
      btn.setAttribute("aria-pressed", isDark ? "true" : "false");
      btn.textContent = isDark ? "EDITION: DARK" : "EDITION: LIGHT";
    }
  }

  function initTheme() {
    var qTheme = null;
    try {
      qTheme = new URLSearchParams(window.location.search).get("theme");
    } catch (_err) {}
    var saved =
      (qTheme === "dark" || qTheme === "light" ? qTheme : null) ||
      safeGetStorage(THEME_KEY) ||
      document.documentElement.getAttribute("data-theme") ||
      "light";
    applyTheme(saved);
    var buttons = document.querySelectorAll('[data-action="toggle-theme"]');
    for (var i = 0; i < buttons.length; i++) {
      buttons[i].addEventListener("click", function () {
        var current = document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
        var next = current === "dark" ? "light" : "dark";
        safeSetStorage(THEME_KEY, next);
        applyTheme(next);
      });
    }
  }

  /* 2. Chorus Lens Toggles */
  function applyLens(lens) {
    var active = lens || "all";
    document.documentElement.setAttribute("data-lens", active);
    var buttons = document.querySelectorAll("[data-lens-filter]");
    for (var i = 0; i < buttons.length; i++) {
      var btn = buttons[i];
      var match = btn.getAttribute("data-lens-filter") === active;
      btn.classList.toggle("is-active", match);
      btn.setAttribute("aria-pressed", match ? "true" : "false");
    }
  }

  function initLensToggles() {
    var buttons = document.querySelectorAll("[data-lens-filter]");
    if (!buttons.length) return;
    var saved = safeGetStorage(LENS_KEY) || "all";
    applyLens(saved);
    for (var i = 0; i < buttons.length; i++) {
      buttons[i].addEventListener("click", function (ev) {
        var target = ev.currentTarget.getAttribute("data-lens-filter") || "all";
        safeSetStorage(LENS_KEY, target);
        applyLens(target);
      });
    }
  }

  /* 3. Fossil Strata Expand / Collapse Toggle */
  function syncFossilButtonLabel(btn, detailsList) {
    var anyOpen = false;
    for (var i = 0; i < detailsList.length; i++) {
      if (detailsList[i].open) {
        anyOpen = true;
        break;
      }
    }
    btn.setAttribute("aria-pressed", anyOpen ? "true" : "false");
    btn.classList.toggle("is-active", anyOpen);
    btn.textContent = anyOpen ? "FOSSILS: OPEN" : "FOSSILS: HIDDEN";
  }

  function initFossilToggle() {
    var btn = document.querySelector('[data-action="toggle-fossils"]');
    if (!btn) return;
    var detailsList = document.querySelectorAll("details.fossil-details");
    syncFossilButtonLabel(btn, detailsList);

    btn.addEventListener("click", function () {
      var currentlyOpen = btn.getAttribute("aria-pressed") === "true";
      var nextOpen = !currentlyOpen;
      for (var i = 0; i < detailsList.length; i++) {
        detailsList[i].open = nextOpen;
      }
      syncFossilButtonLabel(btn, detailsList);
    });

    for (var j = 0; j < detailsList.length; j++) {
      detailsList[j].addEventListener("toggle", function () {
        syncFossilButtonLabel(btn, detailsList);
      });
    }
  }

  /* 4. Chapter Switcher Dropdown */
  function initChapterSwitcher() {
    var select = document.querySelector(".chapter-switcher");
    if (!select) return;
    select.addEventListener("change", function () {
      if (select.value) {
        window.location.href = select.value;
      }
    });
  }

  /* 5. Lexicon Primer & Provenance Popovers (Hover + Keyboard + Touch) */
  function alignPopover(hostEl, alignRightClass) {
    var rect = hostEl.getBoundingClientRect();
    var viewportWidth = window.innerWidth || document.documentElement.clientWidth || 1200;
    if (rect.left + 320 > viewportWidth) {
      hostEl.classList.add(alignRightClass);
    } else {
      hostEl.classList.remove(alignRightClass);
    }
  }

  function closeAllLexiconPopovers(exceptEl) {
    var openTerms = document.querySelectorAll(".lex-term.is-open");
    for (var i = 0; i < openTerms.length; i++) {
      if (openTerms[i] !== exceptEl) {
        openTerms[i].classList.remove("is-open");
        openTerms[i].setAttribute("aria-expanded", "false");
      }
    }
  }

  function initPopovers() {
    var lexTerms = document.querySelectorAll(".lex-term");
    for (var i = 0; i < lexTerms.length; i++) {
      (function (termEl) {
        termEl.addEventListener("mouseenter", function () {
          alignPopover(termEl, "lex-term--align-right");
        });
        termEl.addEventListener("focus", function () {
          alignPopover(termEl, "lex-term--align-right");
          termEl.setAttribute("aria-expanded", "true");
        });
        termEl.addEventListener("blur", function () {
          if (!termEl.classList.contains("is-open")) {
            termEl.setAttribute("aria-expanded", "false");
          }
        });
        termEl.addEventListener("click", function (ev) {
          ev.stopPropagation();
          alignPopover(termEl, "lex-term--align-right");
          var willOpen = !termEl.classList.contains("is-open");
          closeAllLexiconPopovers(termEl);
          termEl.classList.toggle("is-open", willOpen);
          termEl.setAttribute("aria-expanded", willOpen ? "true" : "false");
        });
        termEl.addEventListener("keydown", function (ev) {
          if (ev.key === "Enter" || ev.key === " ") {
            ev.preventDefault();
            alignPopover(termEl, "lex-term--align-right");
            var willOpen = !termEl.classList.contains("is-open");
            closeAllLexiconPopovers(termEl);
            termEl.classList.toggle("is-open", willOpen);
            termEl.setAttribute("aria-expanded", willOpen ? "true" : "false");
          } else if (ev.key === "Escape") {
            termEl.classList.remove("is-open");
            termEl.setAttribute("aria-expanded", "false");
            termEl.blur();
          }
        });
      })(lexTerms[i]);
    }

    var fnRefs = document.querySelectorAll(".fn-ref");
    for (var k = 0; k < fnRefs.length; k++) {
      (function (fnEl) {
        fnEl.addEventListener("mouseenter", function () {
          alignPopover(fnEl, "fn-ref--align-right");
        });
        fnEl.addEventListener("focusin", function () {
          alignPopover(fnEl, "fn-ref--align-right");
        });
      })(fnRefs[k]);
    }

    document.addEventListener("click", function () {
      closeAllLexiconPopovers(null);
    });

    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") {
        closeAllLexiconPopovers(null);
      }
    });
  }

  /* 6. Living Lexicon Search & Category Filter */
  function initLexiconFilters() {
    var searchInput = document.getElementById("lexicon-search");
    var catButtons = document.querySelectorAll("[data-lex-category]");
    var entries = document.querySelectorAll(".lexicon-entry");
    if (!entries.length && !searchInput) return;

    var activeCategory = "all";
    var countNode = document.getElementById("lexicon-visible-count");

    function updateLexiconView() {
      var query = searchInput ? searchInput.value.trim().toLowerCase() : "";
      var visible = 0;
      for (var i = 0; i < entries.length; i++) {
        var el = entries[i];
        var cat = (el.getAttribute("data-category") || "").toLowerCase();
        var hay = (el.getAttribute("data-search") || el.textContent || "").toLowerCase();
        var catOk = activeCategory === "all" || cat === activeCategory;
        var qOk = !query || hay.indexOf(query) !== -1;
        var show = catOk && qOk;
        el.hidden = !show;
        if (show) visible++;
      }
      if (countNode) {
        countNode.textContent = String(visible);
      }
    }

    if (searchInput) {
      searchInput.addEventListener("input", updateLexiconView);
    }

    for (var j = 0; j < catButtons.length; j++) {
      catButtons[j].addEventListener("click", function (ev) {
        activeCategory = (ev.currentTarget.getAttribute("data-lex-category") || "all").toLowerCase();
        for (var m = 0; m < catButtons.length; m++) {
          var isMatch = catButtons[m] === ev.currentTarget;
          catButtons[m].classList.toggle("is-active", isMatch);
          catButtons[m].setAttribute("aria-pressed", isMatch ? "true" : "false");
        }
        updateLexiconView();
      });
    }
  }

  /* 7. Prophecy Scoreboard Status Filter */
  function initProphecyFilters() {
    var filterBtns = document.querySelectorAll("[data-status-filter]");
    var rows = document.querySelectorAll(".prophecy-row");
    var svgRows = document.querySelectorAll(".timeline-row");
    if (!filterBtns.length) return;

    var countNode = document.getElementById("prophecy-visible-count");

    function applyStatusFilter(status) {
      var visible = 0;
      for (var i = 0; i < rows.length; i++) {
        var rowStatus = (rows[i].getAttribute("data-status") || "").toLowerCase();
        var show = status === "all" || rowStatus === status;
        rows[i].hidden = !show;
        if (show) visible++;
      }
      for (var k = 0; k < svgRows.length; k++) {
        var gStatus = (svgRows[k].getAttribute("data-status") || "").toLowerCase();
        var match = status === "all" || gStatus === status;
        svgRows[k].setAttribute("opacity", match ? "1" : "0.18");
      }
      if (countNode) {
        countNode.textContent = String(visible);
      }
    }

    for (var j = 0; j < filterBtns.length; j++) {
      filterBtns[j].addEventListener("click", function (ev) {
        var chosen = (ev.currentTarget.getAttribute("data-status-filter") || "all").toLowerCase();
        for (var m = 0; m < filterBtns.length; m++) {
          var active = filterBtns[m] === ev.currentTarget;
          filterBtns[m].classList.toggle("is-active", active);
          filterBtns[m].setAttribute("aria-pressed", active ? "true" : "false");
        }
        applyStatusFilter(chosen);
      });
    }
  }

  function boot() {
    initTheme();
    initLensToggles();
    initFossilToggle();
    initChapterSwitcher();
    initPopovers();
    initLexiconFilters();
    initProphecyFilters();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
