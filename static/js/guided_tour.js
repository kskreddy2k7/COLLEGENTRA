/* COLLEGENTRA Parent-Friendly 10-Step Cross-Page Guided Tour + Contextual Term Explainers */
(function () {
  const TOUR_STORAGE_KEY = "collegentra_tour_v1";

  const TOUR_STEPS = [
    {
      title: "Welcome to COLLEGENTRA",
      path: "/",
      selector: "header .brand",
      text: "COLLEGENTRA helps students and parents explore courses, colleges, fees, admissions and career opportunities in one place."
    },
    {
      title: "Discover Study Options",
      path: "/discover",
      selector: ".wizard-card, main h1",
      text: "Start here to explore different study options. You do not need to know which course to choose yet."
    },
    {
      title: "Understand Degrees",
      path: "/degrees",
      selector: ".degree-grid, .cards-grid-3, main h1",
      text: "Understand the different degrees available after Class 10 and Class 12, and what each one means."
    },
    {
      title: "Explore Courses & Subjects",
      path: "/courses",
      selector: ".search-bar-panel, .courses-grid, main h1",
      text: "Explore what students actually study in each course, which subjects they learn and what practical work they do."
    },
    {
      title: "Discover Career Opportunities",
      path: "/careers",
      selector: ".cards-grid-3, .cards-grid-2, main h1",
      text: "Discover what kind of jobs and career opportunities different courses can lead to."
    },
    {
      title: "Browse Colleges Across India",
      path: "/colleges",
      selector: ".college-layout, .colleges-grid, main h1",
      text: "Find important colleges across India. Compare their courses, locations, fees and admission details."
    },
    {
      title: "Compare Colleges Side by Side",
      path: "/compare/colleges",
      selector: ".search-bar-panel, .compare-table, main h1",
      text: "Select two or more colleges to compare their fees, courses, placements, scholarships and admission requirements."
    },
    {
      title: "Admissions & Counselling Guide",
      path: "/admissions",
      selector: ".cards-grid-3, main h1",
      text: "Understand which entrance examinations are needed, who is eligible and where to apply officially."
    },
    {
      title: "Ask COLLEGENTRA AI Guide",
      path: "/ai-guide",
      selector: ".ai-chat-card, main h1",
      text: "Ask questions in your own words. For example: What is B.Tech? Which course is good for my child? What is the difference between CSE and ECE?"
    },
    {
      title: "My Future (Save When Ready)",
      path: "/",
      selector: "header .nav-cta",
      text: "Sign in when you want to save favourite colleges, courses and comparisons and return to them later."
    }
  ];

  const loadState = () => {
    try {
      const raw = window.localStorage.getItem(TOUR_STORAGE_KEY);
      return raw ? JSON.parse(raw) : {};
    } catch (_e) {
      return {};
    }
  };

  const saveState = (next) => {
    try {
      window.localStorage.setItem(TOUR_STORAGE_KEY, JSON.stringify(next));
    } catch (_e) {}
  };

  let highlightedEl = null;
  let tourCardEl = null;
  let welcomeBannerEl = null;

  const clearHighlight = () => {
    if (highlightedEl) {
      highlightedEl.classList.remove("tour-highlight-target");
      highlightedEl = null;
    }
  };

  const closeTour = (markStatus) => {
    clearHighlight();
    if (tourCardEl) {
      tourCardEl.remove();
      tourCardEl = null;
    }
    if (markStatus) {
      saveState({ active: false, step: 0, [markStatus]: true });
    }
  };

  const findTarget = (selectorList) => {
    for (const sel of selectorList.split(",")) {
      const el = document.querySelector(sel.trim());
      if (el && el.offsetParent !== null) return el;
    }
    return document.querySelector("main h1, header .brand");
  };

  const positionCardNearTarget = (card, target) => {
    if (window.innerWidth <= 720 || !target) {
      card.style.left = "";
      card.style.top = "";
      return;
    }
    const rect = target.getBoundingClientRect();
    const cardW = Math.min(390, window.innerWidth - 32);
    let left = Math.max(16, Math.min(rect.left, window.innerWidth - cardW - 16));
    let top = rect.bottom + 14;
    if (top + 240 > window.innerHeight) {
      top = Math.max(84, rect.top - 230);
    }
    card.style.left = left + "px";
    card.style.top = top + "px";
  };

  const showStep = (idx) => {
    const safeIdx = Math.max(0, Math.min(idx, TOUR_STEPS.length - 1));
    const step = TOUR_STEPS[safeIdx];
    const currentPath = window.location.pathname || "/";
    if (step.path !== currentPath) {
      saveState({ active: true, step: safeIdx });
      window.location.href = step.path;
      return;
    }

    saveState({ active: true, step: safeIdx });
    clearHighlight();
    if (welcomeBannerEl) {
      welcomeBannerEl.remove();
      welcomeBannerEl = null;
    }

    const target = findTarget(step.selector);
    if (target) {
      target.classList.add("tour-highlight-target");
      highlightedEl = target;
      const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      target.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "center" });
    }

    if (!tourCardEl) {
      tourCardEl = document.createElement("aside");
      tourCardEl.className = "tour-popover-card";
      tourCardEl.setAttribute("role", "dialog");
      tourCardEl.setAttribute("aria-modal", "false");
      tourCardEl.setAttribute("aria-live", "polite");
      tourCardEl.setAttribute("aria-labelledby", "tourStepTitle");
      tourCardEl.setAttribute("aria-describedby", "tourStepBody");
      document.body.appendChild(tourCardEl);
    }

    tourCardEl.innerHTML = "";
    const topRow = document.createElement("div");
    topRow.className = "tour-popover-top";
    const counter = document.createElement("span");
    counter.className = "tour-progress-badge";
    counter.textContent = `${safeIdx + 1} of ${TOUR_STEPS.length}`;
    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "tour-close-x";
    closeBtn.setAttribute("aria-label", "Close guided tour");
    closeBtn.textContent = "✕";
    closeBtn.addEventListener("click", () => closeTour("dismissed"));
    topRow.append(counter, closeBtn);

    const h3 = document.createElement("h3");
    h3.id = "tourStepTitle";
    h3.textContent = `Step ${safeIdx + 1}: ${step.title}`;

    const p = document.createElement("p");
    p.id = "tourStepBody";
    p.textContent = step.text;

    const actions = document.createElement("div");
    actions.className = "tour-popover-actions";

    const leftBtns = document.createElement("div");
    leftBtns.style.display = "flex";
    leftBtns.style.gap = "8px";

    if (safeIdx > 0) {
      const backBtn = document.createElement("button");
      backBtn.type = "button";
      backBtn.className = "button button-ghost btn-sm";
      backBtn.textContent = "← Back";
      backBtn.addEventListener("click", () => showStep(safeIdx - 1));
      leftBtns.appendChild(backBtn);
    }
    const skipBtn = document.createElement("button");
    skipBtn.type = "button";
    skipBtn.className = "button button-ghost btn-sm";
    skipBtn.textContent = "Skip";
    skipBtn.addEventListener("click", () => closeTour("dismissed"));
    leftBtns.appendChild(skipBtn);

    const nextBtn = document.createElement("button");
    nextBtn.type = "button";
    nextBtn.className = "button button-amber btn-sm";
    nextBtn.textContent = safeIdx === TOUR_STEPS.length - 1 ? "Finish Tour ✓" : "Next →";
    nextBtn.addEventListener("click", () => {
      if (safeIdx === TOUR_STEPS.length - 1) {
        closeTour("completed");
      } else {
        showStep(safeIdx + 1);
      }
    });

    actions.append(leftBtns, nextBtn);
    tourCardEl.append(topRow, h3, p, actions);
    requestAnimationFrame(() => positionCardNearTarget(tourCardEl, target));
    nextBtn.focus();
  };

  const showFirstVisitWelcome = () => {
    if (welcomeBannerEl || tourCardEl) return;
    const banner = document.createElement("aside");
    banner.className = "tour-welcome-toast";
    banner.id = "tourWelcomeToast";
    banner.setAttribute("role", "region");
    banner.setAttribute("aria-label", "Website guided tour invitation");

    const title = document.createElement("h3");
    title.textContent = "Let us show you around COLLEGENTRA";
    const note = document.createElement("p");
    note.textContent = "New to COLLEGENTRA? Take a 1-minute tour. Not sure where to start? Take this simple tour to understand how to find the right course and college.";

    const btns = document.createElement("div");
    btns.className = "tour-welcome-actions";
    const startBtn = document.createElement("button");
    startBtn.type = "button";
    startBtn.className = "button button-amber btn-sm";
    startBtn.textContent = "Start the tour";
    startBtn.addEventListener("click", () => showStep(0));

    const skipBtn = document.createElement("button");
    skipBtn.type = "button";
    skipBtn.className = "button button-ghost btn-sm";
    skipBtn.textContent = "Skip for now";
    skipBtn.addEventListener("click", () => {
      saveState({ active: false, dismissed: true });
      banner.remove();
      welcomeBannerEl = null;
    });

    btns.append(startBtn, skipBtn);
    banner.append(title, note, btns);
    document.body.appendChild(banner);
    welcomeBannerEl = banner;
  };

  document.addEventListener("DOMContentLoaded", () => {
    const state = loadState();
    if (state.active && typeof state.step === "number") {
      showStep(state.step);
    } else if (!state.completed && !state.dismissed && window.location.pathname === "/") {
      // Gentle delayed non-blocking prompt after initial paint
      window.setTimeout(showFirstVisitWelcome, 900);
    }

    document.querySelectorAll(".js-restart-tour").forEach((btn) => {
      btn.addEventListener("click", () => {
        // Close support panel if open
        document.getElementById("globalHelpClose")?.click();
        showStep(0);
      });
    });

    document.addEventListener("keydown", (e) => {
      if (!tourCardEl) return;
      if (e.key === "Escape") {
        closeTour("dismissed");
      }
    });

    // Contextual term explainer popovers (NIRF Rank, Tuition Fee, Median Salary, etc.)
    document.querySelectorAll(".term-tip-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const boxId = btn.getAttribute("aria-controls");
        const box = boxId ? document.getElementById(boxId) : btn.nextElementSibling;
        if (!box) return;
        const willOpen = box.hidden;
        document.querySelectorAll(".term-tip-popover").forEach((p) => { p.hidden = true; });
        document.querySelectorAll(".term-tip-btn").forEach((b) => b.setAttribute("aria-expanded", "false"));
        box.hidden = !willOpen;
        btn.setAttribute("aria-expanded", String(willOpen));
      });
    });
  });
})();
