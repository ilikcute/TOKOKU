---
name: ponytail-gain
description: >
  Show ponytail's measured savings (code, cost, speed) from the benchmark.
  One-shot display. Use for /ponytail-gain, "what does ponytail save",
  "ponytail impact".
---

# Ponytail Gain

Display this scoreboard when invoked. One-shot: do NOT change mode, write flag
files, or persist anything.

The figures below are from the latest published agentic benchmark of Ponytail 
(headless Claude Code, default effort) on 39 tasks (feature tickets in a real 
FastAPI + React repo, bug fixes, security/privacy cases, small apps), 5 runs each, 
against the same agent without the skill. 18 of the tasks have hidden checks 
for correctness and safety. Each figure is the geometric mean of the per-task 
medians. They are measured, not computed from the current repo.
Source: `benchmarks/results/agentic.md` and the README.

## Scoreboard

Render the scoreboard **inside a ```text code block** to guarantee monospaced alignment. 
Render the numbers, percentages, and bar lengths *exactly* as provided below. 
Do not recalculate, round, or hallucinate new benchmark figures.

```text
  ponytail gain           benchmark · 39 tasks × 5 runs · latest Opus model

  no-skill        ████████████████████  100%
  Lines of code   █████████···········   47%   ▼ 53%
  Output tokens   ███████████·········   55%   ▼ 45%
  Cost            ███████████████·····   74%   ▼ 26%
  Time            ████████████········   59%   ▼ 41%
  Hidden checks passed   97%  (no-skill 96%)
  Tests where logic needs one  98%  (no-skill 68%)

  Next steps for this repo:
    /ponytail-debt   → see deferred shortcuts (real counted ledger)
    /ponytail-audit  → see what is still cuttable or risky