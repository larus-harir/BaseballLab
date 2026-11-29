# BaseballLab development contract

Keep this repository and the working application; improve it incrementally.
User instructions take precedence over this file and archived plans. The [earlier design directive](docs/specs/BaseballLab_Design_First_Codex_Directive.md) provides context for Match and EraMatch.

## Task handoff

- Read [GOALS.md](GOALS.md), [CURRENT_TASK.md](CURRENT_TASK.md), and the relevant portion of [PLAYTEST.md](PLAYTEST.md) before changing the game.
- Keep stable project boundaries and quality goals in GOALS.md. Keep user requirements, acceptance checks, status and open items in CURRENT_TASK.md. Carry unresolved requirements forward when starting a new task or recovering context.
- Record the starting revision, reproducible browser actions, observed problems and checks in PLAYTEST.md. Distinguish automated checks from judgments made while playing. Add fresh observations rather than claiming completion from a previous run.
- Play the existing flow before editing. Prioritize the failures that affect play, implement a focused change, play it again, and record the follow-up. Before marking a requirement complete, link it to a specific implementation and verified result.
- Manager work belongs in /manager. Treat Match and EraMatch as protected unless the user explicitly requests changes.

## Preservation and evidence

- Never delete, overwrite or regenerate existing originals, catalogs, research
  JSON, checkpoints, assignment files, logs or Git history as a redesign step.
  Read existing valid caches; write new runs/versions separately.
- Do not move storage directories just to match a new architecture.
- Never invent player profiles, seasons, missing event counts or research wins.
  Test fixtures must say MOCK_TEST_ONLY and never enter the production catalog.
- Keep slow source/model I/O outside the shared state lock; reserve conflicting
  writes explicitly. Reject unsupported training dates before acquisition/jobs.
- Keep actual observations, fitted probabilities, virtual events, assumptions
  and validation conclusions distinct. Independent PA simulation is not 9 innings.
- A predictive test is not proof of causal strategy effects, scientific validity
  across leagues, security certification or usability certification.
- Retain fixed providers, source hashes, safe ZIP/path handling, Host/Origin/token
  protections, loopback binding and explicit two-step storage deletion.
- Do not commit private raw data, original assignment ZIP/PDF/code, credentials,
  local paths or learned weights. Do not claim Windows ACL/encryption is tested.

## Product and collaboration

- Normal use is project → league/season/player → run → explanation. Hide seed,
  model selection and data inspection settings under optional advanced details.
- Reuse `matchup`, the existing providers, catalog paths, Match training and
  reports. Do not create a second app or duplicate probability implementations.
- Main implements and reviews work alone. The user ended collection delegation;
  do not resume or spawn designer, QA or data agents unless the user requests
  delegation again. Keep design unchanged unless the user requests design
  changes. Avoid repeated repository-wide analysis.
- Read related files and the current directive rather than repeating whole-repo
  research or old plans. Reuse working code. Do not add unsolicited features,
  plans, documents, screenshots or repeated searches.
- Report only changed functionality, main files, test results and remaining
  problems, concisely. Run focused checks during work and full regression for
  core/data/security changes or final integration.

## Completion gates

- Record baseline and final tests, browser flows and original-file hashes.
- Exercise fresh data preparation, cached/offline/error paths, desktop/mobile,
  keyboard focus, saved report reopening and existing Match results.
- Preserve legacy reproduction and MLB 2024 regression metrics; validate new
  seasons with frozen settings and explain limitations and uncertainty.
- Before committing: run appropriate full tests, browser checks, `git diff --check`
  and `python scripts/audit_repository.py`; report failures and untested limits.
- Keep commits reviewable and provide SHA, run instructions and rollback guidance.
