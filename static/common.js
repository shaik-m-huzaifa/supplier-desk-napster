/* Shared helpers for the Supplier Desk pages. */
(function () {
  "use strict";

  const SDK_URL = "https://unpkg.com/@touchcastllc/napster-companion-api@2.0.0/lib/index.standalone.js";
  const STATUS_LABELS = {
    received: "Received", approved: "Approved", scheduled: "Scheduled",
    paid: "Paid", rejected: "Rejected", on_hold: "On hold",
  };

  function esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, (c) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    })[c]);
  }

  async function api(path, { method = "GET", body, session } = {}) {
    const headers = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (session) headers["X-Session-Id"] = session;
    const res = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
    let data = null;
    try { data = await res.json(); } catch (_) { /* empty body */ }
    if (!res.ok) {
      const err = new Error((data && (data.detail || data.error)) || `Request failed (${res.status})`);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  function stamp(status, extra = "") {
    return `<span class="stamp ${extra}" data-status="${esc(status)}">${esc(STATUS_LABELS[status] || status)}</span>`;
  }

  function timeAgo(iso) {
    if (!iso) return "";
    const secs = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
    if (secs < 45) return "just now";
    if (secs < 3600) return `${Math.round(secs / 60)} min ago`;
    if (secs < 86400) return `${Math.round(secs / 3600)} h ago`;
    const days = Math.round(secs / 86400);
    return days === 1 ? "yesterday" : `${days} days ago`;
  }

  function flash(el) {
    if (!el) return;
    el.classList.remove("flash");
    void el.offsetWidth; // restart the animation
    el.classList.add("flash");
    setTimeout(() => el.classList.remove("flash"), 2700);
  }

  const store = {
    get(key) { try { return sessionStorage.getItem(key); } catch (_) { return null; } },
    set(key, value) { try { sessionStorage.setItem(key, value); } catch (_) { /* private mode */ } },
    remove(key) { try { sessionStorage.removeItem(key); } catch (_) { /* private mode */ } },
  };

  /** Run fn now and every ms milliseconds while the tab is visible. */
  function poll(fn, ms) {
    let timer = null;
    let running = false;
    const tick = async () => {
      if (running) return;
      running = true;
      try { await fn(); } catch (e) { console.warn(e); } finally { running = false; }
    };
    const start = () => { if (!timer) { tick(); timer = setInterval(tick, ms); } };
    const stop = () => { clearInterval(timer); timer = null; };
    document.addEventListener("visibilitychange", () => (document.hidden ? stop() : start()));
    start();
    return { stop, now: tick };
  }

  function loadSdk() {
    if (window.napsterCompanionApiSDK) return Promise.resolve(window.napsterCompanionApiSDK);
    return new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = SDK_URL;
      s.async = true;
      s.onload = () => (window.napsterCompanionApiSDK ? resolve(window.napsterCompanionApiSDK) : reject(new Error("SDK missing")));
      s.onerror = () => reject(new Error("Could not load the Napster SDK"));
      document.head.appendChild(s);
    });
  }

  function renderOffline(stage, opts, title, message) {
    stage.innerHTML = `
      <div class="agent-offline" role="status">
        <div class="monogram" aria-hidden="true">${esc(opts.initials)}</div>
        <strong>${esc(opts.name)}</strong>
        <span>${esc(title)}</span>
        <span class="small">${esc(message)}</span>
      </div>`;
  }

  /**
   * Mount a Napster video agent in `container`, or a clear "agent not connected"
   * panel when Napster isn't configured. Context is sent once per session.
   */
  async function mountAgent(opts) {
    const stage = opts.container.querySelector(".agent-stage");
    const statusEl = opts.container.querySelector(".agent-status");
    const setStatus = (text) => { if (statusEl) statusEl.textContent = text; };

    let cfg = { napster: {}, photos: {} };
    try { cfg = await api("/api/config"); } catch (_) { /* treat as offline */ }
    if (!cfg.napster[opts.role]) {
      renderOffline(stage, opts, "Agent not connected",
        "The Napster video agent isn't configured on this deployment. Everything else on this page works.");
      setStatus("Video agent offline");
      return null;
    }

    let sdk;
    try { sdk = await loadSdk(); } catch (e) {
      renderOffline(stage, opts, "Agent not connected", "The video agent library could not be loaded. Check your connection and reload.");
      setStatus("Video agent offline");
      return null;
    }

    stage.innerHTML = "";
    let controller = null;
    let contextSent = false;
    let attempts = 0;
    const instance = () => (controller && typeof controller.getInstance === "function" ? controller.getInstance() : controller);

    const sendContext = () => {
      if (contextSent) return;
      const inst = instance();
      if (!inst || typeof inst.sendCommand !== "function") {
        if (attempts++ < 30) setTimeout(sendContext, 300);
        return;
      }
      inst.sendCommand({ type: "send_message", data: { text: opts.context(), role: "system", trigger_response: true } });
      contextSent = true;
    };

    const options = {
      layout: { type: "inline", mountContainer: stage },
      button: { enabled: true, label: opts.buttonLabel, description: opts.buttonDescription },
      style: { view: "rectangle", accentColor: opts.accent || "#1f4e79" },
      onAvatarReady(ready) {
        setStatus(ready ? `${opts.name} is listening` : `Connecting to ${opts.name}…`);
        if (ready) sendContext();
      },
      onSessionStatusChange(status) {
        if (status === "entry") { contextSent = false; attempts = 0; setStatus(`Press the button to talk to ${opts.name}`); }
        else if (status === "permissionBlocked" || status === "permissionDismissed") setStatus("Microphone access is needed to talk.");
        else if (status === "loading") setStatus(`Connecting to ${opts.name}…`);
      },
      onError(err) {
        console.warn("Napster error", err);
        setStatus(`Video agent error: ${(err && (err.message || err.type)) || "unknown"}`);
      },
    };
    if (cfg.photos[opts.role]) options.agent = { photoUrl: cfg.photos[opts.role] };

    try {
      controller = await sdk.init(async () => {
        const r = await api("/api/napster/token", { method: "POST", body: { agent: opts.role }, session: opts.session && opts.session() });
        return r.token;
      }, options);
      setStatus(`Press the button to talk to ${opts.name}`);
    } catch (e) {
      console.warn(e);
      renderOffline(stage, opts, "Agent not connected", e.message || "The video agent failed to start.");
      setStatus("Video agent offline");
    }
    return controller;
  }

  window.SD = { esc, api, stamp, timeAgo, flash, store, poll, mountAgent, STATUS_LABELS };
})();
