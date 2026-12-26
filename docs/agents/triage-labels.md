# Triage Labels

The skills speak in terms of five canonical triage roles. This file maps those roles to the actual label strings used in this repo's issue tracker.

| Label in mattpocock/skills | Label in our tracker | Meaning                                  |
| -------------------------- | -------------------- | ---------------------------------------- |
| `needs-triage`             | `needs-triage`       | Maintainer needs to evaluate this issue  |
| `needs-info`               | `needs-info`         | Waiting on reporter for more information |
| `ready-for-agent`          | `ready-for-agent`    | Fully specified, ready for an AFK agent  |
| `ready-for-human`          | `ready-for-human`    | Requires human implementation            |
| `wontfix`                  | `wontfix`            | Will not be actioned                     |
| none, ours only            | `needs-design`       | Wanted, waits for a design session       |

When a skill mentions a role (e.g. "apply the AFK-ready triage label"), use the corresponding label string from this table.

Edit the right-hand column to match whatever vocabulary you actually use.

## `needs-triage` or `needs-design`

`needs-triage` can be picked up at any time: it needs a decision, a refinement or a few answers. `needs-design` waits
until a maintainer decides the moment is right for a dedicated design session. An issue is `needs-design` when all
three hold:

1. **Wanted.** A maintainer wants the outcome, even if how to reach it, or whether the saves allow it, is still open.
   An idea that may not be worth doing is `needs-triage`.
2. **Unshaped.** It states an idea, and what to build has yet to be worked out. Specific questions about a known gap
   are `needs-triage`. Size does not decide: a small idea can need design.
3. **Can wait.** It adds something new. A bug, wrong output or tooling friction is `needs-triage`.

These are usually a maintainer's own ideas. An agent's finding stays `needs-triage` unless a maintainer moves it. When
in doubt, use `needs-triage`. [Design issues](issue-tracker.md#design-issues) says who applies the label and how an
issue leaves it.

## Calibration members

On a [calibration registry](../../scripts/calibration_registry.md) member, `needs-triage` means only that whether to
act on it at all is unclear, and a structural finding waits on it until the dev decides how to fix it. A request
whose worth is clear is `ready-for-agent`: the questions a review asks the dev at its checkpoint are part of the
review, not triage. A member a review holds also carries `in-review`, which is no triage state. A member never carries
`needs-design`.
