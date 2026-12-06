# The role rule reads statements, not holder counts

The calibration report's role rule decides which nations, factions and federations an event is about. The must-tell
view's candidates, crowd and blind spots, the events view's `--concern`, the crowding view, the repeats smell and the
compare comment's stable key all read it. Before this decision it counted a role's holders as concerns only while
the role had at most three of them. A holder count stood in for what the event says, and it failed in both
directions:

- A war arc with four attackers was about none of them.
- A realignment with five partners, under a higher cap, read as stating a bloc between any two of them.
- At any value, a realignment with three partners was about all of them and one with four about none.

The rule now reads what the event says.

- **A narrative event makes one or more statements.** Each holds the nations, factions and federations the event
  says something happened between.
- **The event kind declares how a role divides into statements.** A split role gives each holder a statement of its
  own, as a takeover wave's targets. A shared role puts all its holders in one, as a war's attackers. The test: a
  role is shared when the event says something about its holders with each other. The declaration sits on the kind
  ([ADR-0001](0001-event-kinds-contract-declarations-implementations.md)), and the calibration table carries it on
  each narrative row.
- **An undeclared role reads as split.** A role that several holders hold without a declaration is a finding, not
  an error: the smells view raises it, and a test fails when a sample or fixture event has one. Nothing raises on a
  user's save.
- **An atomic or reconstructed row has no roles.** It is one shared statement of the nations, factions and
  federations it names.
- **Readers choose a relation, not a cap.** An event mentions every entity in any statement, centers on those in
  every statement, and links a set when one statement holds them all. A must-tell candidate links every concern
  (mentions a lone one). The crowd, the crowding view, repeats and the stable key read what an event centers on. An
  entry about the whole world matches events that mention nobody.
- **The narrator package does not change.** Only the kinds and the calibration table carry the declaration.

## Considered options

- **A cap at another value.** It was rejected because no value is right. Each one still makes a realignment about
  all its partners on one side of it and about none on the other, and a war about none of its belligerents once
  enough nations join it.
- **No cap, counting every holder.** It was rejected because it makes a realignment with dozens of partners, or a
  takeover wave, a candidate for any two of the nations it names, which it does not state together.
- **Declaring roles as parties or lists.** It was rejected because it names what a role holds, not how the event
  relates its holders. A list of targets can be one statement (a war's defenders) or many (a wave's nations), so the
  rule would still need the split.

Tracked in #858.
