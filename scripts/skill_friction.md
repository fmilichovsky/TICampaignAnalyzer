# Skill friction notes

`skill_friction.py` is the one outlet for **friction** an agent meets while running a repo skill. What friction is,
its classes and triggers, the fields of a note and when to note and post are on the agents' page,
[docs/agents/skill-friction.md](../docs/agents/skill-friction.md); this page covers the script. Its `triage`
commands serve the `friction-triage` skill, which turns the collector's comments into issues.

It needs Python 3.11 or later, `git`, and an authenticated `gh` for `post` and `triage`; it uses the standard
library only.

## `note`

Validates one entry and appends it, as a JSON line, to `skill-friction.local.jsonl` at the checkout's root, which
git ignores. Each worktree has its own. The entry is stamped with:

- **commit**: the checked-out commit, with `-dirty` when tracked files differ from it;
- **state**: the `--state` hash given, or `code` for the code's calibration;
- **skill**: `--skill`, one of the skills under `.agents/skills/`.

It refuses a class or trigger outside the closed list, a trigger of another class, a missing required field, a
`--where` that is not `key=value` or repeats a key, an over-long field, a field that spans several lines (a posted
comment could not be read back), and a package defect whose `--expected` does
not start "a package never/always" or "an event never/always".

## `post`

Reads the scratch file. With no notes it calls nothing and prints `Friction: none`. Otherwise it finds the one open
issue titled exactly **Skill friction**, posts every note as one comment there, prints the same text and deletes the
scratch file. Each note is a fenced `text` block of `key: value` lines, one per field it has, `skill` first.
When `gh` fails, the text is still printed and the scratch file stays, so a later `post` sends it.
`--repo OWNER/NAME` posts to another repository than the one `gh` infers.

## `triage`

The collector's triage: its markers, its scope, filing and reproduction. A **marker** is a comment whose first line
is `Friction triage: claim`, `Friction triage: result` or `Friction triage: superseded by <url>`; a claim's scope is
every run comment after the latest result and before the claim. Every command that edits or deletes a comment
first checks that it is a claim, and refuses anything else, so a run comment is never edited; `resolve` only hides
run comments its own result names. All but `reproduce` take `--repo OWNER/NAME`.

| Command | Does |
| --- | --- |
| `claim` | Posts a claim and prints `claim <id> <url>` and the number of run comments in its scope. |
| `scope --claim ID` | Prints the scope as JSON: the run comments, their entries read back into fields with their `source` url, any block that did not parse under `unparsed`, and every earlier result's body. An entry posted before the `skill` line takes its skill from the comment's header. |
| `supersede STALE --claim ID` | Edits the stale claim into `superseded by` your claim's url and hides it as outdated. |
| `withdraw --claim ID` | Deletes your claim. |
| `result --claim ID --body-file F` | Edits your claim into the result: the marker line, then the file's text. |
| `resolve --claim ID` | Reads the result's table and hides as resolved each run comment in its scope whose rows all have a filed outcome: one with a row whose outcome is empty or starts `dropped` stays in view, as does one no row names. A url that is no run comment in the scope is reported and left alone. Hiding is GitHub's minimize (GraphQL `minimizeComment`): the text stays, and the API still returns it. |
| `file --class C --title T --body-file F --source URL... [--enhancement]` | Creates an issue labelled by class (`tooling`, `documentation` for instructions, `bug` for a package defect), or `enhancement` with `--enhancement`, and `needs-triage`, the source links appended; prints its url. |
| `reproduce --at COMMIT [--campaign NAME...] -- COMMAND` | Runs a noted `tinarrative` command in a throwaway worktree of the commit (a `-dirty` suffix dropped), with the checkout's `.venv` (set up first when missing or stale) and the worktree's `src`; with `--campaign`, once per campaign in place of the command's own. Prints each run's exit code and output, then removes the worktree. |

## Exit codes

`0` on success; `1` when `note` refuses its input, no command is given, a `triage` command names a comment that is
no claim, or `reproduce` cannot create its worktree; `2` when `gh` fails or is missing; `3` when `triage claim` or
`triage scope` finds another open claim in the range.
