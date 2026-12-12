"""Regression tests for plain-language NLQ routing and prerequisite handling."""

from backend.services.nlq_orchestrator import _classify_intent


def test_plain_language_vegetation_routing():
    intent, params = _classify_intent("How green is this place?")
    assert intent == "spectral_index"
    assert params["index_type"] == "NDVI"


def test_plain_language_water_routing():
    intent, params = _classify_intent("Where are the lakes and rivers?")
    assert intent == "highlight_class"
    assert params["class_id"] == 7


def test_unsupported_question_still_rejected():
    intent, _ = _classify_intent("What is the average household income here?")
    assert intent == "unsupported"
