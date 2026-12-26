# Issue tracker: GitHub

Issues and specs for this repo live as GitHub issues. Use the `gh` CLI for all operations.

## Conventions

- **Create an issue**: `gh issue create --title "..." --body "..."`. Use a heredoc for multi-line bodies. An
  issue about event significance calibration is filed with `python scripts/calibration_registry.py file` instead
  ([Filing a member](../../scripts/calibration_registry.md#filing-a-member)); the `calibration` label is never
  applied by hand.
- **Read an issue**: `gh issue view <number> --json number,title,state,labels,body,comments`. Not `--comments`: outside a
  terminal it prints the comments without the body.
- **List issues**: `gh issue list --state open --json number,title,body,labels,comments --jq '[.[] | {number, title, body, labels: [.labels[].name], comments: [.comments[].body]}]'` with appropriate `--label` and `--state` filters.
- **Comment on an issue**: `gh issue comment <number> --body "..."`
- **Apply / remove labels**: `gh issue edit <number> --add-label "..."` / `--remove-label "..."`
- **Close**: `gh issue close <number> --comment "..."`

Infer the repo from `git remote -v`; `gh` does this automatically when run inside a clone.

## Triage in this repo

`/triage` runs as written, with these rules on top.

- **No category is required.** Add `bug` to something broken, or `enhancement` to end-user-visible feature work,
  only when one fits. Structural work such as refactoring or hardening carries neither.
- **The issue Type belongs to the maintainers.** Triage never sets or changes it. It only reads the Type to find
  trackers.
- **Labels.** A triaged issue carries one state from [triage-labels.md](triage-labels.md) and every area label that
  fits: `narrative`, `llm`, `tooling`, `optimization`, `ux`, `unknown-states`, and `experiment` for an exploration
  whose outcome may be a decision rather than code.
- **Trackers are never triaged.** An issue of Type `Tracker` stays open by design and collects other work. List
  trackers with `gh api 'repos/{owner}/{repo}/issues?type=Tracker&state=open'`. A tracker carries no state label,
  and discovery leaves it out, as it does an open `wayfinder:map`. What they collect is routed elsewhere: the
  **Skill friction** run comments go to `/friction-triage`, and a map's children go to `/wayfinder`.
- **`needs-design` issues are not candidates.** Discovery leaves them out and never suggests one as next work; see
  [Design issues](#design-issues).
- **Calibration members follow the registry.** Issues labelled `calibration` are
  [registry](../../scripts/calibration_registry.md) members. In discovery they form a bucket of their own, read from
  `python scripts/calibration_registry.py --json` and ordered as the [`calibration`](../../.agents/skills/calibration/SKILL.md)
  skill orders `needs-triage` requests. On a member:
  - add no category label; its `Calibration:` line is its kind;
  - move it only from `needs-triage` to `ready-for-agent`, or close it as `wontfix` or `duplicate`; never touch an
    item labelled `in-review`, which a review holds;
  - post no agent brief: the body is the brief, and a request's closing line says how to pick it up. Comment only on
    what triage decided that the body lacks;
  - never edit the `Calibration:` or `Touches:` line; the `Calibration registry` workflow checks both.

  An unlabelled issue that turns out to be about significance gets the `calibration` label. The workflow then
  repairs its body or marks it.

## Design issues

A `needs-design` issue is wanted, but waits for a design session. [triage-labels.md](triage-labels.md#needs-triage-or-needs-design)
says what separates it from `needs-triage`.

- **Applying it is a maintainer's decision**, made in triage or when asking for the issue to be filed. It replaces
  `needs-triage`. An agent that files an issue on its own uses `needs-triage`, and may suggest `needs-design` in the body.
- **Only a maintainer starts the session**, by naming the issue. An agent never picks one up by itself.
- **The session decides how the issue leaves the state:**
  - settled: `ready-for-agent` or `ready-for-human`, or split into sub-issues that carry those labels;
  - dropped: closed as `wontfix`;
  - unfinished: it keeps `needs-design`, with a comment on what was settled.

## Pull requests as a triage surface

**PRs as a request surface: no.** _(Set to `yes` if this repo treats external PRs as feature requests; `/triage` reads this flag.)_

When set to `yes`, PRs run through the same labels and states as issues, using the `gh pr` equivalents:

- **Read a PR**: `gh pr view <number> --json number,title,state,labels,body,comments,reviews` and `gh pr diff <number>` for the diff.
- **List external PRs for triage**: `gh pr list --state open --json number,title,body,labels,author,authorAssociation,comments` then keep only `authorAssociation` of `CONTRIBUTOR`, `FIRST_TIME_CONTRIBUTOR`, or `NONE` (drop `OWNER`/`MEMBER`/`COLLABORATOR`).
- **Comment / label / close**: `gh pr comment`, `gh pr edit --add-label`/`--remove-label`, `gh pr close`.

GitHub shares one number space across issues and PRs, so a bare `#42` may be either: resolve with `gh pr view 42` and fall back to `gh issue view 42`.

## When a skill says "publish to the issue tracker"

Create a GitHub issue.

## When a skill says "fetch the relevant ticket"

Run `gh issue view <number> --json number,title,state,labels,body,comments`.

## Wayfinding operations

Used by `/wayfinder`. The **map** is a single issue with **child** issues as tickets.

- **Map**: a single issue labelled `wayfinder:map`, holding the Notes / Decisions-so-far / Fog body. `gh issue create --label wayfinder:map`.
- **Child ticket**: an issue linked to the map as a GitHub sub-issue (`gh api` on the sub-issues endpoint). Where sub-issues aren't enabled, add the child to a task list in the map body and put `Part of #<map>` at the top of the child body. Labels: `wayfinder:<type>` (`research`/`prototype`/`grilling`/`task`). Once claimed, the ticket is assigned to the driving dev.
- **Blocking**: GitHub's **native issue dependencies**, the canonical, UI-visible representation. Add an edge with `gh api --method POST repos/<owner>/<repo>/issues/<child>/dependencies/blocked_by -F issue_id=<blocker-db-id>`, where `<blocker-db-id>` is the blocker's numeric **database id** (`gh api repos/<owner>/<repo>/issues/<n> --jq .id`, _not_ the `#number` or `node_id`). GitHub reports `issue_dependencies_summary.blocked_by` (open blockers only, the live gate). Where dependencies aren't available, fall back to a `Blocked by: #<n>, #<n>` line at the top of the child body. A ticket is unblocked when every blocker is closed.
- **Frontier query**: list the map's open children (`gh issue list --state open`, scoped to the map's sub-issues / task list), drop any with an open blocker (`issue_dependencies_summary.blocked_by > 0`, or an open issue in the `Blocked by` line) or an assignee; first in map order wins.
- **Claim**: `gh issue edit <n> --add-assignee @me`, the session's first write.
- **Resolve**: `gh issue comment <n> --body "<answer>"`, then `gh issue close <n>`, then append a context pointer (gist + link) to the map's Decisions-so-far.
