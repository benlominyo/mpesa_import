from __future__ import annotations

import pytest

from finance_workflow.api.previews import PreviewBusy, PreviewRegistry, PreviewRejected
from finance_workflow.models import ChangePreview


def _preview() -> ChangePreview:
    return ChangePreview(
        source_fingerprint="synthetic-source",
        taxonomy_fingerprint="synthetic-taxonomy",
        row_proposals=(),
        duplicate_candidates=(),
    )


def test_rejected_apply_leaves_preview_open_for_correction() -> None:
    registry = PreviewRegistry()
    session = registry.create(_preview(), "synthetic-digest")

    def reject(_session):
        raise PreviewRejected("apply_rejected", "The preview failed final validation and was not applied.")

    with pytest.raises(PreviewRejected):
        registry.apply(session.preview_id, reject)

    registry.resolve(session.preview_id, _preview())
    assert registry.apply(session.preview_id, lambda _s: "applied") == "applied"


def test_successful_apply_consumes_preview() -> None:
    registry = PreviewRegistry()
    session = registry.create(_preview(), "synthetic-digest")
    assert registry.apply(session.preview_id, lambda _s: "applied") == "applied"

    with pytest.raises(PreviewBusy):
        registry.apply(session.preview_id, lambda _s: "again")
    with pytest.raises(PreviewBusy):
        registry.resolve(session.preview_id, _preview())


def test_activity_keeps_preview_alive(monkeypatch) -> None:
    from finance_workflow.api import previews
    from finance_workflow.api.previews import PreviewExpired

    clock = [1000.0]
    monkeypatch.setattr(previews.time, "time", lambda: clock[0])
    registry = PreviewRegistry(ttl_seconds=60)
    session = registry.create(_preview(), "synthetic-digest")

    clock[0] = 1050.0
    registry.resolve(session.preview_id, _preview())
    clock[0] = 1100.0  # past the first deadline, inside the renewed one
    registry.resolve(session.preview_id, _preview())
    clock[0] = 1161.0
    with pytest.raises(PreviewExpired):
        registry.get(session.preview_id)


def test_default_idle_limit_is_twelve_hours() -> None:
    assert previews_ttl() == 12 * 60 * 60


def previews_ttl() -> int:
    from finance_workflow.api.previews import PREVIEW_TTL_SECONDS

    return PREVIEW_TTL_SECONDS
