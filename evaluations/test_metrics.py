from .evaluate import summarize


def test_missing_intents_and_injected_errors_are_counted():
    records = [
        {"passed": True, "expected_intent": "FIND_DOCTOR", "intent": "FIND_DOCTOR",
         "turns": [{"ms": 1}, {"ms": 5}], "tools": [{"error": None}]},
        {"passed": False, "expected_intent": "SELECT_SLOT", "turns": [], "tools": []},
        {"passed": True, "turns": [{"ms": 12}], "tools": [{"error": "timeout"}]},
    ]
    metrics = summarize(records)
    assert metrics["task_completion"] == 2 / 3 and metrics["intent_accuracy"] == 0.5
    assert metrics["latency_ms"] == {"median": 5, "p95": 12}
    assert metrics["tool_calls"] == 2 and metrics["tool_errors"] == {"timeout": 1}
    assert metrics["token_usage"] is None
