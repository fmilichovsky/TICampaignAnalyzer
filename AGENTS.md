# AGENTS.md

Orientation for coding agents. Keep this file short; link to docs instead of repeating them.

**Follow [CONTRIBUTING.md](CONTRIBUTING.md).** It holds the repo's code, documentation, fixture and test standards;
nothing here restates them.

## What this is

`tinarrative` is a Python CLI that reconstructs a readable campaign history from Terra Invicta save files. Saves
are snapshots; each pipeline stage adds interpretation without discarding the evidence below it. Objective changes,
inferred events and narrative presentation stay separate layers. Read the decisions in [docs/adr/](docs/adr/)
before touching the model or pipeline.

## Layout

- `src/tinarrative/` — one subpackage per pipeline stage, `io` → `parsing` → `model` → `diff` → `kinds` →
  `analyzers` → `reconstruction` → `narrative` → `rendering` ([README](README.md#package-layout)).
- `src/tinarrative/kinds/` — one event kind per event type, one module per family (ADR-0001).
- `src/tinarrative/cli.py` — argparse entry point; stable exit codes at the top.
- `src/tinarrative/config.py` — TOML runtime settings ([docs/configuration.md](docs/configuration.md)).
- `src/tinarrative/inspection/` — `save inspect`; raw structure only.
- `src/tinarrative/maintenance/` — `unknowns`; maintains the registry in `docs/game-data-notes/unknowns/`.
- `src/tinarrative/narrator/` — LLM request, chapters, providers, assembly, councilor articles; the system
  prompts are `prompt.md` and `councilor_prompt.md`.
- `tests/` — mirrors the package; fixtures in `tests/fixtures/` ([docs/testing.md](docs/testing.md)).
- `docs/commands/` — one user-facing page per CLI command.
- `docs/game-data-notes/` — the evidence log of the observed save format ([README](docs/game-data-notes/README.md)).
- `benchmarks/` — real sample campaigns, the package-size matrix and the runtime measurement
  ([README](benchmarks/README.md)).
- `src/tinarrative/benchmarking/calibration/` — the share calibration table, its replay and readout; agents read it
  with `benchmark calibrate report` ([command page](docs/commands/benchmark.md#benchmark-calibrate-report)).
- `scripts/` — standalone utilities, not fit to be part of the main product
  ([observe_saves.md](scripts/observe_saves.md)); `calibration_registry.py` reads the status of, files, records and
  checks the `calibration` issues ([calibration_registry.md](scripts/calibration_registry.md)); `skill_friction.py`
  notes and posts a skill run's friction ([docs/agents/skill-friction.md](docs/agents/skill-friction.md)).

## Commands

```sh
make install      # (re)install the pinned editable development environment into .venv; no activation needed
make check        # format check + lint + strict mypy + pytest; run after install
make samples-fast # the sample tests on the short campaign; the only sample run agents do locally, and only when a specific bug needs real samples. Full `make samples` runs in CI on main
make docs         # regenerate the command-page references, the settings example values and the principles module
make format-fix   # apply the formatting
make update-goldens # regenerate the goldens; TESTS=<paths> narrows it to those tests
python scripts/verify_fixture_manifest.py tests/fixtures/io/terra_invicta_json_v1/fixture_manifest.json
make package-metrics
```

Run the CLI as `./tinarrative`, also anywhere where a doc or skill writes `tinarrative`. The `./tinarrative` wrapper and every `make` target set up
the checkout's `.venv` when missing or stale, so a new worktree needs no setup step.

## Agent-only rules

- Never write a bare issue or PR number to the dev. In chat, link it with a few words of its subject, e.g.
  `[#<n> <subject>](https://github.com/fmilichovsky/TICampaignAnalyzer/issues/<n>)`. On GitHub, `#<n>` links
  itself.
- Write every PR description from [the template](.github/pull_request_template.md), to the standard in
  [CONTRIBUTING.md](CONTRIBUTING.md#pull-requests): `gh pr create --body` and `--body-file` skip the template.
- The `calibration` label is reserved on issues. To report that something scores oddly, or to file any other
  calibration issue, run `python scripts/calibration_registry.py file`
  ([Filing a member](scripts/calibration_registry.md#filing-a-member)); never `gh issue create --label calibration`.
- Never edit [docs/editorial-direction.md](docs/editorial-direction.md). If you think it is wrong, file a structural
  finding ("the direction is missing a rule") and carry on under the current text.

## Agent skills

Repo skills live in `.agents/skills/`; `.claude/skills/` contains symlinks to those canonical copies.
All skills, including new ones, follow [Asking questions](docs/agents/asking-questions.md) for every maintainer
decision. Specify who decides, how to ask and what can proceed without an answer.

- [`calibration`](.agents/skills/calibration/SKILL.md): the entry point to calibration work; routes to the skill and
  seed that fit, or reads the registry for what needs doing most.
- [`calibration-survey`](.agents/skills/calibration-survey/SKILL.md): a calibration survey of the whole narrator
  package, ending in ranked calibration requests, one per set of deciding kinds.
- [`calibration-review`](.agents/skills/calibration-review/SKILL.md): a calibration review of the narrator package
  from one known seed (a theme or a calibration item), ending in proposals and findings.
- [`kind-calibration`](.agents/skills/kind-calibration/SKILL.md): calibrating one event kind's measure, base level,
  shares or reason, including a new kind in its feature PR.
- [`game-mechanics`](.agents/skills/game-mechanics/SKILL.md): when a field, event or reconstruction rule depends
  on an uncertain game mechanic. Start with saves. TerraInvictaMCP is optional and stays unloaded by default.
- [`recollection-dissection`](.agents/skills/recollection-dissection/SKILL.md): turning a dev's prose recollection
  of a sample campaign into its must-tell list.

### Issue tracker

GitHub Issues on fmilichovsky/TICampaignAnalyzer via `gh`.
See [docs/agents/issue-tracker.md](docs/agents/issue-tracker.md).

### Triage labels

Default vocabulary: needs-triage, needs-info, ready-for-agent,
ready-for-human, wontfix; plus needs-design, for wanted ideas that wait for a maintainer to start a design session.
See [docs/agents/triage-labels.md](docs/agents/triage-labels.md).

### Domain docs

Single-context: root CONTEXT.md and docs/adr/.
See [docs/agents/domain.md](docs/agents/domain.md).
