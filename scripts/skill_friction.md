# Skill friction notes

`skill_friction.py` is the one outlet for **friction** an agent meets while running a repo skill. What friction is,
its classes and triggers, the fields of a note and when to note and post are on the agents' page,
[docs/agents/skill-friction.md](../docs/agents/skill-friction.md); this page covers the script.

It needs Python 3.11 or later, `git`, and an authenticated `gh` for `post`; it uses the standard library only.

## `note`

Validates one entry and appends it, as a JSON line, to `skill-friction.local.jsonl` at the checkout's root, which
git ignores. Each worktree has its own. The entry is stamped with:

- **commit**: the checked-out commit, with `-dirty` when tracked files differ from it;
- **state**: the `--state` hash given, or `code` for the code's calibration;
- **skill**: `--skill`, one of the skills under `.agents/skills/`.

It refuses a class or trigger outside the closed list, a trigger of another class, a missing required field, a
`--where` that is not `key=value` or repeats a key, an over-long field, and a package defect whose `--expected` does
not start "a package never/always" or "an event never/always".

## `post`

Reads the scratch file. With no notes it calls nothing and prints `Friction: none`. Otherwise it finds the one open
issue titled exactly **Skill friction**, posts every note as one comment there, prints the same text and deletes the
scratch file. When `gh` fails, the text is still printed and the scratch file stays, so a later `post` sends it.
`--repo OWNER/NAME` posts to another repository than the one `gh` infers.

Exit codes: `0` on success, `1` when `note` refuses its input or no command is given, `2` when `gh` fails or is
missing.
