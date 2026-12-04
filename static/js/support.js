/**
 * COLLEGENTRA Global Support & Help Panel Controller
 */
document.addEventListener("DOMContentLoaded", () => {
  const trigger = document.getElementById("globalHelpTrigger");
  const panel = document.getElementById("globalHelpPanel");
  const backdrop = document.getElementById("globalHelpBackdrop");
  const closeBtn = document.getElementById("globalHelpClose");
  if (!trigger || !panel || !backdrop) return;

  const viewMenu = document.getElementById("helpViewMenu");
  const viewUnderstand = document.getElementById("helpViewUnderstand");
  const viewContact = document.getElementById("helpViewContact");
  const viewIdea = document.getElementById("helpViewIdea");
  const catSelect = document.getElementById("panelSupportCategory");
  const contactHeading = document.getElementById("helpContactHeading");
  let lastFocusedEl = null;

  const showSubView = (name, categoryOverride = "") => {
    if (!viewMenu || !viewContact || !viewIdea) return;
    viewMenu.hidden = name !== "menu";
    if (viewUnderstand) viewUnderstand.hidden = name !== "understand";
    viewContact.hidden = name !== "contact";
    viewIdea.hidden = name !== "idea";

    if (name === "contact") {
      if (catSelect && categoryOverride) {
        const hasOption = Array.from(catSelect.options).some((opt) => opt.value === categoryOverride);
        if (hasOption) catSelect.value = categoryOverride;
      }
      if (contactHeading) {
        contactHeading.textContent =
          categoryOverride === "Website Technical Problem"
            ? "Report a Problem or Incorrect Info"
            : "Contact the COLLEGENTRA Team";
      }
    }
  };

  const setPanelOpen = (open, subView = "menu", categoryOverride = "") => {
    if (open) {
      lastFocusedEl = document.activeElement;
      showSubView(subView, categoryOverride);
      panel.hidden = false;
      backdrop.hidden = false;
      requestAnimationFrame(() => {
        panel.classList.add("is-open");
        backdrop.classList.add("is-open");
      });
      trigger.setAttribute("aria-expanded", "true");
      document.body.style.overflow = "hidden";
      if (closeBtn) closeBtn.focus();
    } else {
      panel.classList.remove("is-open");
      backdrop.classList.remove("is-open");
      panel.hidden = true;
      backdrop.hidden = true;
      trigger.setAttribute("aria-expanded", "false");
      document.body.style.overflow = "";
      if (lastFocusedEl && typeof lastFocusedEl.focus === "function") {
        lastFocusedEl.focus();
      }
    }
  };

  trigger.addEventListener("click", () => {
    const isOpen = !panel.hidden;
    setPanelOpen(!isOpen, "menu");
  });

  if (closeBtn) {
    closeBtn.addEventListener("click", () => setPanelOpen(false));
  }
  backdrop.addEventListener("click", () => setPanelOpen(false));

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !panel.hidden) {
      setPanelOpen(false);
    }
  });

  panel.querySelectorAll("[data-help-view]").forEach((btn) => {
    btn.addEventListener("click", () => {
      showSubView(btn.dataset.helpView || "menu", btn.dataset.helpCategory || "");
    });
  });

  panel.querySelectorAll("[data-help-back]").forEach((btn) => {
    btn.addEventListener("click", () => showSubView("menu"));
  });

  document.querySelectorAll(".js-open-help-contact").forEach((btn) => {
    btn.addEventListener("click", () => {
      const cat = btn.dataset.helpCategory || panel.dataset.defaultCategory || "General Question";
      setPanelOpen(true, "contact", cat);
    });
  });

  const wireAsyncForm = (formId, statusId, endpointUrl) => {
    const formEl = document.getElementById(formId);
    const statusEl = document.getElementById(statusId);
    if (!formEl || !statusEl) return;

    formEl.addEventListener("submit", async (e) => {
      e.preventDefault();
      let csrf = document.querySelector('meta[name="csrf-token"]')?.content || "";
      const payload = Object.fromEntries(new FormData(formEl).entries());
      statusEl.hidden = false;
      statusEl.className = "help-form-status";
      statusEl.textContent = "Saving...";

      try {
        if (!csrf) {
          const tr = await fetch("/api/csrf-token", { credentials: "same-origin" });
          if (tr.ok) {
            const td = await tr.json();
            csrf = td.csrf_token || "";
            document.querySelector('meta[name="csrf-token"]')?.setAttribute("content", csrf);
            payload.csrf_token = csrf;
          }
        }
        const res = await fetch(endpointUrl, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-CSRF-Token": csrf,
          },
          body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!res.ok || !data.ok) {
          throw new Error(data.error || "Please check your inputs and try again.");
        }
        statusEl.className = "help-form-status is-success";
        statusEl.textContent = data.message || "Saved successfully.";
        if (formId === "panelSupportForm" && window.COLLEGENTRAAnalytics && window.COLLEGENTRAAnalytics.track) {
          window.COLLEGENTRAAnalytics.track("generate_lead", { lead_type: "support_request" });
        }
        if (data.mailto_url) {
          const emailCopyLink = document.createElement("a");
          emailCopyLink.href = data.mailto_url;
          emailCopyLink.className = "inline-link";
          emailCopyLink.style.display = "block";
          emailCopyLink.style.marginTop = "6px";
          emailCopyLink.textContent = "Also send copy via your Email app ↗";
          statusEl.appendChild(emailCopyLink);
        }
        formEl.reset();
      } catch (err) {
        statusEl.className = "help-form-status is-error";
        statusEl.textContent = err.message || "Could not submit right now. Please try the Contact page.";
      }
    });
  };

  wireAsyncForm("panelSupportForm", "panelSupportStatus", "/support/request");
  wireAsyncForm("panelIdeaForm", "panelIdeaStatus", "/suggestions");
});

/**
 * COLLEGENTRA Post-Use Feedback Reminder
 * Non-intrusive, anonymous, frequency-capped reminder connected to /feedback.
 */
document.addEventListener("DOMContentLoaded", () => {
  const MIN_ACTIVE_MS = 120000;
  const MIN_PAGES = 2;
  const DISMISS_COOLDOWN_MS = 14 * 24 * 60 * 60 * 1000;
  const SUBMIT_COOLDOWN_MS = 90 * 24 * 60 * 60 * 1000;
  const LOCAL_KEY = "collegentra_fb_reminder_v1";
  const SESSION_KEY = "collegentra_fb_session_v1";
  const QUICK_COMMENT_KEY = "collegentra_fb_quick_comment_v1";

  const safeRead = (store, key) => {
    try {
      const raw = store ? store.getItem(key) : null;
      return raw ? JSON.parse(raw) : null;
    } catch (_err) {
      return null;
    }
  };

  const safeWrite = (store, key, value) => {
    try {
      if (store) store.setItem(key, JSON.stringify(value));
    } catch (_err) {
      // Gracefully ignore disabled/unavailable browser storage
    }
  };

  const getLocalState = () => {
    let ls = null;
    try { ls = window.localStorage; } catch (_e) { ls = null; }
    return safeRead(ls, LOCAL_KEY) || { suppressedUntil: 0 };
  };

  const setSuppression = (durationMs) => {
    let ls = null;
    try { ls = window.localStorage; } catch (_e) { ls = null; }
    safeWrite(ls, LOCAL_KEY, { suppressedUntil: Date.now() + durationMs });
  };

  // Apply 90-day cooldown immediately upon successful /feedback submission
  if (document.getElementById("feedbackSubmittedBanner")) {
    setSuppression(SUBMIT_COOLDOWN_MS);
  }

  // On /feedback page, retrieve temporary quick comment from sessionStorage and remove it immediately
  const feedbackForm = document.getElementById("feedbackPageForm");
  if (feedbackForm) {
    try {
      const ssFeedback = window.sessionStorage;
      const savedComment = ssFeedback ? ssFeedback.getItem(QUICK_COMMENT_KEY) : null;
      if (savedComment !== null) {
        ssFeedback.removeItem(QUICK_COMMENT_KEY);
        const cleanComment = String(savedComment).trim().slice(0, 400);
        if (cleanComment) {
          const ratingSel = feedbackForm.querySelector('select[name="rating"]');
          const ratingVal = ratingSel ? String(ratingSel.value || "") : "";
          const targetName = ratingVal === "1" || ratingVal === "2" ? "improved_text" : "liked_text";
          const targetField = feedbackForm.querySelector(`textarea[name="${targetName}"]`);
          if (targetField && !targetField.value.trim()) {
            targetField.value = cleanComment;
          }
        }
      }
    } catch (_err) {
      // Gracefully ignore unavailable/disabled sessionStorage
    }
  }

  const card = document.getElementById("feedbackReminderCard");
  if (!card) return;

  const currentPath = (card.dataset.currentPath || window.location.pathname || "/").toLowerCase();
  const excludedPrefixes = [
    "/login",
    "/register",
    "/forgot-password",
    "/reset-password",
    "/auth",
    "/admin",
    "/feedback",
    "/reviews",
    "/support",
    "/contact",
    "/suggestions",
  ];
  const isExcludedPath = excludedPrefixes.some(
    (prefix) => currentPath === prefix || currentPath.startsWith(prefix + "/")
  );
  if (isExcludedPath) return;

  let ss = null;
  try { ss = window.sessionStorage; } catch (_e) { ss = null; }
  const sessState = safeRead(ss, SESSION_KEY) || { activeMs: 0, pages: [], shownThisSession: false };
  if (!Array.isArray(sessState.pages)) sessState.pages = [];
  if (!sessState.pages.includes(currentPath)) {
    sessState.pages.push(currentPath);
    safeWrite(ss, SESSION_KEY, sessState);
  }

  const isSuppressed = () => {
    const local = getLocalState();
    return Number(local.suppressedUntil || 0) > Date.now();
  };

  if (sessState.shownThisSession || isSuppressed()) return;

  const isTypingInForm = () => {
    const el = document.activeElement;
    if (!el) return false;
    const tag = (el.tagName || "").toUpperCase();
    return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || Boolean(el.isContentEditable);
  };

  const isHelpOpen = () => {
    const helpPanel = document.getElementById("globalHelpPanel");
    return Boolean(helpPanel && !helpPanel.hidden);
  };

  let selectedRating = "";
  const rateButtons = Array.from(card.querySelectorAll(".feedback-rate-btn"));
  const commentEl = document.getElementById("feedbackReminderComment");
  const submitBtn = document.getElementById("feedbackReminderSubmit");
  const notNowBtn = document.getElementById("feedbackReminderNotNow");
  const closeBtn = document.getElementById("feedbackReminderClose");

  const selectRating = (val) => {
    selectedRating = val;
    rateButtons.forEach((btn) => {
      const active = btn.dataset.rating === val;
      btn.setAttribute("aria-checked", active ? "true" : "false");
      btn.classList.toggle("is-selected", active);
    });
  };

  rateButtons.forEach((btn, idx) => {
    btn.addEventListener("click", () => selectRating(btn.dataset.rating || ""));
    btn.addEventListener("keydown", (ev) => {
      if (ev.key === "ArrowRight" || ev.key === "ArrowDown") {
        ev.preventDefault();
        const next = rateButtons[(idx + 1) % rateButtons.length];
        selectRating(next.dataset.rating || "");
        next.focus();
      } else if (ev.key === "ArrowLeft" || ev.key === "ArrowUp") {
        ev.preventDefault();
        const prev = rateButtons[(idx - 1 + rateButtons.length) % rateButtons.length];
        selectRating(prev.dataset.rating || "");
        prev.focus();
      }
    });
  });

  const dismissReminder = (cooldownMs) => {
    setSuppression(cooldownMs);
    sessState.shownThisSession = true;
    safeWrite(ss, SESSION_KEY, sessState);
    card.classList.remove("is-visible");
    card.hidden = true;
  };

  if (notNowBtn) {
    notNowBtn.addEventListener("click", () => dismissReminder(DISMISS_COOLDOWN_MS));
  }
  if (closeBtn) {
    closeBtn.addEventListener("click", () => dismissReminder(DISMISS_COOLDOWN_MS));
  }
  card.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") {
      ev.preventDefault();
      dismissReminder(DISMISS_COOLDOWN_MS);
    }
  });

  if (submitBtn) {
    submitBtn.addEventListener("click", () => {
      const baseUrl = card.dataset.feedbackUrl || "/feedback";
      const params = new URLSearchParams();
      if (selectedRating && ["1", "2", "3", "4", "5"].includes(selectedRating)) {
        params.set("rating", selectedRating);
      }
      const rawPath = String(card.dataset.currentPath || "/").trim();
      const safeFrom = rawPath.startsWith("/") && !rawPath.startsWith("//") ? rawPath : "/";
      params.set("from", safeFrom);

      const commentVal = commentEl ? commentEl.value.trim().slice(0, 400) : "";
      try {
        const ssStore = window.sessionStorage;
        if (ssStore) {
          if (commentVal) {
            ssStore.setItem(QUICK_COMMENT_KEY, commentVal);
          } else {
            ssStore.removeItem(QUICK_COMMENT_KEY);
          }
        }
      } catch (_err) {
        // Gracefully ignore unavailable/disabled sessionStorage
      }

      sessState.shownThisSession = true;
      safeWrite(ss, SESSION_KEY, sessState);
      window.location.href = `${baseUrl}?${params.toString()}`;
    });
  }

  const showReminder = () => {
    if (card.hidden === false || sessState.shownThisSession || isSuppressed()) return;
    if (isTypingInForm() || isHelpOpen()) return;
    sessState.shownThisSession = true;
    safeWrite(ss, SESSION_KEY, sessState);
    card.hidden = false;
    requestAnimationFrame(() => card.classList.add("is-visible"));
  };

  let tickCounter = 0;
  const intervalId = window.setInterval(() => {
    if (sessState.shownThisSession || isSuppressed()) {
      window.clearInterval(intervalId);
      return;
    }
    if (!document.hidden) {
      sessState.activeMs = Number(sessState.activeMs || 0) + 1000;
      tickCounter += 1;
      if (tickCounter % 5 === 0) {
        safeWrite(ss, SESSION_KEY, sessState);
      }
      if (sessState.activeMs >= MIN_ACTIVE_MS && sessState.pages.length >= MIN_PAGES) {
        if (!isTypingInForm() && !isHelpOpen()) {
          showReminder();
          window.clearInterval(intervalId);
        }
      }
    }
  }, 1000);

  window.addEventListener("pagehide", () => {
    safeWrite(ss, SESSION_KEY, sessState);
  });
});
