# Supplier Desk: submission summary

**The problem.** Accounts payable teams spend much of their week answering suppliers who ask "When will I get paid?"
Every call starts from scratch. What suppliers say ("second call, I need this for wages on the 5th") rarely reaches
whoever sets payment priority, and those decisions rarely make it back. For India's small (MSME) suppliers, who are
owed payment within 45 days, one invoice typo can stall cash for weeks.

**What I built.** Supplier Desk gives a finance team two Napster video agents that share one org memory:

- **Asha** talks to suppliers on a web portal in English, Hindi, Kannada or Tamil. She explains exactly why an invoice
  was rejected, and when the supplier gives the corrected PO, she resubmits the invoice live.
- **Dev** briefs the CFO, leading with what needs a decision. He connects the ledger to the conversations: "Shree
  Ganesh Fabricators, an MSME, has six days left. They were rejected on a PO typo, have called twice, and wages are due."
  When the CFO decides, Dev acts on it.

**Layered memory.** Every memory entry sits in a layer: *Shared with supplier*, *Finance team* or *CFO only*.
Information flows up freely and down only when released. Asha can only write Finance-team notes. The AP team can
release them, only the CFO can share decisions directly, and company-wide entries never reach a supplier. The server
enforces all of this, not the prompt. Each agent's tools sit behind a different secret URL, so a supplier can't talk
their way into CFO tools. Portal sessions are bound to the Napster connection through `externalClientProfile`, so tool
calls carry a verified identity the model can't forge.

**Why Napster.** A supplier owner worried about wages wants to talk to someone, not fill in a form. A CFO wants a
40-second spoken briefing, not another dashboard. Both agents are Napster WebRTC video agents with:

- personas set through `providerSettings.instructions`
- explicit server-side tools: seven for Asha, five for Dev
- per-connection identity through `externalClientProfile`
- page context injected with `sendCommand` once the avatar is ready

**The demo.** Ravi asks Asha, in Hindi, why his invoice was rejected, and she records his urgency. The AP team sees
the note; Ravi never will. Dev leads the CFO's briefing with Ravi's company, and the CFO says "Prioritize them and let
them know." On Ravi's next call, Asha opens with the decision. Ravi gives the right PO, and the red *Rejected* stamp
flips to *Scheduled* for the next weekday. When he asks what the CFO said, Asha shares only what was released.

**Engineering.** FastAPI and SQLite, with seed data dated relative to today so the story always lines up. An accounts-ledger design
with rubber-stamp statuses. Automated tests cover every visibility rule, tool permission and payload envelope. Every page works
without Napster configured, and a Dockerfile plus Render blueprint give a one-click deploy.

**Next.** A phone channel, a live ERP connector, and approval steps for sensitive releases.

**Code:** https://github.com/shaik-m-huzaifa/supplier-desk-napster
