/* Navigation, sticky header scroll elevation, and accessible mobile drawer controls */
document.addEventListener("DOMContentLoaded", () => {
  const header = document.querySelector(".site-header");
  const menuToggle = document.getElementById("menuToggle");
  const menuClose = document.getElementById("menuClose");
  const mainNav = document.getElementById("mainNav");
  const backdrop = document.getElementById("mobileNavBackdrop");

  const syncScrollHeader = () => {
    if (!header) return;
    header.classList.toggle("scrolled", window.scrollY > 12);
  };
  window.addEventListener("scroll", syncScrollHeader, { passive: true });
  syncScrollHeader();

  const setDrawerState = (open) => {
    if (!mainNav) return;
    header?.classList.toggle("drawer-open", open);
    mainNav.classList.toggle("open", open);
    if (backdrop) backdrop.hidden = !open;
    document.body.style.overflow = open ? "hidden" : "";
    if (menuToggle) {
      menuToggle.setAttribute("aria-expanded", String(open));
      menuToggle.setAttribute("aria-label", open ? "Close navigation" : "Open navigation");
    }
    if (open && menuClose) {
      menuClose.focus();
    }
  };

  menuToggle?.addEventListener("click", () => {
    const isOpen = mainNav?.classList.contains("open");
    setDrawerState(!isOpen);
  });

  menuClose?.addEventListener("click", () => {
    setDrawerState(false);
    menuToggle?.focus();
  });

  backdrop?.addEventListener("click", () => {
    setDrawerState(false);
    menuToggle?.focus();
  });

  mainNav?.querySelectorAll("a").forEach((a) => {
    a.addEventListener("click", () => setDrawerState(false));
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && mainNav?.classList.contains("open")) {
      setDrawerState(false);
      menuToggle?.focus();
    }
  });
});
