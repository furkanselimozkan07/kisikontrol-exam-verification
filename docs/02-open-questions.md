# 02 — Open questions and assumptions

> **Why this document exists.** No specification is complete. Instead of silently guessing,
> we write each assumption down, build so that a wrong assumption is cheap to change, and ask
> the stakeholder to confirm. Two early assumptions (V-01, V-12) turned out wrong and changed
> the architecture — caught on paper, before any code was written.

Status: 🟢 answered · 🟡 open, proceeding on the stated assumption · 🔴→🟢 assumption was wrong, design changed

## Answered (BİDB, October 2026)

| ID | Question | Answer | Effect on the design | Status |
|---|---|---|---|---|
| V-01 | Where does KisiKontrol run? | Students use their own computers via the web; monitoring is central. | Central server + browser SDK (ADR-0009); ADR-0008 rejected. | 🔴→🟢 |
| V-02 | What does "85 % confidence" mean? | An indicative threshold; measure and calibrate. | Calibrated confidence (ADR-0004). | 🟢 |
| V-03 | IDENTITY_MISMATCH with 0 s tolerance? | Values are indicative; set what works in reality. | All tolerances configurable; mismatch starts at 0.5 s (2 frames). | 🟢 |
| V-04 | When does monitoring start? | When e-Sınav starts the exam. | `monitoring.start`. | 🟢 |
| V-05 | Who cancels the exam? | Never automatic; the proctor is informed and decides. | KisiKontrol only reports. | 🟢 |
| V-06 | Official photo or a selfie at exam start? | Official registry photo (student card / ÖBS) — real identity verification. | ADR-0010 accepted, default `OFFICIAL_PHOTO`. | 🟢 |
| V-07 | Student hardware? | Students' own laptops; must work on minimum specs. | Browser only captures and compresses. | 🟢 |
| V-08 | Store images? KVKK? | No storage. Notice and consent are BİDB's responsibility. | ADR-0006. | 🟢 |
| V-09 | Liveness scope? | Printed photos and screens in scope; masks and virtual cameras out. | ADR-0005. | 🟢 |
| V-10 | After a disconnect? | Re-verify. | Automatic re-verification. | 🟢 |
| V-11 | Exam length? | Not fixed. | Sessions have no maximum length. | 🟢 |
| V-12 | Installation? | Web only, nothing installed on student machines. | SDK + Docker server. | 🔴→🟢 |
| V-13 | Message format? | Our JSON protocol is fine. | `04-protocol.md`. | 🟢 |
| V-14 | Repository? | On the developer's GitHub (private) until presented to BİDB. | — | 🟢 |

## Still open

| ID | Question for BİDB | Our assumption | Affects | Status |
|---|---|---|---|---|
| V-15 | Peak number of concurrent students? Server hardware and bandwidth? | Unknown on BİDB's side too. v1 sized for **300 concurrent students on one node** (`08-capacity-plan.md`, ADR-0011). | capacity | 🟡 |
| V-16 | Should students see violation alerts? | No: they only see camera guidance; proctors see violations. Configurable. | SDK hints | 🟡 |
| V-17 | Who builds the real proctor dashboard? | e-Sınav team; our demo shows the intended experience. | scope | 🟡 |
| V-18 | Supported browsers / mobile? | Current desktop Chrome, Edge, Firefox; no mobile. | SDK | 🟡 |
| V-19 | Network between e-Sınav backend and KisiKontrol; auth preference? | Same internal network; API key over TLS. | security | 🟡 |
| V-20 | Server environment: VM size, Docker allowed, GPU? | Linux VM with Docker, no GPU. | deployment | 🟡 |
| V-21 | May the proctor open an on-demand live view (no storage)? | Only with KVKK approval; disabled by default (ADR-0012). | privacy | 🟡 |
| V-22 | How does e-Sınav obtain the official photo from ÖBS? | e-Sınav's job; KisiKontrol receives it on the control channel. | integration | 🟡 |

## Next meeting — in this order
1. V-15 / V-20 with the measured numbers from `08-capacity-plan.md`.
2. V-21 (live view) and V-16 (what students see).
3. V-17, V-18, V-19, V-22.
