/* COLLEGENTRA Central Privacy-Safe GA4 Analytics Helper (Preserves Vercel Analytics & Speed Insights) */
(function () {
  var UTM_KEY = "collegentra_utm_v1";
  var PREFS_KEY = "collegentra_prefs_v1";
  var SENSITIVE_PARAMS = {
    email: true,
    token: true,
    password: true,
    code: true,
    name: true,
    full_name: true,
    phone: true,
    phone_number: true,
    reset: true,
    question: true,
    message: true
  };
  var ALLOWED_EVENTS = {
    page_view: true,
    college_profile_view: true,
    course_view: true,
    search: true,
    college_filter_apply: true,
    compare_college: true,
    save_college: true,
    official_admission_link_click: true,
    scholarship_view: true,
    tutorial_begin: true,
    tutorial_complete: true,
    language_selected: true,
    sign_up: true,
    login: true,
    ai_guide_question_submitted: true,
    generate_lead: true
  };
  var lastTrackedUrl = null;
  var firedOnceKeys = Object.create(null);

  function isAnalyticsAllowed() {
    if (navigator.doNotTrack === "1" || window.doNotTrack === "1") return false;
    if (window.COLLEGENTRA_GA4_ID && window["ga-disable-" + window.COLLEGENTRA_GA4_ID]) return false;
    try {
      var raw = window.localStorage.getItem(PREFS_KEY);
      if (raw) {
        var parsed = JSON.parse(raw);
        if (parsed && parsed.analyticsConsent === false) return false;
      }
    } catch (_e) {}
    return true;
  }

  function sanitizeLocation(rawHref) {
    try {
      var u = new URL(rawHref || window.location.href, window.location.origin);
      var cleanParams = new URLSearchParams();
      u.searchParams.forEach(function (val, key) {
        if (!SENSITIVE_PARAMS[String(key).toLowerCase()]) {
          cleanParams.set(key, val);
        }
      });
      var qs = cleanParams.toString();
      return {
        page_path: u.pathname + (qs ? "?" + qs : ""),
        page_location: u.origin + u.pathname + (qs ? "?" + qs : "")
      };
    } catch (_e) {
      return { page_path: window.location.pathname || "/", page_location: window.location.origin + (window.location.pathname || "/") };
    }
  }

  function sanitizeSearchTerm(raw) {
    var val = String(raw || "").trim();
    if (!val) return "";
    // Never transmit emails, phone numbers, or long personal text
    if (val.indexOf("@") !== -1) return "";
    if (/\d{6,}/.test(val.replace(/[\s\-()]/g, ""))) return "";
    return val.slice(0, 80);
  }

  function sanitizeParams(params) {
    var out = {};
    if (!params || typeof params !== "object") return out;
    Object.keys(params).forEach(function (k) {
      if (SENSITIVE_PARAMS[String(k).toLowerCase()]) return;
      var v = params[k];
      if (v === undefined || v === null || v === "") return;
      out[k] = typeof v === "string" ? v.slice(0, 120) : v;
    });
    return out;
  }

  function captureUtmParams() {
    var keys = ["utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term"];
    var found = {};
    var hasAny = false;
    try {
      var sp = new URLSearchParams(window.location.search);
      keys.forEach(function (k) {
        var v = (sp.get(k) || "").trim();
        if (v) {
          found[k] = v.slice(0, 120);
          hasAny = true;
        }
      });
      if (hasAny) {
        window.sessionStorage.setItem(UTM_KEY, JSON.stringify(found));
        return found;
      }
      var stored = window.sessionStorage.getItem(UTM_KEY);
      return stored ? JSON.parse(stored) : {};
    } catch (_e) {
      return {};
    }
  }

  function gaEnabled() {
    return Boolean(window.COLLEGENTRA_GA4_ID && typeof window.gtag === "function" && isAnalyticsAllowed());
  }

  function track(eventName, params, dedupeKey) {
    if (!gaEnabled() || !ALLOWED_EVENTS[eventName]) return;
    if (dedupeKey) {
      if (firedOnceKeys[dedupeKey]) return;
      firedOnceKeys[dedupeKey] = true;
    }
    var utm = captureUtmParams();
    var payload = sanitizeParams(params);
    if (utm.utm_source) payload.campaign_source = utm.utm_source;
    if (utm.utm_medium) payload.campaign_medium = utm.utm_medium;
    if (utm.utm_campaign) payload.campaign_name = utm.utm_campaign;
    if (utm.utm_content) payload.campaign_content = utm.utm_content;
    window.gtag("event", eventName, payload);
  }

  function trackPageView(targetUrl) {
    if (!gaEnabled()) return;
    var clean = sanitizeLocation(targetUrl);
    if (clean.page_path === lastTrackedUrl) return;
    lastTrackedUrl = clean.page_path;
    track("page_view", {
      page_title: document.title,
      page_path: clean.page_path,
      page_location: clean.page_location
    });
  }

  function setConsent(allowed) {
    if (window.COLLEGENTRALang && window.COLLEGENTRALang.savePrefs) {
      window.COLLEGENTRALang.savePrefs({ analyticsConsent: Boolean(allowed) });
    }
    if (window.COLLEGENTRA_GA4_ID) {
      window["ga-disable-" + window.COLLEGENTRA_GA4_ID] = !(allowed && !(navigator.doNotTrack === "1" || window.doNotTrack === "1"));
    }
  }

  function trackDirectoryQuery(scope, formDataOrParams) {
    var getVal = function (k) {
      if (typeof formDataOrParams.get === "function") return String(formDataOrParams.get(k) || "").trim();
      return String(formDataOrParams[k] || "").trim();
    };
    var qSafe = sanitizeSearchTerm(getVal("q"));
    if (qSafe) {
      track("search", { search_term: qSafe, search_scope: scope }, "search:" + scope + ":" + qSafe);
    }
    if (scope === "college") {
      var st = getVal("state");
      var tr = getVal("tier");
      var dept = getVal("department") || getVal("course_category");
      var deg = getVal("degree");
      var activeTypes = [];
      if (st) activeTypes.push("state");
      if (tr) activeTypes.push("tier");
      if (dept) activeTypes.push("course_category");
      if (deg) activeTypes.push("degree");
      if (getVal("entrance_exam")) activeTypes.push("exam");
      if (getVal("fee_max")) activeTypes.push("budget");
      if (getVal("hostel")) activeTypes.push("hostel");
      if (activeTypes.length) {
        track("college_filter_apply", {
          filter_type: activeTypes.join(","),
          state_selected: st,
          tier_selected: tr,
          course_category: dept,
          degree_type: deg
        });
      }
    }
  }

  // Hook history.pushState & popstate for deduplicated client-side navigation tracking
  if (window.history && typeof window.history.pushState === "function") {
    var origPushState = window.history.pushState;
    window.history.pushState = function (_state, _title, url) {
      var result = origPushState.apply(this, arguments);
      if (url) trackPageView(String(url));
      return result;
    };
    window.addEventListener("popstate", function () {
      trackPageView(window.location.href);
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    captureUtmParams();
    // Initial page_view is fired by standard gtag('config', ...) in <head>; record to prevent duplicates
    lastTrackedUrl = sanitizeLocation(window.location.href).page_path;

    // Dispatch one-time server-verified success events (login, sign_up, save_college)
    if (Array.isArray(window.COLLEGENTRA_PENDING_GA_EVENTS)) {
      window.COLLEGENTRA_PENDING_GA_EVENTS.forEach(function (ev) {
        if (ev && ev.event) track(ev.event, ev.params || {});
      });
    }

    // 1. college_profile_view
    var colNode = document.querySelector("[data-ga-college-profile]");
    if (colNode) {
      var cid = colNode.getAttribute("data-ga-college-id") || "";
      track("college_profile_view", {
        college_id: cid,
        campus_id: colNode.getAttribute("data-ga-campus-id") || "",
        college_tier: colNode.getAttribute("data-ga-college-tier") || "",
        state: colNode.getAttribute("data-ga-college-state") || "",
        institution_type: colNode.getAttribute("data-ga-institution-type") || ""
      }, "college_profile:" + cid);
    }

    // 2. course_view
    var courseNode = document.querySelector("[data-ga-course-profile]");
    if (courseNode) {
      var crsid = courseNode.getAttribute("data-ga-course-id") || "";
      track("course_view", {
        course_id: crsid,
        course_category: courseNode.getAttribute("data-ga-course-category") || "",
        degree_type: courseNode.getAttribute("data-ga-degree-type") || "",
        specialisation: courseNode.getAttribute("data-ga-specialisation") || ""
      }, "course_view:" + crsid);
    }

    // 3 & 4. Initial search / filter events on /colleges and /courses
    if (window.location.pathname === "/colleges" || window.location.pathname === "/courses") {
      var sp = new URLSearchParams(window.location.search);
      trackDirectoryQuery(window.location.pathname === "/courses" ? "course" : "college", sp);
    }
    var courseSearchForm = document.querySelector('form[action="/courses"]');
    if (courseSearchForm) {
      courseSearchForm.addEventListener("submit", function () {
        var qInput = courseSearchForm.querySelector('input[name="q"]');
        var qSafe = sanitizeSearchTerm(qInput ? qInput.value : "");
        if (qSafe) track("search", { search_term: qSafe, search_scope: "course" });
      });
    }

    // 5. compare_college (only when comparison is actually displayed/created)
    var cmpNode = document.querySelector("[data-ga-compare-studio]");
    if (cmpNode) {
      var count = Number(cmpNode.getAttribute("data-ga-compare-count") || "0");
      if (count > 0) {
        track("compare_college", {
          comparison_count: count,
          course_category: cmpNode.getAttribute("data-ga-course-category") || "All"
        }, "compare_studio:" + count);
      }
    }

    // 8. scholarship_view
    var schNode = document.querySelector("[data-ga-scholarship-page]");
    if (schNode) {
      track("scholarship_view", {
        college_id: schNode.getAttribute("data-ga-college-id") || "",
        scholarship_category: schNode.getAttribute("data-ga-scholarship-category") || "All Scholarships"
      }, "scholarship_page");
    }

    // 7. official_admission_link_click
    document.addEventListener("click", function (e) {
      var offLink = e.target.closest("a[data-ga-official-link]");
      if (offLink) {
        var host = "";
        try { host = new URL(offLink.href).hostname; } catch (_e) {}
        track("official_admission_link_click", {
          college_id: offLink.getAttribute("data-ga-college-id") || "",
          exam_name: offLink.getAttribute("data-ga-exam-name") || "",
          admission_route: offLink.getAttribute("data-ga-admission-route") || offLink.getAttribute("data-ga-official-link") || "",
          destination_domain: host
        });
      }
    });
  });

  window.COLLEGENTRAAnalytics = {
    track: track,
    trackPageView: trackPageView,
    trackDirectoryQuery: trackDirectoryQuery,
    setConsent: setConsent,
    isAllowed: isAnalyticsAllowed,
    getUtm: captureUtmParams
  };
})();
