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
