(function () {
  "use strict";
  const { esc, api, flash, timeAgo, poll } = window.SD;
  let seenMemory = null;
  let seenActivity = null;
  const memError = document.getElementById("mem-error");

  function renderMemory(entries) {
    document.getElementById("mem-count").textContent = `${entries.length} entries`;
    const tbody = document.getElementById("memory");
    if (!entries.length) {
      tbody.innerHTML = `<tr><td colspan="4" class="empty">Nothing recorded yet.</td></tr>`;
      return;
    }
    tbody.innerHTML = entries.map((m) => {
      const canShare = m.visibility === "internal" && m.subject !== "org";
      const action = canShare
        ? `<button class="btn secondary small" data-release="${m.id}" type="button">Share with supplier</button>`
        : (m.released_by ? `<span class="released">Released by ${esc(m.released_by === "ap_team" ? "AP team" : m.released_by.toUpperCase())}</span>` : "");
      return `
        <tr data-id="${m.id}" data-vis="${esc(m.visibility)}">
          <td><strong>${esc(m.supplier)}</strong><br><span class="small muted">${esc(m.subject)}</span></td>
          <td class="entry">${esc(m.fact)}<div class="entry-meta"><span class="type">${esc(m.type)}</span> · ${esc(m.author_label)} · <time datetime="${esc(m.created_at)}">${esc(timeAgo(m.created_at))}</time></div></td>
          <td><span class="layer" data-layer="${esc(m.visibility)}">${esc(m.layer)}</span></td>
          <td>${action}</td>
        </tr>`;
    }).join("");
    const now = new Map(entries.map((m) => [m.id, m.visibility]));
    if (seenMemory) {
      for (const [id, vis] of now) {
        if (seenMemory.get(id) !== vis) flash(tbody.querySelector(`tr[data-id="${id}"]`));
      }
    }
    seenMemory = now;
  }

  function renderActivity(items) {
    const ul = document.getElementById("activity");
    if (!items.length) {
      ul.innerHTML = `<li class="muted" style="display:block">No agent tool calls yet. Talk to Asha or Dev and they appear here.</li>`;
      return;
    }
    ul.innerHTML = items.map((a) => `
      <li data-id="${a.id}" class="${a.ok ? "" : "fail"}">
        <span class="who">${esc(a.agent)}</span>
        <span class="what">${esc(a.tool)}${a.ok ? "" : " ✕"}</span>
        <span class="meta">${esc(a.detail || "")}${a.detail ? " · " : ""}${esc(timeAgo(a.at))}</span>
      </li>`).join("");
    const ids = new Set(items.map((a) => a.id));
    if (seenActivity) ul.querySelectorAll("li[data-id]").forEach((li) => { if (!seenActivity.has(Number(li.dataset.id))) flash(li); });
    seenActivity = ids;
  }

  async function refresh() {
    const [mem, act] = await Promise.all([api("/api/team/memory"), api("/api/team/activity")]);
    renderMemory(mem.entries);
    renderActivity(act.activity);
  }

  const poller = poll(refresh, 3000);

  document.getElementById("memory").addEventListener("click", async (e) => {
    const btn = e.target.closest("button[data-release]");
    if (!btn) return;
    memError.textContent = "";
    btn.disabled = true;
    try {
      await api(`/api/team/release/${btn.dataset.release}`, { method: "POST" });
      await poller.now();
    } catch (err) {
      memError.textContent = err.message;
      btn.disabled = false;
    }
  });

  (async () => {
    const { suppliers } = await api("/api/team/suppliers");
    const select = document.getElementById("note-subject");
    select.innerHTML = suppliers.map((s) => `<option value="${esc(s.id)}">${esc(s.name)} (${esc(s.id)})</option>`).join("")
      + `<option value="org">Whole organization</option>`;
    select.value = "SUP-014";
  })().catch(console.warn);

  const form = document.getElementById("note-form");
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const errorEl = document.getElementById("note-error");
    errorEl.textContent = "";
    if (!form.fact.value.trim()) { errorEl.textContent = "Write a note first."; return; }
    try {
      await api("/api/team/notes", { method: "POST", body: { subject: form.subject.value, type: form.type.value, fact: form.fact.value } });
      form.fact.value = "";
      await poller.now();
    } catch (err) {
      errorEl.textContent = err.message;
    }
  });

  document.getElementById("reset").addEventListener("click", async () => {
    if (!confirm("Reset all demo data? Suppliers, invoices and memory go back to the starting state.")) return;
    await api("/api/admin/reset", { method: "POST" });
    seenMemory = null;
    seenActivity = null;
    await poller.now();
  });
})();
