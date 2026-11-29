(function () {
  "use strict";
  const { esc, api, stamp, flash, store, poll, mountAgent } = window.SD;
  const KEY = "sd.portal.session";

  const signin = document.getElementById("signin");
  const desk = document.getElementById("desk");
  const form = document.getElementById("signin-form");
  const errorEl = document.getElementById("signin-error");
  let session = store.get(KEY);
  let supplier = null;
  let poller = null;
  let lastStatuses = null;
  let lastUpdateCount = null;

  function showSignin(message) {
    store.remove(KEY);
    session = null;
    if (poller) poller.stop();
    desk.hidden = true;
    signin.hidden = false;
    errorEl.textContent = message || "";
    document.getElementById("code").focus();
  }

  function renderInvoices(invoices) {
    const tbody = document.getElementById("invoices");
    document.getElementById("inv-count").textContent = `${invoices.length} invoice${invoices.length === 1 ? "" : "s"}`;
    if (!invoices.length) {
      tbody.innerHTML = `<tr><td colspan="6" class="empty">No invoices.</td></tr>`;
      return;
    }
    const changed = new Set();
    if (lastStatuses) {
      for (const inv of invoices) {
        if (lastStatuses[inv.invoice] && lastStatuses[inv.invoice] !== inv.status) changed.add(inv.invoice);
      }
    }
    tbody.innerHTML = invoices.map((inv) => `
      <tr data-invoice="${esc(inv.invoice)}">
        <td class="nowrap"><strong>${esc(inv.invoice)}</strong><br><span class="small muted">${esc(inv.po_on_invoice || "")}</span></td>
        <td>${stamp(inv.status, changed.has(inv.invoice) ? "stamped" : "")}</td>
        <td class="num">${esc(inv.amount_display)}</td>
        <td class="nowrap">${esc(inv.payment_date || "—")}</td>
        <td class="nowrap">${esc(inv.invoice_date)}</td>
        <td class="reason">${esc(inv.reason || "")}</td>
      </tr>`).join("");
    for (const number of changed) flash(tbody.querySelector(`tr[data-invoice="${CSS.escape(number)}"]`));
    lastStatuses = Object.fromEntries(invoices.map((i) => [i.invoice, i.status]));
  }

  function renderUpdates(updates) {
    const ul = document.getElementById("updates");
    if (!updates.length) {
      ul.innerHTML = `<li class="muted">No updates yet. Anything Kaveri Motors shares with you will appear here.</li>`;
    } else {
      ul.innerHTML = updates.map((u) => `<li><time>${esc(u.date)}</time>${esc(u.fact)}</li>`).join("");
      if (lastUpdateCount !== null && updates.length > lastUpdateCount) flash(ul.firstElementChild);
    }
    lastUpdateCount = updates.length;
  }

  async function refresh() {
    try {
      const state = await api("/api/portal/state", { session });
      renderInvoices(state.invoices);
      renderUpdates(state.updates);
    } catch (e) {
      if (e.status === 401) showSignin("Your session expired. Please sign in again.");
      else throw e;
    }
  }

  function context() {
    return [
      "Portal context from Kaveri Motors' system (not typed by the user):",
      "The caller signed in to the supplier portal and is already verified.",
      `session_id: ${session}`,
      `Supplier: ${supplier.name} (${supplier.supplier_id}). Contact: ${supplier.contact}. Preferred languages: ${supplier.languages}.`,
      "Do not ask them to verify again. First call recall with this session_id and mention anything shared with them",
      `since last time, then greet ${supplier.contact} by name and ask how you can help.`,
    ].join(" ");
  }

  async function enterDesk() {
    const state = await api("/api/portal/state", { session });
    supplier = state.supplier;
    document.getElementById("supplier-name").textContent = supplier.name;
    document.getElementById("supplier-meta").textContent =
      `${supplier.supplier_id} · ${supplier.city} · Contact: ${supplier.contact}`;
    signin.hidden = true;
    desk.hidden = false;
    renderInvoices(state.invoices);
    renderUpdates(state.updates);
    poller = poll(refresh, 4000);
    mountAgent({
      container: document.getElementById("agent"),
      role: "supplier",
      name: "Asha",
      initials: "AR",
      buttonLabel: "Talk to Asha",
      buttonDescription: "Ask about your invoices and payments",
      accent: "#1f4e79",
      session: () => session,
      context,
    });
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    errorEl.textContent = "";
    const btn = form.querySelector("button");
    btn.disabled = true;
    try {
      const r = await api("/api/portal/login", {
        method: "POST",
        body: { supplier_code: form.supplier_code.value, phone_last4: form.phone_last4.value },
      });
      session = r.session_id;
      store.set(KEY, session);
      await enterDesk();
    } catch (err) {
      errorEl.textContent = err.message;
    } finally {
      btn.disabled = false;
    }
  });

  document.getElementById("use-demo").addEventListener("click", () => {
    form.supplier_code.value = "SUP-014";
    form.phone_last4.value = "2038";
    form.requestSubmit();
  });

  document.getElementById("signout").addEventListener("click", async () => {
    try { await api("/api/portal/logout", { method: "POST", session }); } catch (_) { /* ignore */ }
    store.remove(KEY);
    location.reload();
  });

  if (session) {
    enterDesk().catch(() => showSignin(""));
  } else {
    signin.hidden = false;
  }
})();
