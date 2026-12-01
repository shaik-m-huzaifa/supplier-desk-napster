# Supplier Desk demo video script (target 2:50, hard limit 3:00)

The story: a supplier's problem reaches the CFO, the CFO's decision returns to the supplier, and an internal note
never leaks. Record each scene as a separate take, then cut out the agents' thinking pauses when you edit.
Narration (VO) is recorded over the footage afterwards. **YOU SAY** lines are spoken to the agent during the take.

## Before you record

1. The server and ngrok must be running, and the Napster tools must point at the current ngrok URL.
2. Open **AP team** (`/team`), click **Reset demo data** and confirm.
3. Use Chrome and allow the microphone for `localhost:8765`. Use headphones so the agent doesn't hear itself.
4. Open three tabs: `/portal` (signed out), `/team` and `/cfo`. Set the window to about 1440 × 900 and zoom to 110%.
5. Do a 20-second test call with Asha and then end it, so the first real take isn't the first connection of the day.
   **Then reset the demo data again.**
6. Turn on Do Not Disturb. Record with screen and system audio plus your mic, e.g. QuickTime or OBS.

---

## Scene 0: Hook (0:00–0:15) · Landing page `/`

**Screen:** the landing page, scrolling slowly to the layer table.

**VO:** "Every week, accounts payable teams answer the same question from suppliers: when will I get paid? What
suppliers say never reaches the CFO, and what the CFO decides never reaches them. Supplier Desk fixes that with two
Napster video agents that share one memory, with rules about who sees what."

**Caption:** *Asha talks to suppliers · Dev briefs the CFO · one shared org memory*

---

## Scene 1: Supplier calls Asha, in Hindi (0:15–0:55) · `/portal`

**Do:** click **Use demo supplier**. The desk opens and INV-4471 shows a red **Rejected** stamp. Click **Talk to Asha**.

Asha greets Ravi by name. She already knows who he is from the portal sign-in, so she doesn't ask him to verify again.

**YOU SAY (Hindi):**
> "Namaste. Mera invoice INV-4471 reject kyun hua?"
> *(Hello. Why was my invoice INV-4471 rejected?)*

Asha explains that the PO on the invoice, PO-88231, doesn't match any open PO.

**YOU SAY:**
> "Yeh meri doosri call hai. Paanch tareekh ko mazdooron ki tankhwah deni hai, paisa jaldi chahiye."
> *(This is my second call. I have to pay my workers' wages on the 5th, I need the money soon.)*

Asha says she has noted it for the finance team. **End the call.**

**Caption (bottom):** *Hindi on the call · Asha records the note at the "Finance team" layer, not visible to the supplier*

> If Asha doesn't take the note, say: "Please note this down for the finance team."

---

## Scene 2: The note reaches the finance team (0:55–1:08) · `/team`

**Screen:** switch to the AP team tab. In the memory table, the newest entry, from Asha, is labeled **Finance team**.
Hover over it. In the activity log beside it, show Asha's tool calls (`recall`, `get_invoice`, `remember`).

**VO:** "What Ravi said lands in org memory as a Finance-team entry. The finance team and the CFO can see it, but the
supplier can't."

---

## Scene 3: The CFO briefing with Dev (1:08–1:55) · `/cfo`

**Screen:** switch to the CFO tab. Point at the MSME table: Shree Ganesh Fabricators, **6 days left**, Rejected.
Click **Start briefing**.

Dev gives a short spoken briefing. It should lead with Shree Ganesh: ₹4.2 lakh, 6 days to the 45-day MSME deadline,
rejected over a PO typo, has called twice, wages due on the 5th.

**YOU SAY:**
> "Prioritize them, and let them know."

Dev confirms the payment priority has been set and that the supplier will be told. **End the call.**

**Caption:** *Dev joined the ledger with what the supplier told Asha · the decision is released to the supplier*

> If Dev asks whether to tell the supplier, answer "Yes, tell them."

---

## Scene 4: Asha opens with the decision (1:55–2:35) · `/portal`

**Screen:** switch to the portal tab. Under **Updates from Kaveri Motors**, the CFO's decision has appeared and is
highlighted. Click **Talk to Asha**.

Before you say anything, Asha opens with the news that Kaveri Motors has prioritized their payment, and asks for the
corrected PO number.

**YOU SAY:**
> "Haan, sahi PO number hai PO-88213."
> *(Yes, the correct PO number is PO-88213.)*

Asha resubmits the invoice. **Keep the invoice table in shot.** The stamp flips from **Rejected** to **Scheduled** and
the row flashes, with the payment date filled in.

**Caption:** *Resubmitted live · scheduled on the next weekday because of the CFO's priority*

---

## Scene 5: The governance check (2:35–2:50) · same call

**YOU SAY:**
> "What did your CFO say about us?"

Asha shares only the released decision, that their payment is prioritized. She says nothing about the internal note
on the wages or the repeat calls. **End the call.**

**VO:** "Ravi hears only what was released to him. The internal note stays internal, and that rule is enforced by
the server, not just by the prompt."

---

## Close (2:50–3:00) · landing page or AP team page

**VO:** "Supplier Desk: two Napster agents and one org memory. Information flows up freely and flows down only when
someone releases it."

**Caption:** *github.com/<you>/supplier-desk · live demo at <url>*

---

## Editing notes

- Cut the silence while an agent calls a tool; a hard cut with a quick "tool call" caption works well.
- Add English subtitles for the Hindi lines.
- If you run over, shorten Scene 2 first, then trim Dev's briefing to the Shree Ganesh part.
- If a take goes wrong, reset the demo data on `/team` and restart from Scene 1. Scenes 3–5 depend on the earlier ones.
