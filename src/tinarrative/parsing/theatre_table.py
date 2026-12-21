"""The theatres a save holds that the body significance table (``model.body_significance``) has no row for."""

from __future__ import annotations

from ..model.body_significance import BODY_SIGNIFICANCE
from ..model.snapshot import SaveSnapshot
from ..model.theatres import Theatres
from .unknowns import UnknownCollector

TEMPLATE_FIELD = "templateName"


def report_untabled_theatres(snapshot: SaveSnapshot, collector: UnknownCollector) -> None:
    """Report each theatre anchor of ``snapshot`` whose ``templateName`` the table lacks, once per template; such a
    theatre is ordinary until the table gets a row for it."""
    theatres = Theatres(snapshot)
    states = {state.ref.entity_id: state for state in (*snapshot.space_bodies, *snapshot.lagrange_points)}
    found = (theatres.of(state.ref) for state in states.values())
    anchors = {ref.entity_id for ref in found if ref is not None}
    for anchor in sorted(anchors, key=lambda entity: entity.sort_key):
        state = states.get(anchor)
        template = state.get(TEMPLATE_FIELD) if state is not None else None
        if state is not None and isinstance(template, str) and template not in BODY_SIGNIFICANCE:
            collector.untabled_value(state.ref.state_type or "", TEMPLATE_FIELD, template)
