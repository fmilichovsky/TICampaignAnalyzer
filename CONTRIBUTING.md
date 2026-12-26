# Contributing

Contributions are always welcome. You can either:
- Try out the tool as a user, provide feedback through Issues or Discussions.
- Pick up specific tickets out of Issues and submit Pull Requests for them.

Every change in this repo should follow the following basic standards.
When a standard here can be checked mechanically, a test enforces it and the standard names that test.

## Code

- **Strict typing.** mypy `strict = true` over `src/`; `from __future__ import annotations`.
- **Evidence vs. inference.** Never merge objective changes and inferred events into one type; every event keeps
  provenance back to save data.
- **Version-specific parsing stays in `parsing`.** Downstream stages use model types only.
- **Stage boundaries.** `inspection` describes raw structure and does not import `parsing`. `narrator` reads the
  narrator package dict only and does not import `parsing`, `sequence` or `model`, nor does `rendering/trimming.py`,
  which it may import
  (`tests/narrator/test_request.py::test_the_narrator_package_does_not_import_the_deterministic_half`). Of
  `scripts/`, only `narrator_prompt.py` imports `tinarrative`.
- **Diagnostics through `tinarrative.log`.** `get_logger(__name__)`, `fields(...)`, aggregate counts, nothing above
  INFO on the success path. Never log a directory path or a string read from a save; use `safe_path` and `shape`
  ([docs/debugging.md](docs/debugging.md)).
- **No undocumented structure ignored silently.** Everything outside `parsing/fields.py` and `parsing/inventory.py`
  goes through `UnknownCollector`. The unknowns registry is machine-written, never edited by hand; after adding a
  field, re-run the unknowns scan on private saves
  (`tests/maintenance/test_committed_registry.py::test_committed_registry_is_valid_canonical_and_fully_unknown`).
- **A new kind declares its reason.** Every `EventKind` carries a `reason` for its base level: a `Reason` naming
  the [calibration principle](docs/calibration-principles.md) it applies at that principle's current revision and,
  in `because`, what applies it in game terms. A new kind's PR runs the
  [`kind-calibration`](.agents/skills/kind-calibration/SKILL.md) skill, so the kind merges with a reason rather than
  `UNEXAMINED`. `because` is one line that never restates the principle or the level, with no digit or issue number
  (`tests/kinds/test_registry.py::test_every_stated_reason_names_a_principle_at_a_revision_it_has_and_says_what_applies_it`).
  A declared `Novelty` carries a reason for its length, and a `BodyAdjustment` one for its levels, the same way, held
  to the same checks.
  The principles are generated from the page's markers by `make docs` (ADR-0024); never edit
  `src/tinarrative/model/principles.py` by hand (`tests/test_reference_docs.py::test_the_principles_module_is_current`).
- **Comments explain why, not what.** No comment on self-explanatory code; module docstrings of at most three
  lines; no docstring repeats an ADR or cites a save sample; cite it as `ADR-NNNN`.

## Documentation

Each fact has exactly one home. Point to it; do not restate it.

- **Contracts live in code.** Signatures, types and docstrings define behavior.
- **Decisions live in `docs/adr/`.** An ADR records a decision and its reason, built or not; it never describes
  mechanics and never says what is implemented, which only the roadmap says. A reversed decision gets a new ADR,
  and the old one a first line `Superseded by ADR-NNNN`; no other edit to an old ADR.
- **Plans live in issues.** A `docs/roadmap.md` entry is one headline line plus its issue number, ticked in the PR
  that completes it. Issue and PR numbers appear nowhere else except explicit `TODO`s, an ADR's closing
  `Tracked in` line and a must-tell entry's `known_gap` link.
  Naming conventions for issues:
    - Features/change requests/general tasks are written in imperative form (what to do - e.g. "Define a new event kind for X").
    - Bugs/problem descriptions state the current problematic behavior as a positive statement (what's currently happening - e.g. "Duplicate IDs crash the parser").
- **Observations live in `docs/game-data-notes/`.** A format fact is documented only after it was checked against
  real data, labeled observed vs. hypothesis. Nowhere else cites save samples, counts or dates. Known state types
  match the inventory there
  (`tests/parsing/test_unknowns.py::test_known_state_types_match_the_documented_inventory`).
- **Command pages are for users.** When to use the command, examples for its likely uses, then the options and exit
  codes; an output sample only where the output's shape is the point. No internals, formulas or motivations: those live
  in code and ADRs. Behavior shared by several commands is described once, in `docs/commands/README.md`. The synopsis,
  options and exit codes are generated from `cli.py` (help strings and `EXIT_CODES`); edit them there and run
  `make docs` (`tests/test_reference_docs.py`). Update the page when a command's behavior changes.
- **The calibration request form's lists are generated.** Its Event types come from the kind registry and its Theme
  options from `benchmarks/themes.toml`; run `make docs` after adding, renaming or removing a kind or a theme
  (`tests/test_reference_docs.py`).
- **Settings have one example.** `docs/configuration.example.toml` is exactly the defaults
  (`tests/test_config.py::test_example_is_the_defaults`).
- **The narrator's system prompts exist once,** as `prompt.md` and `councilor_prompt.md` in the package; docs point
  at them
  (`tests/narrator/test_request.py::test_the_doc_points_at_the_packaged_prompt_instead_of_copying_it`,
  `tests/narrator/test_councilors.py::test_the_doc_points_at_the_packaged_councilor_prompt_instead_of_copying_it`).

## Fixtures and real data

- **Fixtures are hand-authored synthetic derivatives,** never real saves, sanitized or not, and never produced by
  an automated sanitizer. Each fixture has a manifest entry stating its purpose
  (`tests/test_fixture_manifest.py::test_terra_invicta_fixture_manifest_is_complete_and_consistent`).
- **No player names, machine paths or account identifiers** in fixtures or their metadata.
- **A change to a supported format identifier or fixture assumption** updates `docs/game-data-notes/` and the
  manifest together.
- **Real saves are committed only in `benchmarks/samples/`,** listed with their hashes in its manifest
  (`tests/test_package_metrics.py::test_the_committed_samples_match_their_manifest`). Tests read them only as
  sample tests (marked `samples`), which assert invariants that hold for any campaign.

## Tests

1. **Test durable contracts through the stage's public entry point.** Use a private seam only when the public one
   is infeasible, and say why in one line.
2. **Don't keep tests that pin a finished transition** — an old name absent, a removed option rejected. Check that
   once in the PR that makes the change.
3. **Name a regression test after the behavior it protects,** never after an issue.
4. **Each behavior has one home.** Stage tests own logic; command tests own argument wiring, exit codes and output
   format.
5. **Exact output is pinned only by goldens,** which regenerate with one command. Other tests assert properties,
   not counts, sizes, wording or incidental values; derive tunables from their source constants. A golden pins only
   what its test is about; a part that several outputs share is pinned once.
6. **No test touches the network.**
7. **A test asserting a general behavior uses no real kind's calibration values** (base level, scaling, reason),
   so calibration changes don't break it: give it a synthetic kind or scaling, or derive the value from the registry.

## Pull requests

- Small and focused, matching one roadmap item or linked to a specific issue.
- Naming conventions: PR titles end up as commit messages on `main`. Describe the change in imperative form
("If applied, this commit/PR will [description]").
- **Fill in the [template](.github/pull_request_template.md).** The description is what people review besides the
  diff, so keep it short. Leave out what CI already shows, such as passing checks.
- **Show the visible effect under Before / after.** Required when the calibration page, a command's output, the
  narrator package or the rendered narrative changes. When nothing visible changes, say so and how you established
  it, e.g. "None: the `protectorate-short` package is byte-identical". The
  [package diff](benchmarks/README.md#the-package-diff) that CI posts backs such a claim for every sample campaign.
    - **Pages**: screenshots of the same state and crop on both sides. Reference them in the description as
      `![Before](./before.png)` and pass each file to `gh pr create` or `gh pr edit` with `--attach`, which uploads it
      and rewrites the reference. This needs a `gh` whose `gh pr create --help` lists `--attach`.
    - **Narrator package**: a small table or about five named events at most, each with why it changed, plus one line
      for the totals and must-tell verdicts. Always include unexpected and worsened results. No raw JSON diffs or
      full reports.
- **Let CI carry the full numbers.** Write the excerpt from a local run of both sides before opening the pull request,
  then trigger the [workflows](benchmarks/README.md#workflow-runs) that apply: comment `/calibration` when the change
  affects which events exist or how they score (the `calibration` label already runs it), and `/benchmarks` when it
  could affect runtime. The package diff and the package sizes are posted without asking; they do not replace your
  excerpt. Name the comments in the description instead of
  copying them. When a result or a later push contradicts the excerpt, correct the description.
