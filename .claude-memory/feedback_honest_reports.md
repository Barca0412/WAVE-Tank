---
name: feedback_honest_reports
description: Always distinguish sim results from real-match results; call out when a fix doesn't ship as designed
type: feedback
---

**Rule**: sim performance and real-match performance are different distributions. Report each separately, don't average them, and be explicit when a fix originally proposed had to be walked back.

**Why**: Multiple times in the conversation the user validated me being direct about setbacks:
- When V5 bomb offense killed us on 土堆迷阵 twice, I removed it in V6 and said so instead of trying to hide the regression. That earned trust.
- Real-match losses (gank oscillation, sgz4 threat-memory clearing) revealed bugs sim never surfaced because sim bots don't exploit visibility cones or return-to-lane failures. Being upfront about this asymmetry lets us calibrate expectations.

**How to apply**:
- Sim numbers get their own table row, real-match numbers get another.
- Ranges over point estimates: "18-sim baseline is 89% ± noise" is more honest than "89%".
- When a fix I proposed got tuned down or reverted, say so explicitly in publish notes (V4 initially had bombManhattan=3 with 2-tile escape, was tuned to 2+1 after Azure regressed).
- When a fix ISN'T verifiable in sim (like V5 threat memory — training bots don't exploit 90° vision cone), say "this is theoretically motivated by observed real match, sim regression is neutral not confirmatory".

**Corollary**: `analyze_loss.py` output is a good ally here. It gives concrete signatures per loss, so I can say "gank hit `two_turns_then_crash`, that's the pattern V6 targets" rather than hand-waving.
