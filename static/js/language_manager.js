/* COLLEGENTRA LanguagePreferenceManager & TranslationController (Google Translate Website Widget) */
(function () {
  var PREFS_KEY = "collegentra_prefs_v1";
  var LANGUAGES = [
    { code: "en", label: "English", short: "EN", native: "English" },
    { code: "te", label: "తెలుగు – Telugu", short: "తె", native: "తెలుగు" },
    { code: "hi", label: "हिन्दी – Hindi", short: "हि", native: "हिन्दी" },
    { code: "ta", label: "தமிழ் – Tamil", short: "த", native: "தமிழ்" },
    { code: "kn", label: "ಕನ್ನಡ – Kannada", short: "ಕ", native: "ಕನ್ನಡ" },
    { code: "ml", label: "മലയാളം – Malayalam", short: "മ", native: "മലയാളം" }
  ];

  function getSupportedLang(code) {
    for (var i = 0; i < LANGUAGES.length; i++) {
      if (LANGUAGES[i].code === code) return LANGUAGES[i];
    }
    return LANGUAGES[0];
  }

  function loadPrefs() {
    try {
      var raw = window.localStorage.getItem(PREFS_KEY);
      var parsed = raw ? JSON.parse(raw) : {};
      return {
        lang: parsed.lang || "en",
        beginnerMode: parsed.beginnerMode !== false,
        reduceMotion: Boolean(parsed.reduceMotion),
        readableText: Boolean(parsed.readableText)
      };
    } catch (_e) {
      return { lang: "en", beginnerMode: true, reduceMotion: false, readableText: false };
    }
  }

  function savePrefs(partial) {
    var next = Object.assign(loadPrefs(), partial || {});
    try {
      window.localStorage.setItem(PREFS_KEY, JSON.stringify(next));
    } catch (_e) {}
    applyAccessibilityClasses(next);
    return next;
  }

  function applyAccessibilityClasses(prefs) {
    var root = document.documentElement;
    root.classList.toggle("reduce-motion", Boolean(prefs.reduceMotion));
    root.classList.toggle("readable-text-mode", Boolean(prefs.readableText));
  }

  function setGoogTransCookie(lang) {
    var val = lang === "en" ? "" : "/en/" + lang;
    var expires = lang === "en" ? "expires=Thu, 01 Jan 1970 00:00:00 GMT" : "max-age=2592000";
    document.cookie = "googtrans=" + val + "; path=/; " + expires;
    try {
      var host = window.location.hostname;
      if (host && host.indexOf(".") !== -1) {
        document.cookie = "googtrans=" + val + "; path=/; domain=." + host + "; " + expires;
      }
    } catch (_e) {}
  }

  var gtScriptRequested = false;
  var gtReady = false;
  var gtFailed = false;
  var pendingLang = null;

  function showTranslateStatus(msg) {
    document.querySelectorAll("[data-translate-status]").forEach(function (el) {
      el.textContent = msg || "";
      el.hidden = !msg;
    });
  }

  function applyComboLang(lang) {
    var combo = document.querySelector("#google_translate_element select.goog-te-combo");
    if (!combo) return false;
    combo.value = lang;
    combo.dispatchEvent(new Event("change", { bubbles: true }));
    return true;
  }

  window.collegentraTranslateInit = function () {
    if (!window.google || !window.google.translate || !window.google.translate.TranslateElement) return;
    new window.google.translate.TranslateElement(
      {
        pageLanguage: "en",
        includedLanguages: "en,te,hi,ta,kn,ml",
        autoDisplay: false
      },
      "google_translate_element"
    );
    gtReady = true;
    gtFailed = false;
    showTranslateStatus("");
    if (pendingLang && pendingLang !== "en") {
      window.setTimeout(function () {
        applyComboLang(pendingLang);
      }, 250);
    }
  };

  function ensureGoogleTranslateScript(targetLang) {
    pendingLang = targetLang;
    if (gtReady) {
      applyComboLang(targetLang);
      return;
    }
    if (gtScriptRequested) return;
    gtScriptRequested = true;
    var s = document.createElement("script");
    s.id = "collegentraGoogleTranslateScript";
    s.async = true;
    s.src = "https://translate.google.com/translate_a/element.js?cb=collegentraTranslateInit";
    s.onerror = function () {
      gtFailed = true;
      showTranslateStatus("Live translation could not load on this network. Showing English.");
    };
    document.head.appendChild(s);
  }

  function syncLanguageUI(lang) {
    var info = getSupportedLang(lang);
    document.querySelectorAll("[data-current-lang-short]").forEach(function (el) {
      el.textContent = info.short;
    });
    document.querySelectorAll("[data-current-lang-label]").forEach(function (el) {
      el.textContent = info.label;
    });
    document.querySelectorAll("[data-set-lang]").forEach(function (btn) {
      var active = btn.getAttribute("data-set-lang") === info.code;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", String(active));
    });
  }

  function setLanguage(langCode) {
    var info = getSupportedLang(langCode);
    var prev = loadPrefs().lang;
    savePrefs({ lang: info.code });
    setGoogTransCookie(info.code);
    syncLanguageUI(info.code);
    if (info.code !== prev && window.COLLEGENTRAAnalytics && window.COLLEGENTRAAnalytics.track) {
      window.COLLEGENTRAAnalytics.track("language_selected", {
        language_code: info.code,
        language_name: info.label
      });
    }

    if (info.code === "en") {
      showTranslateStatus("");
      if (gtReady && applyComboLang("en")) {
        // Restoring English cleanly
      } else if (prev !== "en" && document.documentElement.classList.contains("translated-ltr")) {
        window.location.reload();
      }
      return;
    }

    ensureGoogleTranslateScript(info.code);
  }

  // Apply accessibility classes as early as possible
  applyAccessibilityClasses(loadPrefs());

  document.addEventListener("DOMContentLoaded", function () {
    var prefs = loadPrefs();
    syncLanguageUI(prefs.lang);

    if (prefs.lang && prefs.lang !== "en") {
      setGoogTransCookie(prefs.lang);
      ensureGoogleTranslateScript(prefs.lang);
    }

    // Header Globe dropdown toggle
    var toggle = document.getElementById("langMenuToggle");
    var menu = document.getElementById("langDropdownMenu");
    if (toggle && menu) {
      toggle.addEventListener("click", function (e) {
        e.stopPropagation();
        var willOpen = menu.hidden;
        menu.hidden = !willOpen;
        toggle.setAttribute("aria-expanded", String(willOpen));
      });
      document.addEventListener("click", function (e) {
        if (!menu.hidden && !e.target.closest(".lang-switcher-wrap")) {
          menu.hidden = true;
          toggle.setAttribute("aria-expanded", "false");
        }
      });
      document.addEventListener("keydown", function (e) {
        if (e.key === "Escape" && !menu.hidden) {
          menu.hidden = true;
          toggle.setAttribute("aria-expanded", "false");
        }
      });
    }

    // Delegated language button clicks (Header dropdown, Mobile drawer, Welcome card, Settings)
    document.addEventListener("click", function (e) {
      var btn = e.target.closest("[data-set-lang]");
      if (!btn) return;
      var code = btn.getAttribute("data-set-lang");
      setLanguage(code);
      if (menu && !menu.hidden && btn.closest("#langDropdownMenu")) {
        menu.hidden = true;
        toggle?.setAttribute("aria-expanded", "false");
      }
    });
  });

  window.COLLEGENTRALang = {
    LANGUAGES: LANGUAGES,
    loadPrefs: loadPrefs,
    savePrefs: savePrefs,
    setLanguage: setLanguage,
    getSupportedLang: getSupportedLang,
    syncLanguageUI: syncLanguageUI
  };
})();
