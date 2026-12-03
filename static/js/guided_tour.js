/* COLLEGENTRA Smart Onboarding 2.0: OnboardingManager + GuidedTourManager */
(function () {
  var TOUR_STORAGE_KEY = "collegentra_tour_v1";

  var TOUR_STEPS = [
    {
      title: "Discover Your Options",
      path: "/discover",
      selector: ".wizard-card, main h1",
      text: "COLLEGENTRA helps Class 10, Class 12 students and parents understand degrees, courses, fees and colleges step by step. Answer 5 short questions here to get started.",
      example: "Example: Choose 'Engineering & Technology', pick your preferred state, and click Next to see matching courses and colleges."
    },
    {
      title: "Explore Degrees",
      path: "/degrees",
      selector: ".degree-grid, .cards-grid-3, main h1",
      text: "Understand what degrees like B.Tech, B.Sc, BBA, BCA and B.Des mean after Class 10 or Class 12 before choosing a branch.",
      example: "Example: B.Tech is a 4-year engineering degree, while BBA (3 years) focuses on business and management."
    },
    {
      title: "Explore Courses & Subjects",
      path: "/courses",
      selector: ".search-bar-panel, .courses-grid, main h1",
      text: "See what students actually study in each course, including core subjects, specialisations and practical lab work.",
      example: "Example: Click 'Computer Science' to see programming subjects, real projects and whether maths is required."
    },
    {
      title: "Explore Career Paths",
      path: "/careers",
      selector: ".cards-grid-3, .cards-grid-2, main h1",
      text: "Discover how each course connects to real jobs, industries and higher study opportunities after graduation.",
      example: "Example: Open 'Software Engineer' or 'Data Analyst' to see which courses lead there and what skills matter."
    },
    {
      title: "Discover Colleges Across India",
      path: "/colleges",
      selector: ".filter-sidebar, .featured-cards-grid, #all-colleges-directory, main h1",
      text: "Search colleges by name, state, district, department, entrance exam or annual tuition budget. Tier 1, Tier 2 and Tier 3 help you understand recognition and demand.",
      example: "Example: Looking for an engineering college in Andhra Pradesh? Choose your state, select Engineering and explore matching colleges."
    },
    {
      title: "Understand College Profiles",
      path: "/colleges/bits-pilani-pilani-campus",
      selector: "#sec-fees, .profile-section-card, main h1",
      text: "Every college profile separates verified facts clearly: location, courses, Annual Tuition Fee, NIRF rankings, entrance exams, placements and scholarships.",
      example: "Example: 'Median Placement Salary' is the middle salary figure—half of placed students earned above it and half below."
    },
    {
      title: "Compare Colleges Side by Side",
      path: "/compare/colleges",
      selector: ".search-bar-panel, .compare-table, main h1",
      text: "Select 2 to 4 colleges to compare their fees, location, courses, accreditation and placements side by side before deciding.",
      example: "Example: Compare two shortlisted universities together to check which fits your yearly budget and preferred branch."
    },
    {
      title: "Admissions & Entrance Guide",
      path: "/admissions",
      selector: ".cards-grid-3, main h1",
      text: "Find out which entrance exam is needed, who can apply, and open official counselling and application websites safely.",
      example: "Example: Check whether a college accepts JEE Main, EAPCET, BITSAT or Class 12 merit before applying."
    },
    {
      title: "Ask COLLEGENTRA AI Guide",
      path: "/ai-guide",
      selector: ".ai-chat-card, main h1",
      text: "Have a doubt in your own words? Ask our AI Guide at any time for clear, beginner-friendly explanations.",
      example: "Try asking: 'Which college is suitable for my budget?' or 'What is the difference between B.Tech CSE and AI & ML?'"
    },
    {
      title: "My Future (Save When Ready)",
      path: "/",
      selector: "header .nav-cta",
      text: "Save favourite colleges, courses and comparisons in My Future. Signing in is optional and only needed when you want to keep your saved list.",
      example: "Click 'My Future' in the top bar whenever you want to revisit your shortlisted colleges."
    }
  ];

  var loadState = function () {
    try {
      var raw = window.localStorage.getItem(TOUR_STORAGE_KEY);
      return raw ? JSON.parse(raw) : {};
    } catch (_e) {
      return {};
    }
  };

  var saveState = function (next) {
    try {
      window.localStorage.setItem(TOUR_STORAGE_KEY, JSON.stringify(next));
    } catch (_e) {}
  };

  var highlightedEl = null;
  var tourCardEl = null;
  var welcomeBannerEl = null;

  var isReducedMotion = function () {
    return (
      document.documentElement.classList.contains("reduce-motion") ||
      (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches)
    );
  };

  var clearHighlight = function () {
    if (highlightedEl) {
      highlightedEl.classList.remove("tour-highlight-target");
      highlightedEl = null;
    }
  };

  var syncResumeButtons = function () {
    var st = loadState();
    var canResume = typeof st.pausedStep === "number" && !st.completed;
    document.querySelectorAll(".js-resume-tour").forEach(function (btn) {
      btn.hidden = !canResume;
      var labelEl = btn.querySelector("[data-resume-step-label]");
      if (labelEl && canResume) {
        labelEl.textContent = "Step " + (st.pausedStep + 1) + " of " + TOUR_STEPS.length;
      }
    });
  };

  var closeTour = function (markStatus) {
    var st = loadState();
    clearHighlight();
    if (tourCardEl) {
      tourCardEl.remove();
      tourCardEl = null;
    }
    if (markStatus === "completed") {
      saveState({ active: false, step: 0, completed: true, dismissed: false });
      if (window.COLLEGENTRAAnalytics && window.COLLEGENTRAAnalytics.track) {
        window.COLLEGENTRAAnalytics.track("tutorial_complete", {
          tutorial_name: "collegentra_beginner_tour",
          completion_status: "completed"
        });
      }
    } else if (markStatus === "paused") {
      var pausedIdx = typeof st.step === "number" ? st.step : 0;
      saveState({ active: false, step: pausedIdx, pausedStep: pausedIdx, dismissed: true });
    } else if (markStatus) {
      saveState({ active: false, step: 0, [markStatus]: true });
    }
    syncResumeButtons();
  };

  var findTarget = function (selectorList) {
    var parts = selectorList.split(",");
    for (var i = 0; i < parts.length; i++) {
      var el = document.querySelector(parts[i].trim());
      if (el && el.offsetParent !== null) return el;
    }
    return document.querySelector("main h1, header .brand");
  };

  var positionCardNearTarget = function (card, target) {
    if (window.innerWidth <= 720 || !target) {
      card.style.left = "";
      card.style.top = "";
      return;
    }
    var rect = target.getBoundingClientRect();
    var cardW = Math.min(410, window.innerWidth - 32);
    var left = Math.max(16, Math.min(rect.left, window.innerWidth - cardW - 16));
    var top = rect.bottom + 14;
    if (top + 290 > window.innerHeight) {
      top = Math.max(84, rect.top - 290);
    }
    card.style.left = left + "px";
    card.style.top = top + "px";
  };

  var showStep = function (idx) {
    var safeIdx = Math.max(0, Math.min(idx, TOUR_STEPS.length - 1));
    if (safeIdx === 0 && window.COLLEGENTRAAnalytics && window.COLLEGENTRAAnalytics.track) {
      window.COLLEGENTRAAnalytics.track(
        "tutorial_begin",
        { tutorial_name: "collegentra_beginner_tour", completion_status: "started" },
        "tutorial_begin_session"
      );
    }
    var step = TOUR_STEPS[safeIdx];
    var currentPath = window.location.pathname || "/";
    if (step.path !== currentPath) {
      saveState({ active: true, step: safeIdx, pausedStep: safeIdx });
      window.location.href = step.path;
      return;
    }

    saveState({ active: true, step: safeIdx, pausedStep: safeIdx });
    clearHighlight();
    if (welcomeBannerEl) {
      welcomeBannerEl.remove();
      welcomeBannerEl = null;
    }

    var target = findTarget(step.selector);
    if (target) {
      target.classList.add("tour-highlight-target");
      highlightedEl = target;
      target.scrollIntoView({ behavior: isReducedMotion() ? "auto" : "smooth", block: "center" });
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
    var topRow = document.createElement("div");
    topRow.className = "tour-popover-top";
    var counter = document.createElement("span");
    counter.className = "tour-progress-badge";
    counter.textContent = "Step " + (safeIdx + 1) + " of " + TOUR_STEPS.length;
    var closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "tour-close-x";
    closeBtn.setAttribute("aria-label", "Close guided tour");
    closeBtn.textContent = "✕";
    closeBtn.addEventListener("click", function () { closeTour("paused"); });
    topRow.append(counter, closeBtn);

    var barTrack = document.createElement("div");
    barTrack.className = "tour-progress-track";
    var barFill = document.createElement("div");
    barFill.className = "tour-progress-fill";
    barFill.style.width = Math.round(((safeIdx + 1) / TOUR_STEPS.length) * 100) + "%";
    barTrack.appendChild(barFill);

    var h3 = document.createElement("h3");
    h3.id = "tourStepTitle";
    h3.textContent = step.title;

    var p = document.createElement("p");
    p.id = "tourStepBody";
    p.textContent = step.text;

    var exBox = document.createElement("div");
    exBox.className = "tour-example-box";
    exBox.textContent = step.example;

    var actions = document.createElement("div");
    actions.className = "tour-popover-actions";

    var leftBtns = document.createElement("div");
    leftBtns.style.display = "flex";
    leftBtns.style.gap = "8px";

    if (safeIdx > 0) {
      var backBtn = document.createElement("button");
      backBtn.type = "button";
      backBtn.className = "button button-ghost btn-sm";
      backBtn.textContent = "← Previous";
      backBtn.addEventListener("click", function () { showStep(safeIdx - 1); });
      leftBtns.appendChild(backBtn);
    }
    var skipBtn = document.createElement("button");
    skipBtn.type = "button";
    skipBtn.className = "button button-ghost btn-sm";
    skipBtn.textContent = "Skip";
    skipBtn.addEventListener("click", function () { closeTour("paused"); });
    leftBtns.appendChild(skipBtn);

    var nextBtn = document.createElement("button");
    nextBtn.type = "button";
    nextBtn.className = "button button-amber btn-sm";
    nextBtn.textContent = safeIdx === TOUR_STEPS.length - 1 ? "Finish Tour ✓" : "Next →";
    nextBtn.addEventListener("click", function () {
      if (safeIdx === TOUR_STEPS.length - 1) {
        closeTour("completed");
      } else {
        showStep(safeIdx + 1);
      }
    });

    actions.append(leftBtns, nextBtn);
    tourCardEl.append(topRow, barTrack, h3, p, exBox, actions);
    requestAnimationFrame(function () { positionCardNearTarget(tourCardEl, target); });
    nextBtn.focus();
  };

  var showFirstVisitWelcome = function () {
    if (welcomeBannerEl || tourCardEl) return;
    var banner = document.createElement("aside");
    banner.className = "tour-welcome-toast";
    banner.id = "tourWelcomeToast";
    banner.setAttribute("role", "dialog");
    banner.setAttribute("aria-label", "Welcome to COLLEGENTRA");

    var headRow = document.createElement("div");
    headRow.className = "tour-popover-top";
    var badge = document.createElement("span");
    badge.className = "tour-progress-badge";
    badge.textContent = "SMART GUIDE";
    var closeX = document.createElement("button");
    closeX.type = "button";
    closeX.className = "tour-close-x";
    closeX.setAttribute("aria-label", "Close welcome message");
    closeX.textContent = "✕";
    closeX.addEventListener("click", function () {
      saveState({ active: false, dismissed: true });
      banner.remove();
      welcomeBannerEl = null;
    });
    headRow.append(badge, closeX);

    var title = document.createElement("h3");
    title.textContent = "Welcome to COLLEGENTRA!";
    var note = document.createElement("p");
    note.textContent = "Your education journey starts here. Let's help you understand your options, explore colleges and make confident decisions.";

    var langBox = document.createElement("div");
    langBox.className = "welcome-lang-box notranslate";
    langBox.setAttribute("translate", "no");
    var langPrompt = document.createElement("span");
    langPrompt.className = "welcome-lang-label";
    langPrompt.textContent = "What language would you prefer to explore COLLEGENTRA in?";
    var langGrid = document.createElement("div");
    langGrid.className = "welcome-lang-grid";

    var langs = window.COLLEGENTRALang ? window.COLLEGENTRALang.LANGUAGES : [
      { code: "en", label: "English" },
      { code: "te", label: "తెలుగు – Telugu" },
      { code: "hi", label: "हिन्दी – Hindi" },
      { code: "ta", label: "தமிழ் – Tamil" },
      { code: "kn", label: "ಕನ್ನಡ – Kannada" },
      { code: "ml", label: "മലയാളം – Malayalam" }
    ];
    var currentCode = window.COLLEGENTRALang ? window.COLLEGENTRALang.loadPrefs().lang : "en";
    langs.forEach(function (l) {
      var pill = document.createElement("button");
      pill.type = "button";
      pill.className = "lang-pill-btn" + (l.code === currentCode ? " is-active" : "");
      pill.setAttribute("data-set-lang", l.code);
      pill.setAttribute("aria-pressed", String(l.code === currentCode));
      pill.textContent = l.label;
      langGrid.appendChild(pill);
    });
    langBox.append(langPrompt, langGrid);

    var btns = document.createElement("div");
    btns.className = "tour-welcome-actions";
    var startBtn = document.createElement("button");
    startBtn.type = "button";
    startBtn.className = "button button-amber btn-sm";
    startBtn.textContent = "Start Guided Tour";
    startBtn.addEventListener("click", function () { showStep(0); });

    var exploreBtn = document.createElement("button");
    exploreBtn.type = "button";
    exploreBtn.className = "button button-ghost btn-sm";
    exploreBtn.textContent = "Explore on My Own";
    exploreBtn.addEventListener("click", function () {
      saveState({ active: false, dismissed: true });
      banner.remove();
      welcomeBannerEl = null;
    });

    btns.append(startBtn, exploreBtn);
    banner.append(headRow, title, note, langBox, btns);
    document.body.appendChild(banner);
    welcomeBannerEl = banner;
  };

  window.COLLEGENTRATour = {
    start: function () { showStep(0); },
    restart: function () { showStep(0); },
    resume: function () {
      var st = loadState();
      var idx = typeof st.pausedStep === "number" ? st.pausedStep : 0;
      showStep(idx);
    },
    close: closeTour,
    getState: loadState
  };

  document.addEventListener("DOMContentLoaded", function () {
    var state = loadState();
    syncResumeButtons();
    if (state.active && typeof state.step === "number") {
      showStep(state.step);
    } else if (!state.completed && !state.dismissed && window.location.pathname === "/") {
      window.setTimeout(showFirstVisitWelcome, 700);
    }

    document.querySelectorAll(".js-restart-tour").forEach(function (btn) {
      btn.addEventListener("click", function () {
        document.getElementById("globalHelpClose")?.click();
        showStep(0);
      });
    });

    document.querySelectorAll(".js-resume-tour").forEach(function (btn) {
      btn.addEventListener("click", function () {
        document.getElementById("globalHelpClose")?.click();
        window.COLLEGENTRATour.resume();
      });
    });

    document.addEventListener("keydown", function (e) {
      if (tourCardEl && e.key === "Escape") {
        closeTour("paused");
      }
    });

    // Contextual term explainer popovers (NIRF Rank, Tuition Fee, Median Salary, etc.)
    document.querySelectorAll(".term-tip-btn").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var boxId = btn.getAttribute("aria-controls");
        var box = boxId ? document.getElementById(boxId) : btn.nextElementSibling;
        if (!box) return;
        var willOpen = box.hidden;
        document.querySelectorAll(".term-tip-popover").forEach(function (p) { p.hidden = true; });
        document.querySelectorAll(".term-tip-btn").forEach(function (b) { b.setAttribute("aria-expanded", "false"); });
        box.hidden = !willOpen;
        btn.setAttribute("aria-expanded", String(willOpen));
      });
    });
  });
})();
