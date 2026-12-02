/* COLLEGENTRA Live Public-Data Polling (no forced full-page reload) */
(function () {
  var POLL_INTERVAL_MS = 300000;
  var currentVersion = null;
  var pollTimer = null;

  function updateStampText(labelText) {
    if (!labelText) return;
    document.querySelectorAll('[data-freshness-label]').forEach(function (el) {
      el.textContent = 'Information last updated: ' + labelText;
    });
  }

  function applyUpdatedCollegeCounts(data) {
    if (!data || !data.counts) return;
    document.querySelectorAll('[data-live-college-total]').forEach(function (el) {
      if (typeof data.counts.colleges === 'number') {
        el.textContent = String(data.counts.colleges);
      }
    });
  }

  function refreshFeaturedPreviewInPlace() {
    var container = document.querySelector('[data-live-featured-grid]');
    if (!container || typeof fetch !== 'function') return Promise.resolve();
    return fetch('/api/public-data/colleges')
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (payload) {
        if (!payload || !Array.isArray(payload.records)) return;
        var byId = Object.create(null);
        payload.records.forEach(function (rec) {
          if (rec && rec.college_id) byId[rec.college_id] = rec;
        });
        container.querySelectorAll('[data-college-id]').forEach(function (card) {
          var rec = byId[card.getAttribute('data-college-id')];
          if (!rec) return;
          var verBadge = card.querySelector('[data-live-verif]');
          if (verBadge && rec.verification_status) {
            verBadge.textContent = rec.verification_status;
          }
          var reasonEl = card.querySelector('[data-live-reason]');
          if (reasonEl && rec.featured_reason) {
            reasonEl.textContent = rec.featured_reason;
          }
        });
      })
      .catch(function () {});
  }

  function checkLiveStatus() {
    if (document.hidden || typeof fetch !== 'function') return;
    fetch('/api/public-data/status')
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (status) {
        if (!status) return;
        if (status.display_updated) {
          updateStampText(status.display_updated);
        }
        applyUpdatedCollegeCounts(status);
        if (currentVersion && status.version && status.version !== currentVersion) {
          currentVersion = status.version;
          refreshFeaturedPreviewInPlace();
        } else if (!currentVersion && status.version) {
          currentVersion = status.version;
        }
      })
      .catch(function () {});
  }

  function initLiveRefresh() {
    if (pollTimer) return;
    // Defer initial status check slightly after hydration so LCP/FCP are untouched
    window.setTimeout(checkLiveStatus, 4500);
    pollTimer = window.setInterval(checkLiveStatus, POLL_INTERVAL_MS);
    document.addEventListener('visibilitychange', function () {
      if (!document.hidden) checkLiveStatus();
    });
  }

  window.COLLEGENTRALiveRefresh = {
    check: checkLiveStatus,
    init: initLiveRefresh,
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initLiveRefresh);
  } else {
    initLiveRefresh();
  }
})();
