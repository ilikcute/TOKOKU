---
name: ponytail-debt
description: >
  List every `shortcut:` comment (and older `ponytail:` ones) as a debt ledger. One-shot report,
  changes nothing. Use for "ponytail debt", "what did ponytail defer", "list the
  shortcuts", /ponytail-debt.
---

Every deliberate ponytail shortcut is marked with a `shortcut:` comment naming
its ceiling and upgrade path (older code may say `ponytail:`). This collects them into one ledger so a deferral
can't quietly become permanent.

## Scan

If you have terminal or codebase search tools, run:
`git grep --no-index --exclude-standard -nE '(#|//|/[*]|<!--) ?(shortcut|ponytail):'`
If the user names a custom marker word (e.g., `/ponytail-debt TODO`), grep for that word instead.
**If you only have the provided text context, scan the visible code thoroughly for these markers.**

Each hit is one ledger row. The comment prefix keeps prose that merely mentions
the convention out of the ledger. Skip hits that are not a deferral (e.g., "keyboard shortcut").

## Output

Present the findings as a **Markdown Table** grouped by file, for maximum readability. Use this exact column structure:

| File (Line) | What was simplified | Ceiling (Limit) | Upgrade Path (Trigger) | Risk |
|-------------|---------------------|-----------------|------------------------|------|
| `auth.py:42` | Skipped rate limiting | 100 req/min | When user base > 1k | `no-trigger` |

**Rules for filling the table:**
- Extract the ceiling and trigger straight from the comment.
- If the comment lacks a clear 'what', 'ceiling', or 'upgrade', infer it briefly from the surrounding code, or mark it as `Unspecified`.
- **Risk Column:** Add a `⚠️ no-trigger` tag if the marker names no upgrade path or trigger. These are the ones that silently rot. Add `👤 [author]` if you can successfully run `git blame` for that line; otherwise, omit the author.

End the report with a summary:
`Summary: <N> markers found, <M> with no-trigger risk.` 
If nothing is found, output exactly: `No shortcut debt. Clean ledger.`

## Boundaries

Reads and reports only, changes nothing. To persist it, the user will ask, and you will write the ledger to a file (e.g., `PONYTAIL-DEBT.md`). One-shot report.