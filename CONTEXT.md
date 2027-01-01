# Terra Invicta campaign history

Reconstructs a readable campaign history from Terra Invicta saves, keeping what the saves prove apart from what
the analyzer infers.

## Language

### Campaigns and saves

**Survey**:
The quick first read of a save that gives its game time and campaign identity, without analysing it.
_Avoid_: scan, probe; calibration survey (a calibration review)

**Skipped save**:
A file inside a given directory that is not a usable save; it is reported and never fails the run. A save the
user named directly that is unusable fails the run instead.
_Avoid_: ignored file, bad save

**Campaign**:
The saves of one playthrough, inferred from their shared campaign identity because the format carries no
campaign ID.
_Avoid_: group (how a campaign is formed, not what it is), game

**Campaign selector**:
What the user gives to choose one campaign among several: its key, its name, or `latest`.
_Avoid_: campaign filter

**Interval**:
The span between two consecutive saves of a campaign, analysed as one unit and keyed by its later save.
_Avoid_: pair, step

**Situation report**:
The state of the world at one save, summarised for narrative rules and the narrator.
_Avoid_: snapshot (the parsed save beneath it), world state

**Campaign analysis**:
One campaign's saves analysed in game-time order: its intervals, their events and, when asked for, its narrative
events.
_Avoid_: session, run (a run is one command invocation), sequence

### Events

**Atomic event**:
The smallest meaningful unit of campaign history: one transition between two saves, one save-carried record
entry, or one tightly reconstructed action.
_Avoid_: change (a change is the literal diff beneath an event), raw event, inferred event (inferred is a status
any event can have, not a layer between atomic and narrative)

**Narrative event**:
A higher-level event that groups related atomic events into one episode a reader recognises, such as a
takeover or a war's arc.
_Avoid_: aggregate, summary event, development

**Diplomatic reversal**:
A narrative event in which two rival nations become allies or two allied nations become rivals, either in
one observed interval or after a limited period of neutrality. The new relationship completes the reversal.
Neither nation needs to change its ties with anyone else.

**Diplomatic realignment**:
A narrative event in which a burst of diplomatic changes leaves one nation differently aligned with
several distinct partners. The burst can continue while changes remain concentrated. A change of executive
can help explain the timing, but a long-standing government can also realign.

**Episode gap**:
How long an episode can go quiet before it is over. When an actor's next event of that kind comes later than this,
it starts a new episode instead of continuing the last one. The gap is measured between gap dates.
_Avoid_: window (that is a fixed span counted from an episode's start)

**Date basis**:
How a date in campaign history is known. A _record_ date is one the game wrote down. An _interval_ date is a save's
date that only bounds the change: an interval start is the earlier save's, so the change came after it, and an
interval end is the later save's, so the change had happened by then.
_Avoid_: date precision, date source

**Gap date**:
The date an event stands at when judging an episode gap or a band hold. For an event dated by its save interval,
the midpoint of that interval; for a record-dated event, its record date. A narrative member spans its constituents'
gap dates.
_Avoid_: event date (that is the closing save), midpoint date (a record-dated event's gap date is no midpoint)

**Reading**:
A narrative event kind that judges something its constituents do not, such as the combined share of several
nations, and so declares a base level and a scaling of its own.
_Avoid_: interpretation, judging kind

**Wrapper**:
A narrative event kind that retells the event it cites with something attached, such as a cause: a trivial base,
no scaling, and the level of what it cites.
_Avoid_: decorator, annotation

**Constituent**:
An event a narrative event cites as part of what it tells: an atomic event, or a smaller narrative event. A
narrative event that includes a smaller one cites it whole, never that one's own constituents.
_Avoid_: member (a member is one particular constituent), child, part

**Exclusive constituent**:
A constituent no narrative event of another kind may cite, because the citing event's kind declares what it cites
as its own, as a merger's kind does. Events of the same kind may share it: one territory gain with several
counterparts belongs to each cession.
_Avoid_: carried event, claimed event, consumed event, absorbed event (an absorbed nation is what a merger takes
in)

**Member**:
A narrative event that a larger one groups, as a takeover wave groups takeovers, because the larger event's kind
declares it. When nothing else cites it, the narrator package tells it only inside the larger event, as a digest.
A kind may admit members only up to a level: a takeover that is major or campaign defining is never a member, and
stays a narrative event of its own.
_Avoid_: child, sub-event, wave member ("wave" is part of some event type names, not a term of its own)

**Explained event**:
An event that is not reported as a narrative event of its own because another event already accounts for it,
without citing it: a nation's democracy crossing a band because of the coup that redistributed its government, or a
transfer of regions between the two nations of an annexation reading.
_Avoid_: carried event, absorbed event, consumed event (the event that explains it is read, never consumed)

**Ambiguous**:
An inference that is one of several readings the same evidence fits; each reading is kept at one confidence level
lower and names the others as its alternatives. Readings of different evidence are not alternatives, even when they
share an actor and an interval.

**Event type**:
The stable identifier of what kind of thing an event records, such as `nation.annexation`; it appears in reports
and in the narrator package.
_Avoid_: event kind (that is the declaration, not the identifier)

**Event kind**:
The single declaration of one event type: its identifier, how an event of it is told, how much it matters, and the
attributes it carries.
_Avoid_: event type (that is only the identifier), template, event definition

**Confidence**:
How strongly the save evidence supports an event's reconstruction: high, medium or low. Independent of
significance and of status.

**Corroboration**:
Evidence that supports an event without being what it is about. It can date the event's start but never lowers
its confidence.
_Avoid_: constituent (a constituent is what the event tells)

**Role**:
The part an entity plays in a narrative event, such as its actor or one of its targets. Several entities may hold
one role.

**Statement**:
One thing a narrative event says happened, with the entities it happened between. A takeover wave over four nations
makes four statements, one per nation taken; a war makes one, which all its belligerents share.
_Avoid_: fact, claim (a nation's claim on a region), constituent (an event the narrative event cites; a statement
is what the event itself says)

**Split role** and **shared role**:
How the holders of a role divide a narrative event into statements, declared by its event kind. A split role gives
each holder a statement of its own, as a takeover wave's targets or a realignment's partners. A shared role puts
all its holders in one statement, as a war's attackers.
_Avoid_: held severally, held jointly, list role, party

**Mentions**, **centers on** and **links**:
What a narrative event does with the entities in its roles. It mentions every entity in any of its statements. It
centers on the entities in every one of its statements: a takeover wave on its faction, a war on each belligerent.
It links a set of entities when its statements connect them to each other: a wave links its faction to each nation
taken, but no two of those nations.
_Avoid_: names, is about, relates, concerns (what a must-tell entry does)

**Campaign first**:
Something no human faction had done before in the campaign, as the game itself records it: the first base on a body or
in a region of space, the first warship. The aliens may have been there earlier.
_Avoid_: milestone (a curated technology or project completion), first presence (a faction's own first hab on a body)

### Nations

**Placeholder nation**:
A nation the save keeps while it holds no regions: one not yet formed (the United Nations, the Caliphate, the Alien
Administration before it takes territory) or one left behind after it was absorbed. Its claims are part of what it
would be, not something it did: they are told with its formation (its release or breakaway), never on their own.
_Avoid_: unreleased nation, dormant nation, formable nation

**World area**:
A fixed part of the Earth's map, about a continent in size, that every region belongs to, such as Africa or Russia
and Central Asia. A nation is in the world area of its capital, so a nation that spans several areas still has one,
and a nation without a capital has none. A takeover wave is one faction's takeovers within one world area. What
happens in a region, such as alien activity, is in that region's own world area, whatever nation holds it.
_Avoid_: region (a province of a nation), continent (the Middle East is not one), bloc (a federation)

### Control of nations

**Takeover**:
A faction taking a nation's executive, or every control point of a nation whose executive it did not hold: the
nation's government changes hands.
_Avoid_: coup (one cause of a takeover among others), conquest

**Consolidation**:
A faction gaining the remaining control points of a nation whose executive it already held: it governed before and
still does, so no government changed. Every point gained within a takeover's window belongs to that takeover
instead.
_Avoid_: takeover, tightening

**Coup**:
A councilor mission that redistributes a nation's control points to the factions that raised its unrest most, with a
bonus point for the faction that ran it. A takeover it causes, and only that takeover, accounts for the coup's effect
on the nation's statistics. A regime change, the government a war's winner installs in the loser, is handled the same
way.

### Alien activity on Earth

**Crashdown**:
A downed alien craft coming to rest in a region. Only its arrival is told.
_Avoid_: splashdown, UFO crash site

**Landing**:
Aliens delivering armies from space into a region, at one point in time. What becomes of the armies is not part of it.
_Avoid_: invasion, drop

**Megafauna**:
Alien organisms spawned from alien flora in a region. No one delivers them, so they are neither a landing nor an alien
army.
_Avoid_: alien army, monsters

**Alien facility**:
A structure the aliens build in a region. Its building and its destruction are each told.
_Avoid_: alien base, alien installation

### Space warfare

**Combat**:
One space engagement as the save records it: the sides, their ships and the winner. Only combats a faction logged
are known; nothing else proves an engagement took place.
_Avoid_: battle

**Space losses**:
What one faction destroyed of another's in space over an interval, each lost ship or hab tied to that destroyer by
the save itself. A loss nothing ties to a destroyer belongs to no one.
_Avoid_: battle, battle outcome

**Theatre**:
The stretch of space a space operation is fought around: a planet with its moons, the Lagrange points between them,
and the planet's L1 and L2 with the Sun; or any other body, or a Sun–planet L3, L4 or L5, on its own. Every
asteroid is a theatre of its own.
_Avoid_: system (the solar system), region (a region is on Earth), location

**Space operation**:
Two factions' hostile space manoeuvres in one theatre over a stretch of time: the space losses either side inflicted on
the other there, told as one story with two sides. Only losses start or extend an operation. A loss the save places
nowhere joins the one operation its ships fought in, and never moves its span. A combat between the two belongs to an
operation when no other operation of theirs could claim it, and is otherwise told in none.
_Avoid_: space campaign, battle, war (a war is between nations)

**Sweep**:
The space operations the same ships fought one after another between two factions. It is not an event: each operation
names where its ships fought before.
_Avoid_: space campaign, offensive

### Research

**Technology**:
A research the whole world completes once; every faction shares it. Unlike a project, it has no actor.
_Avoid_: tech (in prose), research (the act)

**Project**:
A research one faction completes for itself; several factions can complete the same one.
_Avoid_: technology

**One-time project**:
A project the game lets only one faction ever complete: once it is done, no other faction can.
_Avoid_: unique project, global project

**Mega-engineering project**:
A one-time project that builds a crossing on Earth everyone can see, such as a bridge across a strait or a tunnel.
_Avoid_: infrastructure project, wonder

**Milestone**:
A technology or project completion the curated milestone list names, at the level the list gives it. A technology
milestone is major only when its completion is a change the public would notice in the world by itself, and no other
event tells that change's outcome. A step toward an outcome another event tells stays minor, also in a campaign
where that outcome never comes.
_Avoid_: breakthrough, achievement, first (a campaign first is what the game itself records)

### Significance

**Significance**:
How much an event matters to a campaign history, as a 0-100 score and the level whose band holds it; independent
of confidence.
_Avoid_: importance, priority, weight

**Base level**:
The significance an event kind starts from before its contributions move it: the level of the kind's ordinary
instance, neither the largest nor the smallest it records, nor an early occurrence, nor one in an unusual place.
Every event kind declares one.
_Avoid_: default level, ceiling, floor

**Contribution**:
What one source of variation adds to or takes from an event's own score, in points: its size through the kind's
share, its place through the body significance of its theatres, its novelty through its occurrence. A kind has at
most one per source. The contributions sum, the drops held at minor before the rises are added, into the own score;
the highest score the event cites comes after.
_Avoid_: share (a share is only what the size contribution is read from), lift (a lift only raises), modifier

**Context rule**:
A named judgement that sets an event's level from what the event itself says, overriding its base level.
_Avoid_: override, special case

**Body significance**:
How much a theatre matters to a campaign history on its own account, apart from what happens there, such as Jupiter
beyond the asteroid belt: ordinary, notable or frontier. One judgement of the theatre, shared by every event kind
that reads it; a kind's body adjustment says what each tier does to its events.
_Avoid_: body weight, location weight

**Body adjustment**:
The whole levels an event kind moves its events by for the body significance of their most significant theatre, up
or down: the place contribution. A tier the kind does not name moves nothing, so the tier of its ordinary instance
is left out.
_Avoid_: body lift (it may lower), place share

**Share**:
What an event's level scales with: the fraction of a measure held or moved by what the event concerns, in the same
snapshot, such as a war's contested power or a battle's contested mass. A scaled event kind declares where its
share is read from.
_Avoid_: stake, magnitude, size, weight

**Measure**:
The world total a share is a fraction of, such as nation power, population or organization strength.
_Avoid_: stake measure, metric (a nation metric is a statistic, not a measure)

**Scaling**:
How a share moves an event kind's level: a rise share and a drop share around the level the event starts from,
with every further level as wide as that one. Kinds share a scaling only when the same reason holds for both.
_Avoid_: reference, rate, clamp

**Rise share** and **drop share**:
The share at which an event rises one level above the level it starts from, and the share at which it drops one
below it. A scaling declares its rise share; without a drop share it keeps the default width. A share never drops
an event below minor.
_Avoid_: cut-off (the rise share is only the first cut-off above), threshold, reference window

**Cut-off**:
The share at which an event moves a given number of levels from the level it starts from. The rise share is the
first cut-off above and the drop share the first below; every further one is as far again, by the scaling's width.
_Avoid_: threshold, band edge

**Novelty**:
What lifts the early occurrences of an event kind above what they would otherwise score: the first rises one
level, each repeat rises less by an even step, and after the number of occurrences the novelty lasts an event
scores as any other of its kind. It is the novelty contribution, added to the event's own score beside its share,
and never lowers an event. A kind whose every event is a first by nature declares none.
_Avoid_: freshness, decay (nothing sinks below what it would otherwise score), first bonus

**Occurrence**:
An event's place among the events of its kind in one line of a campaign, counted from the first in the order the
campaign's history holds them. A trivial event is no occurrence: a novelty neither counts nor lifts it. Only the
count wears a novelty off: time since the first never restores it.
_Avoid_: ordinal, repeat count, instance number

**Nuclear share**:
The warheads a nuclear arc built or dismantled, net, as a share of the world's warheads: the larger world total of
the arc's two ends, so a share never exceeds one.
_Avoid_: arsenal share (an arsenal can mean every military asset), arsenal size

**Space program share**:
What a nation added itself to its boost and its mission control, as the mean of the two shares of the world's totals
after the growth. What came with regions it gained is left out.
_Avoid_: space share (a faction's habs and fleets), boost share (one of its two halves)

**Established hab**:
A hab whose core is known to have completed. Before that it is a staked site: no snapshot count or share counts
it, and its own events are trivial evidence.
_Avoid_: founded hab (the game's founding notice is dated at launch), launched hab

**Space share**:
A faction's share of human space holdings: the mean of its share of human established habs, weighted by tier
squared, and its share of human ship dry mass. Each total has a floor, so a share stays defined before humans hold
anything there.

**Saturation**:
The human space holdings at which space counts fully in a faction share; below it, space counts in proportion.
_Avoid_: floor (the floor only keeps a share defined; it is far smaller for habs)

**Faction share**:
A human faction's weight in the world: its Earth share (each nation's power share times the faction's share of that
nation's control points), blended with its space share in proportion to how far humans have reached the
saturation. The alien faction is the backdrop: its faction share is its Earth share alone.
_Avoid_: faction stake, faction power, faction strength

**Contested mass**:
How much of a combat was really fought: the smaller side's dry mass plus the larger side's, capped at a multiple of
the smaller one, with alien ships weighted up. A large fleet swatting a scout contests little; the outcome never
changes it.
_Avoid_: battle size, fleet size

**Stake**:
What a combat could cost at most in an even fight: the dry mass of its smaller side, over the human ships' total. It is
in the unit of a space loss, so a fleet that is wiped out loses what it staked.
_Avoid_: contested mass, which counts both sides

**Contested power**:
How much of the world's power a war really set against itself: the weaker side's power share plus the stronger
side's, capped at the multiple of the weaker one that contested mass uses. A great power crushing a defenceless
nation contests almost nothing.
_Avoid_: war size, the summed power of a war's sides

**Dry mass**:
A ship's mass without its propellant; the save's current mass includes propellant, which swings with refuelling.

### Calibration

**Editorial direction**:
What a campaign history is for, what it emphasizes and plays down, and what each significance level means to a
reader. A calibration review judges the narrator package against it, and the narrator prompt implements it.
_Avoid_: editorial stance (a stance is a councilor's public outlook), editorial policy, guidelines

**Calibration principles**:
The rules a calibration review applies to judge whether a base level, a scaling and the spread of levels in a
narrator package deliver what the editorial direction says each level means.
Each principle carries a _revision_, raised when a reason judged under the old text could now be wrong; a
clarification that changes no verdict keeps it.
_Avoid_: rules of thumb, calibration rules, guidelines, version (the page as a whole has none)

**Reason**:
Why an event kind's base level, or a scaling's shares, sit where they do: the one calibration principle applied
and what applies it in game terms ("organization churn" under *Trivial is a role*). It never restates the
principle or the level. A kind or scaling no review has judged has no reason yet and is _unexamined_. A reason
judged under an earlier revision of its principle is _stale_: possibly outdated, waiting for a review, not a fault.
_Avoid_: justification, rationale, reason line (the reason is no longer a single line naming its principle)

**Sample campaign**:
A real campaign kept in the repository as consecutive whole saves, which the benchmarks measure and a calibration
review judges against. A campaign that is a leading slice of another is not counted as a separate one. It may come
without a recollection, and then has no must-tell list.
_Avoid_: fixture (a fixture is edited test data), test campaign, benchmark save

**Coverage**:
How much the sample campaigns show of an event type or a measure: its occurrences in each one. It is thin
when only one sample campaign shows it or the occurrences are few, and a calibration change resting on thin
coverage is unconfirmed by the samples.
_Avoid_: support, sample size

**As-found report**:
The calibration report on a sample campaign at the code's state when the campaign was admitted, kept beside its
saves with the commit it was run at. It shows how the calibration so far carries over to a campaign it was not made
on, and is written once and never refreshed: neither a later import of the campaign nor a must-tell list that
arrives after admission changes it. The campaigns that were samples before admission existed have none, as the
calibration so far was made on them.
_Avoid_: baseline (the calibration report's code state), admission report

**Must-tell list**:
The episodes one sample campaign's history has to contain, written by the dev up to a declared cut-off save. It is
a review's anchor, read by the evaluation tooling only, and acknowledged to lean towards the player's faction.
_Avoid_: ground truth, expected events

**Must-tell entry**:
One item of a must-tell list: an episode with an outcome, however long it runs. It names the period it spans in the
data, the nations and factions it concerns (none for an episode about the whole world, which only events naming
no nation or faction at all can state) and the lowest level it must reach. It may name the places it happened at,
each of which an event stating it must hold, in one event or in several. A sustained process with no outcome is not an entry; it belongs to a theme's description.
_Avoid_: expected event (an entry is an episode, which events state), must-tell event, thread

**Known gap**:
A must-tell entry the package cannot tell at all yet, marked with the issue that will make it tellable. It reads
`missing` and matches no event: a placeholder until that issue is resolved.
_Avoid_: unsupported entry, todo

**Concern**:
A nation, faction or federation a must-tell entry names: a party that every event stating the entry must involve.
An entry's concerns are not everyone its episode touched. An event can state an entry only when it links all the
entry's concerns, or mentions the only one. A concern may name the role it must hold, in the event's own role
names: an event where it holds another role does not state the entry.
_Avoid_: participant, subject, involved party

**Series**:
The nations, factions or federations a must-tell entry must be told with one at a time, each a **part**: the
neighbours one nation conquers war by war. Every part needs a statement that holds it with all the entry's
concerns, in one event or in several, and the weakest part decides the entry's verdict.
_Avoid_: alternatives (a takeover's rival takeovers; and every part is needed, not any one), targets (a role)

**Theme**:
An area of a campaign that its history should follow, such as blocs and unions or alien activity on Earth. It has a
name, a description and the event types expected to state it; that list is never complete. A calibration review
can read a campaign by theme. Sharing a theme says nothing about whether two events influenced each other.
_Avoid_: family (code layout), category, thread, storyline

**Calibration review**:
One reading of the narrator packages of every reviewable sample campaign against the editorial direction, scoped
by one seed. It ends in value proposals, scoring proposals and structural findings, and records what it examined
and left alone. Two open reviews overlap only when both would judge the same deciding kind; sharing a theme or the
event types they read is no overlap, and one review handing a kind to the other is how they divide the work.
_Avoid_: audit, calibration pass, tuning session

**In review**:
What a calibration item is while a calibration review has taken it as its seed and not yet ended. The review keeps
its record on the item itself; when the review ends the item is no longer in review, though it may stay open for
what the review led to.
_Avoid_: claimed (a nation's claim is something else), assigned, locked

**Deciding kind**:
The event kind whose base level, contributions or context rule set an event's level: the event's own kind, or the
kind of the cited event that decided it. A calibration review judges a level at its deciding kind, since changing the
visible kind moves nothing the deciding kind holds.
_Avoid_: judging kind, responsible kind, root kind

**Calibration survey**:
A calibration review of the whole package that reads only deep enough to name which event kinds need a closer look,
and hands each set of them to a review of its own. It proposes nothing: it ends in calibration requests, structural
findings for content the package lacks, and evidence added to items that already ask the same thing. Its sets of
kinds do not overlap, so no two later reviews read the same events. It stays open as the queue of what it raised
until every item in it is closed.
_Avoid_: survey (the first read of a save), triage, sweep

**Seed**:
What one calibration review sets out from: a theme, an open calibration item such as a calibration request, a newly
admitted sample campaign or must-tell list, or the whole package at the dev's asking. The last three make the review
a calibration survey.
_Avoid_: trigger (what prompts a review, not what it reads), focus, target

**Calibration smell**:
A pattern in a narrator package that sends a calibration review to check the events behind it, such as one event
type filling most of a level in a period. It is computed, never judged by eye, and is neither a fault in itself,
the reason of a proposal nor a target. Smell for short.
_Avoid_: sign (the report's deltas carry signs), guard rail, warning, check

**Smell threshold**:
The number at which a calibration smell is raised, including the smallest count it needs so that a quiet period
raises none. It decides only when a review looks and describes no healthy package.
_Avoid_: bound, limit, target, guard rail

**Value proposal**:
A proposed change to a base level, a rise or drop share, the scaling an event kind uses, its novelty (how many
occurrences it lasts, or none) or its body adjustment (the levels each tier moves its events by, or none): anything
a calibration state can try before any code changes. It covers one
shift, or a group of related shifts, under one reason stated about a class of events.
_Avoid_: tier (a) proposal, tuning change, tweak

**Scoring proposal**:
A proposed change to how a level is computed: where a share or a place is read from, a measure, a context rule or
how a contribution turns its input into points. The dev agrees to it before it changes any real score.
_Avoid_: tier (b) proposal, rule change (a narrative rule is not scoring)

**Structural finding**:
A fault a calibration review reports and proposes no change for, because fixing it means changing what exists to
be scored: an event kind, a narrative rule or the content of the narrator package. It is a fault against the
editorial direction; one that a hard rule could forbid is friction instead. The dev judges it. Once the dev has
decided how to fix it, it is no longer a finding but ordinary build work: a reported discrepancy has become a plan
of action, and no further review reads it.
_Avoid_: tier (c) proposal, structural proposal, modelling issue

**Calibration request**:
An observation that something scores oddly, raised outside the calibration review that will work it out, by whoever
noticed it: an implementor leaving a follow-up, a reader of a narration, or a calibration survey handing on a set of
event kinds. It proposes nothing and asks for the event kinds or
themes it names to be calibrated; a calibration review can take it as its seed. It stays open until everything it
led to is merged, declined or built, so an open request always means something about it is left. It waits on the
dev's triage only when whether to act on it at all is unclear; the questions a review asks the dev are part of the
review.
_Avoid_: follow-up, calibration ticket, calibration bug, open question

**Friction**:
Something that made an agent's run of a skill slower or its result less trustworthy, and is not what the run set
out to produce. It is one of three classes: tooling (a command failed, misled, or was missing, so the agent built
its own or extracted by hand), instructions (the skill or a doc was unclear, contradictory or silent, so the agent
chose), or package defect (an event that is wrong, incomplete or missing in a way a hard rule could forbid, whether
or not the run was judging that event). The agent notes it with the workaround it took and carries on. A missing
command or a silent instruction is friction only when a run on another subject would meet it too; answering a question
about the run's own subject is part of the run. A fault that takes the editorial direction to call a fault is a
calibration item, never friction.
_Avoid_: pain point, feedback, retrospective, structural finding (a fault judged against the editorial direction)

**Draft share**:
A share tried on the events of an existing event type before its kind declares one, so its scaling can be chosen
first. It is scored beside the real events and never changes their scores.
_Avoid_: draft stake, design series, series builder

**Calibration table**:
Every event of the sample campaigns, scored at the code's defaults, with what a calibration state needs to score it
again. It is extracted from the saves once per version of the code and replayed many times; an extraction from an
empty cache and a rebuild of an outdated table are the same work.
_Avoid_: calibration cache (the cache is where the table is kept), dataset, build

**Calibration state**:
What a replay of the calibration table is asked: the levers it tries, the enabled campaigns and a type filter. It
is the code's when it tries no lever, whatever it enables or filters. A tried base level stands where the kind's own
would, so a context rule that decides still overrides it. A novelty can be tried on any event type and a body
adjustment on one with a place reading, or none on one that declares it.
_Avoid_: scenario, what-if, trial base level

**Lever**:
One thing a calibration state can try in place of the code's: a scaling's rise or drop share, the scaling an event
type uses, its base level, its novelty, its body adjustment, its context rule switched off, or the base level of a
draft share. The enabled campaigns and the type filter are not levers: they choose what is replayed, not how it
scores.
_Avoid_: knob, parameter, override (a context rule overrides a base level), switch

**Calibration view**:
One way of reading a replay of the calibration table, asked of the calibration report by name, such as the events
of each period or the must-tell entries with their verdicts. Several can be asked for at once; each reads the same
replay, the calibration state against the code's. View for short.
_Avoid_: report (everything the command prints), readout (what the report prints when no view is asked for),
reading (a narrative event kind)

### Narration

**Narrator package**:
The campaign history as handed to a language model or a reader who wants facts without prose: narrative events and
the campaign's context, and for audit the atomic events they cite. The model reads only the narrative events.
_Avoid_: export, events JSON

**Tier**:
How the narrator package tells an event: top-level (told on its own), member (told inside its group), cited only
(reached only through what a top-level event cites), explained (explained by a told event without being cited) or
below (a narrative event the package leaves out).
_Avoid_: placement, layer (atomic and narrative are layers, not tiers)

**Digest**:
A narrative event listed only by what identifies it: its type, level, span and who it concerns, because something
else tells it. A member is a digest, told inside its group and with its group's certainty, which is never above
its own; a narrative event recalled from an earlier chapter is another. The two differ in shape. A member digest is
told in its chapter, so it names who it concerns and says how its start is known. A recalled digest is only referred
back to, so it gives who it concerns by ID alone.
_Avoid_: headline (a headline narrative event is one told on its own), summary, stub

**Trim**:
To leave out of the narrator package, or of what a chapter carries of it, what its reader never reads or what
another field already states. A number may be shortened (fewer digits, GDP in billions), but nothing is reworded:
that is a plain term's job. The full report is never trimmed.
_Avoid_: slim, prune, strip, narrator form (the trimmed report is the narrator package)

**Chapter**:
A run of consecutive whole intervals of the narrator package, small enough to be told in one model request. Its
bounds follow how much it has to tell, not the calendar.
_Avoid_: section (a section is one stretch of the story inside a chapter, cut by what happened), part

**Narrative weight**:
How much narrative a chapter is compelled to cover: its top-level narrative events, each counted by significance,
with trivial ones counting nothing. Each continuing development with new material earns half its usual weight once per chapter.
Members, recalled digests and repeated standings add nothing. The default length grows with this weight.
A specified length is shared in proportion to it.
_Avoid_: event count, chapter size (size is the request's tokens)

**Minimum interval cost**:
The tokens of the smallest request any chapter holding an interval can be: that interval as a chapter of its own,
every earlier interval told before it. A campaign fits an input budget only when every
interval's minimum cost does.
_Avoid_: interval floor, interval size (size is the request's tokens)

**Cost chart**:
A chart of where a campaign's request tokens go: each interval's minimum cost and, when there is a plan, each
planned chapter's request, split into their parts against the input budgets. A comparison of two revisions shows
the head's parts and the base's total.
_Avoid_: size chart, budget chart, report (the report is the comparison's Markdown)

**Package diff**:
How the narrator package of the sample campaigns differs between two revisions: its edits, grouped by edit pattern,
what became of each kind's episodes, and the narrative events only one side has. It also shows what the chapters
change by themselves, planned from one package by both revisions. It shows how the content changes, not how much its
size does.
_Avoid_: digest (a digest is a narrative event), package metrics (those are sizes), calibration evidence (that is what
crosses the package level and the must-tell verdicts)

**Re-identified event**:
One narrative event under two IDs in a package diff, because its ID holds a date that moved. Both have the same type,
center on the same entities and overlap in time.
_Avoid_: renamed event, matched event (that includes the events that keep their ID)

**Edit**:
One field that a package diff finds added, removed or changed in something both revisions have, such as a narrative
event or a nation of a situation report.
_Avoid_: change (a change is the literal diff beneath an event), delta

**Edit pattern**:
The edits that always occur together: the same fields, edited the same way, in the same narrative events or other
parts of the package. Every edit belongs to exactly one pattern.
_Avoid_: structural change, rule (a rule builds narrative events)

**Standing**:
What a narrative event shows at one save inside its span: its attributes, who it concerns and whether it is still
open, judged only from what happened up to that save. It is not an event of its own; its ID, type, level and start
are the event's. A chapter carries any development that runs past it as its standing at the chapter's closing save.
_Avoid_: snapshot (the parsed save), partial event, interim state

**Continuing development**:
A narrative event told in an earlier chapter with something the chapter tells happening inside this one: a
development the chapter tells, or a part of its own with figures to tell there. The chapter carries it as already
told, with its cumulative standing at the chapter's closing save, its constituents here and any identifiable
progress since the opening save. An open development with nothing in the chapter, or only a development the
chapter does not tell, is not continuing there.
_Avoid_: carried-over event, running event, open event (open means still running at the last save)

**Councilor article**:
A neutral, public-perception piece about one notable councilor, told from its councilor brief in one model
request.
_Avoid_: profile, biography

**Councilor brief**:
The model-facing rendering of the councilor dossier's header and one entry, embedded in the article request. The
only layer that omits, rewords or bands what the dossier holds; it is not a file of its own.
_Avoid_: summary, prompt data

**Plain term**:
The wording a narrator or councilor request uses in place of a game term the model would quote as jargon, such as
launch capacity for boost. Only the request carries it; the narrator package and the dossier keep the game term.
Names, IDs and event types are never replaced.
_Avoid_: translation, alias, rewording layer, presentation layer

**Stance**:
The public outlook a councilor brief gives in place of a faction, such as accommodationist for the Protectorate.
The councilor prompt explains each stance; no faction name reaches an article request.
_Avoid_: faction, ideology label

**Run directory**:
The folder a narration writes and later reads back: its plan or dossier, the minimum interval costs and their cost
chart (both written also when the campaign does not fit), one request per chapter or article, one response record per completed one, and the
assembled document with its manifest.
_Avoid_: output directory, DIR

**Response record**:
The stored answer to one request, together with the settings it was sent with.
_Avoid_: response file, completion

**Kept response**:
A response record reused by a later run because its request and the settings it was sent with are unchanged.
_Avoid_: cached response, stored response
