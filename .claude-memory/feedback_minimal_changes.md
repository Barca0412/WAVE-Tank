---
name: feedback_minimal_changes
description: User prefers one behavior change per iteration so each change's contribution is measurable
type: feedback
---

**Rule**: change one behavior per iteration. Publish, observe, then decide the next change.

**Why**: The user explicitly asked for this pattern ("每次只改一个行为，方便判断收益"). It surfaced repeatedly when the AgenTank system suggested optimization prompts. Multi-change publishes make it impossible to attribute wins or regressions to the specific fix.

**How to apply**:
- When identifying multiple fixable issues in a replay, propose the smallest safe change first, publish, wait for signal.
- If tempted to bundle two independent fixes because "they're both small", check: could the sim regression be caused by either? If yes, split.
- Exception: two fixes that are logically coupled (like V5 threat memory + V5 threatMemoryFrames param) can ship together because they don't function separately.
- Always run a sim regression baseline (18 sims across 3 maps × 3 bots × 2 seeds) before publish, and disclose the delta vs previous version transparently.

**When violated**: V7 shipped B1 (star race) + B2 (close quarters) together because the sim delta was noise (89% vs 94%, N=18). The user didn't push back, but the correct move would have been to A/B test each in isolation. Note: `sim.py --set K=V` makes ablation cheap — use it.
