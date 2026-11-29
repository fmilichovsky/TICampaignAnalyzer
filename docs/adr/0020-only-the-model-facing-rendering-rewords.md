# Only the model-facing rendering rewords

A model reads a rendering of an artifact that stays close to the game data. Code and reviewers read the artifact;
only the rendering rewords it.

## Councilor articles

A councilor article is told from a councilor brief, not from the dossier. The dossier stays the audit artifact;
the brief is what the model reads.

- **The dossier holds game names, measurements and classifications.** It stays close to the game data, so a
  reader can check an article against the save it came from.
- **Classification stays in the dossier.** Organization category and origin, trait groups and the groups withheld,
  policy shares and mission counting are judgements about the data, made once and auditable.
- **The brief is the only place where wording, banding and omission happen.** Labels become plain phrases, numbers
  become words, and fields the article must not use are left out before the model sees them. What must never
  appear in an article is removed rather than forbidden by the prompt.
- **The brief is not a file of its own.** It is what the request embeds, so it is inspectable in the run
  directory's requests, and the requests stay a function of the dossier alone.

The cost is accepted: once the existing translations and bands move into the brief, `dossier.json` reads less
plainly to a person.

## Chapters

- **A chapter request uses plain terms; the narrator package keeps game terms.** A game term a model would quote
  as jargon or misread is replaced only in the request. The chapter planner, the calibration report and the
  must-tell lists read the package, so nothing they read is renamed for the model's sake.
- **Only words change.** Names, IDs and event types stay as they are, and no number becomes a word: every number
  in a history comes from the package, and an event type is what prose and reports cite.
- **Omission stays in the narrator package.** The package is already the narrator's selection, and the full report
  is the audit form, so what the narrator never reads is left out of the package. A chapter drops only what its
  slicing makes redundant.
- **The request is not a file of its own here either.** It is inspectable in the run directory's requests.

## Considered options

- **Forbidding audit fields or explaining game terms in the prompt.** It was rejected because a model quotes what
  it is shown, budget models most of all, and every forbidden field or glossed term costs prompt lines.
- **Rewording inside the dossier.** It was rejected because the audit artifact would drift from the game data, and
  modifications would be split between two layers.
- **A separate brief file in the run directory.** It was rejected because the request already holds the brief, and
  a second copy could disagree with it.
- **Plain terms in the narrator package.** It was rejected because the planner and the calibration tooling would
  read display names, and a reviewer moving between the package and the audit form would meet two vocabularies.
- **All narrator omission and wording in the chapter request**, with the package close to the full report. It was
  rejected because the package is already the narrator's selection; moving its cuts into the request would add a
  layer and buy nothing.

Tracked in #395 and #295.
