(function () {
  "use strict";
  const { esc, api, stamp, flash, poll, mountAgent } = window.SD;
  let previous = null;

  const empty = (cols, text) => `<tr><td colspan="${cols}" class="empty">${esc(text)}</td></tr>`;

  function render(b) {
    document.getElementById("as-of").textContent = `Accounts payable as of ${b.as_of}.`;
    document.getElementById("total-unpaid").textContent = b.total_unpaid_display;
    document.getElementById("unpaid-count").textContent = b.unpaid_invoice_count;
    document.getElementById("msme-count").textContent = b.msme_near_deadline.length;

    const msme = document.getElementById("msme");
    msme.innerHTML = b.msme_near_deadline.length ? b.msme_near_deadline.map((r) => `
      <tr data-key="${esc(r.invoice)}">
        <td><strong>${esc(r.supplier)}</strong>${r.priority ? ' <span class="tag-priority">Priority</span>' : ""}<br><span class="small muted">${esc(r.supplier_id)}</span></td>
        <td class="nowrap">${esc(r.invoice)}<br><span class="small muted">${esc(r.invoice_date)}</span></td>
        <td class="num">${esc(r.amount_display)}</td>
        <td class="num"><span class="days-left ${r.days_left <= 7 ? "urgent" : ""}">${esc(r.days_left)}</span></td>
        <td>${stamp(r.status)}${r.reason ? `<div class="reason small">${esc(r.reason)}</div>` : ""}</td>
        <td class="num">${esc(r.conversations_last_7_days)}</td>
      </tr>`).join("") : empty(6, "No MSME invoices near the deadline.");

    document.getElementById("blocked-count").textContent = `${b.blocked_invoices.length} invoices`;
    document.getElementById("blocked").innerHTML = b.blocked_invoices.length ? b.blocked_invoices.map((r) => `
      <tr data-key="${esc(r.invoice)}">
        <td><strong>${esc(r.supplier)}</strong>${r.msme ? ' <span class="small muted">MSME</span>' : ""}</td>
        <td class="nowrap">${esc(r.invoice)}<br><span class="small muted">${esc(r.age_days)} days old</span></td>
        <td class="num">${esc(r.amount_display)}</td>
        <td>${stamp(r.status)}</td>
        <td class="reason">${esc(r.reason || "")}</td>
      </tr>`).join("") : empty(5, "Nothing blocked.");

    document.getElementById("contacts").innerHTML = b.supplier_contacts_last_7_days.length ? b.supplier_contacts_last_7_days.map((r) => `
      <tr data-key="${esc(r.supplier_id)}:${esc(r.conversations)}">
        <td><strong>${esc(r.supplier)}</strong></td>
        <td class="num">${esc(r.conversations)}</td>
        <td class="nowrap">${esc(r.last_contact)}</td>
      </tr>`).join("") : empty(3, "No supplier conversations this week.");

    // Highlight rows that are new since the last poll.
    const keys = new Set([...document.querySelectorAll("tr[data-key]")].map((tr) => tr.closest("tbody").id + "|" + tr.dataset.key));
    if (previous) {
      document.querySelectorAll("tr[data-key]").forEach((tr) => {
        if (!previous.has(tr.closest("tbody").id + "|" + tr.dataset.key)) flash(tr);
      });
    }
    previous = keys;
  }

  poll(async () => render(await api("/api/cfo/briefing")), 5000);

  mountAgent({
    container: document.getElementById("agent"),
    role: "cfo",
    name: "Dev",
    initials: "DM",
    buttonLabel: "Start briefing",
    buttonDescription: "Dev briefs you on supplier payments",
    accent: "#1f4e79",
    context: () => [
      "Briefing context from the Supplier Desk system: the CFO just opened today's briefing.",
      "Call get_supplier_briefing, and dev_recall with subject 'org'. Then give a spoken summary under 40 seconds that",
      "leads with the most urgent supplier (check dev_recall for that supplier too, so you can say what they told us),",
      "and ask what the CFO wants to do.",
    ].join(" "),
  });
})();
