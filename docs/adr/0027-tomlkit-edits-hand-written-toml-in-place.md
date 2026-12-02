# tomlkit edits hand-written TOML in place

A must-tell list is written by hand and by an agent together: comments that record a decision, entries grouped and
ordered as the dev reads them. Finishing a list rewrites every draft in it, and the tooling must do that without
losing what the hand wrote. The standard library reads TOML (`tomllib`) but cannot write it.

- **`tomlkit` is a runtime dependency, pinned to one version.** It is the project's first, and not an optional extra, because the command that uses it ships in the CLI. It parses a TOML file into
  a document that keeps comments, order and layout, and writes it back with only the edited values changed.
- **Only tooling that edits a hand-written file uses it.** Every other reader keeps `tomllib`, so the product's
  analysis path depends on nothing outside the standard library.
- **The pin moves deliberately.** Keeping a replaced key where it stood relies on more of the library than its
  documented surface, so a new version is taken on purpose, never by a range.

## Considered options

- **Writing the file with a hand-made TOML emitter.** Rejected: it would drop every comment, or need a parser of our
  own to keep them, which is the library written again.
- **Line-based text edits.** Rejected: a draft's keys may sit in any order, span lines or carry inline comments, and
  a regex that handles each case is a fragile parser.
- **Leaving the edit to the agent, as before.** Rejected: agents wrote throwaway scripts to do it at every step, and
  nothing checked that the finished entries still matched the judged events.

Tracked in #763.
