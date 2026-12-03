/* COLLEGENTRA Privacy-Safe GA4 Analytics Tracker (Preserves Vercel Analytics & Speed Insights) */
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
    reset: true
  };
  var lastTrackedUrl = null;

  function isAnalyticsAllowed() {
    if (navigator.doNotTrack === "1" || window.doNotTrack === "1") return false;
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

  function track(eventName, params) {
    if (!gaEnabled() || !eventName) return;
    var utm = captureUtmParams();
    var payload = Object.assign({}, params || {});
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
    var utm = captureUtmParams();
    var payload = {
      page_title: document.title,
      page_path: clean.page_path,
      page_location: clean.page_location
    };
    if (utm.utm_source) payload.campaign_source = utm.utm_source;
    if (utm.utm_medium) payload.campaign_medium = utm.utm_medium;
    if (utm.utm_campaign) payload.campaign_name = utm.utm_campaign;
    window.gtag("event", "page_view", payload);
  }

  function setConsent(allowed) {
    if (window.COLLEGENTRALang && window.COLLEGENTRALang.savePrefs) {
      window.COLLEGENTRALang.savePrefs({ analyticsConsent: Boolean(allowed) });
    }
    if (window.COLLEGENTRA_GA4_ID) {
      window["ga-disable-" + window.COLLEGENTRA_GA4_ID] = !(allowed && !(navigator.doNotTrack === "1" || window.doNotTrack === "1"));
    }
  }

  // Hook history.pushState & popstate for deduplicated SPA/partial navigation tracking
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
    // Initial page_view is sent by standard gtag('config', ...) in <head>; record it here to prevent duplicate page_view
    lastTrackedUrl = sanitizeLocation(window.location.href).page_path;

    // 1. college_profile_view
    var colNode = document.querySelector("[data-ga-college-profile]");
    if (colNode) {
      track("college_profile_view", {
        college_slug: colNode.getAttribute("data-ga-college-slug") || "",
        college_tier: colNode.getAttribute("data-ga-college-tier") || "",
        college_state: colNode.getAttribute("data-ga-college-state") || ""
      });
    }

    // 2. course_view
    var courseNode = document.querySelector("[data-ga-course-profile]");
    if (courseNode) {
      track("course_view", {
        course_slug: courseNode.getAttribute("data-ga-course-slug") || "",
        course_degree: courseNode.getAttribute("data-ga-course-degree") || ""
      });
    }

    // 3. compare_college (on Decision Studio page with selected colleges + on Compare button click)
    var cmpNode = document.querySelector("[data-ga-compare-studio]");
    if (cmpNode) {
      var count = Number(cmpNode.getAttribute("data-ga-compare-count") || "0");
      if (count > 0) {
        track("compare_college", { college_count: count });
      }
    }

    // 4. official_admission_link_click & Compare click delegation
    document.addEventListener("click", function (e) {
      var offLink = e.target.closest("a[data-ga-official-link]");
      if (offLink) {
        var host = "";
        try { host = new URL(offLink.href).hostname; } catch (_e) {}
        track("official_admission_link_click", {
          college_slug: offLink.getAttribute("data-ga-college-slug") || "",
          link_type: offLink.getAttribute("data-ga-official-link") || "official_portal",
          destination_host: host
        });
        return;
      }
      var cmpLink = e.target.closest('a[href*="/compare/colleges"]');
      if (cmpLink) {
        track("compare_college", { source_page: window.location.pathname || "/" });
      }
    });
  });

  window.COLLEGENTRAAnalytics = {
    track: track,
    trackPageView: trackPageView,
    setConsent: setConsent,
    isAllowed: isAnalyticsAllowed,
    getUtm: captureUtmParams
  };
})();
