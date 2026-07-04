"""TQL field whitelist hardening. Spec: SPEC_5 §20, AGENTS SQL boundary rule."""

from __future__ import annotations

from tracelens_server.search.fields import DEFERRED_EVENT_FIELDS, EVENT_TYPE_FIELDS
from tracelens_server.storage.extract import extract_row
from tracelens_server.storage.sqlite import _EVENT_COLUMNS

from .helpers import make_event


def test_event_field_whitelist_uses_only_current_hot_columns():
    for _event_type, (_body_type, fields) in EVENT_TYPE_FIELDS.items():
        for expr in fields.values():
            assert expr.startswith("col:")
            assert not expr.startswith("json:")
            assert expr.removeprefix("col:") in _EVENT_COLUMNS


def test_deferred_json_backed_fields_are_explicitly_not_advertised():
    advertised = {
        event_type: set(fields) for event_type, (_body_type, fields) in EVENT_TYPE_FIELDS.items()
    }
    for event_type, deferred_fields in DEFERRED_EVENT_FIELDS.items():
        assert set(deferred_fields).isdisjoint(advertised.get(event_type, set()))


def test_model_request_provider_hot_column_is_populated():
    row = extract_row(
        make_event(body_type="model_request", provider="openai"),
        received_at="2026-01-01T00:00:00+00:00",
        cost_usd_override=None,
    )

    assert row["body_type"] == "model_request"
    assert row["provider"] == "openai"
