/* Lightweight scroll-reveal, starter guidance widget, and reduced-motion-safe interactions */
document.addEventListener("DOMContentLoaded", () => {
  const prefersReduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // Scroll reveal for marked elements
  const revealEls = [...document.querySelectorAll(".reveal-on-scroll")];
  if (prefersReduced || !("IntersectionObserver" in window)) {
    revealEls.forEach(el => el.classList.add("is-visible"));
  } else {
    const observer = new IntersectionObserver(
      entries => {
        entries.forEach(entry => {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-visible");
            observer.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.1 }
    );
    revealEls.forEach(el => observer.observe(el));
  }

  // Homepage starter 2-step guidance widget
  const stepOne = document.getElementById("guideStepOne");
  const stepTwo = document.getElementById("guideStepTwo");
  const results = document.getElementById("guideResults");
  const stepLabel = document.getElementById("stepLabel");
  const progressBar = document.getElementById("progressBar");
  const toStepTwo = document.getElementById("toStepTwo");

  if (stepOne && stepTwo && results && toStepTwo) {
    const setStep = n => {
      stepOne.hidden = n !== 1;
      stepTwo.hidden = n !== 2;
      results.hidden = n !== 3;
      if (stepLabel) {
        stepLabel.textContent = n === 3 ? "YOUR STARTING POINT · COMPLETE" : `YOUR STARTING POINT · ${n} OF 2`;
      }
      if (progressBar) {
        progressBar.style.width = n === 1 ? "50%" : "100%";
      }
    };
    toStepTwo.addEventListener("click", () => setStep(2));
    document.getElementById("backStep")?.addEventListener("click", () => setStep(1));
    document.getElementById("restartGuide")?.addEventListener("click", () => setStep(1));

    document.getElementById("getSuggestions")?.addEventListener("click", async () => {
      const stage = document.querySelector('input[name="stage"]:checked')?.value || "completed";
      const interest = document.querySelector('input[name="interest"]:checked')?.value || "not-sure";
      const button = document.getElementById("getSuggestions");
      button.disabled = true;
      button.textContent = "Finding a place to begin…";
      try {
        const response = await fetch("/api/guidance", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ stage, interest, route: "homepage-discovery" })
        });
        if (!response.ok) throw new Error("Could not load suggestions");
        const data = await response.json();
        const titleMap = {
          computers: "You might enjoy exploring the digital world.",
          electronics: "Let's explore how connected devices work.",
          machines: "There's a whole world of things to design and build.",
          design: "Let's explore how ideas become real spaces and products.",
          business: "Let's discover how organisations and markets work.",
          science: "Let's explore how the world works through science and numbers.",
          "not-sure": "It's okay not to know yet. Curiosity is a great start."
        };
        document.getElementById("resultTitle").textContent = titleMap[interest] || "A few paths to explore";
        document.getElementById("resultMessage").textContent = data.message;
        const list = document.getElementById("suggestionList");
        list.replaceChildren();
        const items = data.links || (data.suggestions || []).map(name => ({ name, url: "/courses" }));
        items.forEach((entry, i) => {
          const item = document.createElement("a");
          item.className = "suggestion-item";
          item.href = entry.url || "/courses";
          const label = document.createElement("span");
          label.textContent = String(i + 1).padStart(2, "0") + " →";
          const text = document.createElement("b");
          text.textContent = entry.name;
          item.append(text, label);
          list.append(item);
        });
        setStep(3);
      } catch (err) {
        document.getElementById("resultTitle").textContent = "Let's start with the basics.";
        document.getElementById("resultMessage").textContent = "The guidance service is not available right now. You can still explore all sections on this site.";
        setStep(3);
      } finally {
        button.disabled = false;
        button.innerHTML = 'Show me where to start <span>→</span>';
      }
    });
  }

  // Show / Hide password toggles on auth & profile forms
  document.querySelectorAll("[data-toggle-pw]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = document.getElementById(btn.dataset.togglePw);
      if (!target) return;
      const reveal = target.type === "password";
      target.type = reveal ? "text" : "password";
      btn.textContent = reveal ? "Hide" : "Show";
      btn.setAttribute("aria-label", reveal ? "Hide password" : "Show password");
    });
  });

  // Smart login prompt modal for logged-out Save / My Future actions
  const promptLinks = [...document.querySelectorAll("[data-auth-prompt]")];
  if (promptLinks.length) {
    const backdrop = document.createElement("div");
    backdrop.className = "auth-modal-backdrop";
    backdrop.hidden = true;
    backdrop.setAttribute("role", "dialog");
    backdrop.setAttribute("aria-modal", "true");
    backdrop.innerHTML = `
      <div class="auth-modal-dialog">
        <div class="auth-prompt-icon" aria-hidden="true">✦</div>
        <span class="kicker">PERSONAL ACCOUNT FEATURE</span>
        <h3 id="ampTitle"></h3>
        <p class="muted-text" id="ampSub"></p>
        <div class="prompt-actions-stack">
          <a class="hero-btn-primary button-full" style="justify-content:center;" id="ampSignIn" href="/login">Sign in →</a>
          <a class="hero-btn-secondary button-full" style="justify-content:center;" id="ampRegister" href="/register">Create free account</a>
          <button type="button" class="button button-ghost button-full" style="justify-content:center;" id="ampClose">Continue exploring</button>
        </div>
      </div>
    `;
    document.body.appendChild(backdrop);

    const closeModal = () => { backdrop.hidden = true; };
    backdrop.querySelector("#ampClose").addEventListener("click", closeModal);
    backdrop.addEventListener("click", (e) => { if (e.target === backdrop) closeModal(); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !backdrop.hidden) closeModal(); });

    promptLinks.forEach((link) => {
      link.addEventListener("click", async (e) => {
        if (e.metaKey || e.ctrlKey || e.shiftKey) return;
        e.preventDefault();
        const promptHref = link.dataset.promptHref || link.getAttribute("href") || "/auth/prompt";
        // Persist pending save action cleanly on the server before showing prompt buttons
        try { await fetch(promptHref, { credentials: "same-origin" }); } catch (_err) { /* ignore */ }
        const parsed = new URL(promptHref, window.location.origin);
        const intent = parsed.searchParams.get("intent") || "my_future";
        const nextPath = parsed.searchParams.get("next") || window.location.pathname;
        backdrop.querySelector("#ampTitle").textContent = link.dataset.promptTitle || "Save to My Future Space.";
        backdrop.querySelector("#ampSub").textContent = link.dataset.promptSubtitle || "Sign in to save your discoveries and return anytime.";
        backdrop.querySelector("#ampSignIn").href = link.dataset.loginUrl || `/login?intent=${encodeURIComponent(intent)}&next=${encodeURIComponent(nextPath)}`;
        backdrop.querySelector("#ampRegister").href = link.dataset.registerUrl || `/register?intent=${encodeURIComponent(intent)}&next=${encodeURIComponent(nextPath)}`;
        backdrop.hidden = false;
      });
    });
  }

  // Mobile college filter drawer toggle
  const filterToggle = document.getElementById("toggleCollegeFilters");
  const filterSidebar = document.getElementById("collegeFilterSidebar");
  if (filterToggle && filterSidebar) {
    filterToggle.addEventListener("click", () => {
      const open = filterSidebar.classList.toggle("is-open");
      filterToggle.setAttribute("aria-expanded", String(open));
      const activeCount = Number(filterToggle.dataset.activeCount || "0");
      const activeSuffix = activeCount > 0 ? ` (${activeCount} active)` : "";
      filterToggle.textContent = open
        ? `Hide Search & Filter Options${activeSuffix} ▴`
        : `Open Search & Filter Options${activeSuffix} ▾`;
    });
  }

  // Delegated click for college/course cards (works across AJAX pagination updates too)
  document.addEventListener("click", (e) => {
    const card = e.target.closest("[data-card-href]");
    if (!card) return;
    if (e.target.closest("a, button, form, input, select")) return;
    const href = card.dataset.cardHref;
    if (href) window.location.href = href;
  });

  // Smooth scroll from Spotlight "Browse All Colleges ↓" to directory
  document.querySelectorAll(".js-scroll-to-directory").forEach((link) => {
    link.addEventListener("click", (e) => {
      const target = document.getElementById("all-colleges-directory");
      if (!target) return;
      e.preventDefault();
      target.scrollIntoView({ behavior: prefersReduced ? "auto" : "smooth", block: "start" });
    });
  });

  // Mobile Spotlight horizontal scroll-snap indicator dots
  const spotlightRow = document.querySelector(".spotlight-scroll-row");
  const spotlightDots = [...document.querySelectorAll(".spotlight-dot")];
  if (spotlightRow && spotlightDots.length > 1) {
    spotlightRow.addEventListener("scroll", () => {
      const card = spotlightRow.querySelector(".spotlight-card");
      if (!card) return;
      const stepW = card.offsetWidth + 12;
      const idx = Math.max(0, Math.min(spotlightDots.length - 1, Math.round(spotlightRow.scrollLeft / stepW)));
      spotlightDots.forEach((d, i) => d.classList.toggle("active", i === idx));
    }, { passive: true });
  }

  // No-jump AJAX pagination & filter updates on /colleges (preserves scroll position & Back/Forward)
  const resultsContainer = document.getElementById("collegeResultsContainer");
  const directoryAnchor = document.getElementById("all-colleges-directory");
  const filterForm = document.getElementById("collegeFilterForm");

  const keepDirectoryInView = () => {
    if (!directoryAnchor) return;
    const rect = directoryAnchor.getBoundingClientRect();
    // Keep visitor anchored cleanly at #all-colleges-directory without jumping to top of page
    if (rect.top < 74 || rect.top > window.innerHeight * 0.55) {
      directoryAnchor.scrollIntoView({ behavior: prefersReduced ? "auto" : "smooth", block: "start" });
    }
  };

  const loadDirectoryFragment = async (rawHref, { pushHistory = true } = {}) => {
    if (!resultsContainer) return false;
    try {
      const urlObj = new URL(rawHref, window.location.origin);
      urlObj.hash = "";
      const cleanUrl = urlObj.pathname + urlObj.search;
      urlObj.searchParams.set("partial", "1");
      resultsContainer.classList.add("is-loading-results");

      const resp = await fetch(urlObj.pathname + urlObj.search, {
        headers: { "X-Requested-With": "fetch" }
      });
      if (!resp.ok) return false;
      const html = await resp.text();
      resultsContainer.innerHTML = html;
      resultsContainer.classList.remove("is-loading-results");

      if (pushHistory && window.history && window.history.pushState) {
        window.history.pushState({ collegesUrl: cleanUrl }, "", cleanUrl);
      }
      if (window.COLLEGENTRALiveRefresh && window.COLLEGENTRALiveRefresh.check) {
        window.COLLEGENTRALiveRefresh.check();
      }
      keepDirectoryInView();
      return true;
    } catch (_err) {
      resultsContainer.classList.remove("is-loading-results");
      return false;
    }
  };

  if (resultsContainer) {
    resultsContainer.addEventListener("click", async (e) => {
      const link = e.target.closest(".pagination a.page-num, a.js-reset-directory-filters");
      if (!link) return;
      e.preventDefault();
      const ok = await loadDirectoryFragment(link.href, { pushHistory: true });
      if (!ok) window.location.href = link.href;
    });

    if (filterForm) {
      filterForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const fd = new FormData(filterForm);
        const params = new URLSearchParams();
        for (const [k, v] of fd.entries()) {
          const val = String(v).trim();
          if (val) params.set(k, val);
        }
        const qs = params.toString();
        const nextUrl = filterForm.getAttribute("action") + (qs ? `?${qs}` : "");
        if (window.COLLEGENTRAAnalytics && window.COLLEGENTRAAnalytics.trackDirectoryQuery) {
          window.COLLEGENTRAAnalytics.trackDirectoryQuery("college", fd);
        }
        const sidebar = document.getElementById("collegeFilterSidebar");
        const toggleBtn = document.getElementById("toggleCollegeFilters");
        if (sidebar && sidebar.classList.contains("is-open")) {
          sidebar.classList.remove("is-open");
          toggleBtn?.setAttribute("aria-expanded", "false");
        }
        const ok = await loadDirectoryFragment(nextUrl, { pushHistory: true });
        if (!ok) window.location.href = nextUrl + "#all-colleges-directory";
      });
    }

    window.addEventListener("popstate", () => {
      if (window.location.pathname === "/colleges") {
        loadDirectoryFragment(window.location.href, { pushHistory: false });
      }
    });
  }

  // Live autocomplete search suggestions on College Directory
  const searchInput = document.getElementById("collegeSearchInput");
  const suggestMenu = document.getElementById("collegeSuggestMenu");
  if (searchInput && suggestMenu) {
    let suggestTimer = null;
    searchInput.addEventListener("input", () => {
      clearTimeout(suggestTimer);
      const val = searchInput.value.trim();
      if (val.length < 2) {
        suggestMenu.hidden = true;
        suggestMenu.replaceChildren();
        return;
      }
      suggestTimer = setTimeout(async () => {
        try {
          const resp = await fetch(`/api/colleges/suggest?q=${encodeURIComponent(val)}`);
          if (!resp.ok) return;
          const payload = await resp.json();
          const list = payload.suggestions || [];
          suggestMenu.replaceChildren();
          if (!list.length) {
            suggestMenu.hidden = true;
            return;
          }
          list.forEach((item) => {
            const link = document.createElement("a");
            link.className = "search-suggest-item";
            link.href = item.url;
            const title = document.createElement("b");
            title.textContent = item.label;
            const sub = document.createElement("small");
            sub.textContent = item.sub || "";
            link.append(title, sub);
            suggestMenu.append(link);
          });
          suggestMenu.hidden = false;
        } catch (_err) {
          suggestMenu.hidden = true;
        }
      }, 220);
    });
    document.addEventListener("click", (e) => {
      if (!e.target.closest(".suggest-field-wrap")) {
        suggestMenu.hidden = true;
      }
    });
  }

  // Smooth A-I section accordions on College Detail pages
  document.querySelectorAll("[data-accordion-target]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = document.getElementById(btn.dataset.accordionTarget);
      if (!target) return;
      const isExpanded = btn.getAttribute("aria-expanded") === "true";
      btn.setAttribute("aria-expanded", String(!isExpanded));
      target.hidden = isExpanded;
    });
  });
});
