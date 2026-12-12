"""The agent's Kafka events must match the shared event contract."""
from sql_agent import agent
from sql_agent.events import publish
from sql_agent.events.validation import validate
import json


def _report(sql="SELECT nme FROM customers WHERE city = 'Cairo'"):
    return agent.analyze(sql)


def test_events_are_off_by_default(monkeypatch, tmp_path):
    monkeypatch.setattr(agent, "LLM_FN", lambda *a, **k: None)
    monkeypatch.setattr(agent, "AUDIT_LOG", str(tmp_path / "audit.jsonl"))
    monkeypatch.delenv("AGENT_PUBLISH_EVENTS", raising=False)
    assert publish.publish(_report()) is None


def test_analysis_and_feedback_events_match_the_schema(monkeypatch, tmp_path):
    monkeypatch.setattr(agent, "LLM_FN", lambda *a, **k: None)
    monkeypatch.setattr(agent, "AUDIT_LOG", str(tmp_path / "audit.jsonl"))
    rep = _report()
    for event_type, report in [("query_analyzed", rep),
                               ("feedback", agent.approve_correction(rep))]:
        event = publish.build_event(report, event_type=event_type, user_id="u1", session_id="s1")
        _, errors = validate(json.dumps(event).encode())
        assert errors == [], errors
    assert event["approved"] is True
    assert event["error_categories"] == ["INVALID_COLUMN"]
    assert event["analysis_status"] == "fixed_verified"


def test_publish_sends_to_the_raw_topic_and_never_raises(monkeypatch, tmp_path):
    monkeypatch.setattr(agent, "LLM_FN", lambda *a, **k: None)
    monkeypatch.setattr(agent, "AUDIT_LOG", str(tmp_path / "audit.jsonl"))
    sent = []

    class FakeProducer:
        def send_event(self, topic, event):
            sent.append((topic, event))

        def flush(self, timeout=None):
            return 0

    monkeypatch.setenv("AGENT_PUBLISH_EVENTS", "1")
    monkeypatch.setattr(publish, "_producer", FakeProducer())
    agent.analyze("SELECT name FROM custumers", user_id="u7", session_id="s7")
    assert sent and sent[0][0] == "sql_queries"
    assert sent[0][1]["user_id"] == "u7"

    class BrokenProducer:
        def send_event(self, topic, event):
            raise RuntimeError("kafka down")

    monkeypatch.setattr(publish, "_producer", BrokenProducer())
    rep = agent.analyze("SELECT name FROM custumers")
    assert rep.status == "fixed_verified"


def test_feedback_goes_to_feedback_topic_and_is_checked(monkeypatch, tmp_path):
    monkeypatch.setattr(agent, "LLM_FN", lambda *a, **k: None)
    monkeypatch.setattr(agent, "AUDIT_LOG", str(tmp_path / "audit.jsonl"))
    sent = []

    class FakeProducer:
        def send_event(self, topic, event):
            sent.append((topic, event))

        def flush(self, timeout=None):
            return 0

    monkeypatch.setenv("AGENT_PUBLISH_EVENTS", "1")
    monkeypatch.setattr(publish, "_producer", FakeProducer())
    rep = agent.analyze("SELECT name FROM custumers", user_id="u8", session_id="s8")
    agent.approve_correction(rep, user_id="u8", session_id="s8")
    assert [t for t, _ in sent] == ["sql_queries", "feedback_events"]
    feedback = sent[1][1]
    assert feedback["request_id"] == rep.request_id and feedback["approved"] is True
    _, errors = validate(json.dumps(feedback).encode(), topic="feedback_events")
    assert errors == []

    # A feedback event without request_id/approved is rejected (goes to the DLQ).
    bad = dict(feedback)
    del bad["approved"]
    del bad["request_id"]
    _, errors = validate(json.dumps(bad).encode(), topic="feedback_events")
    assert any(e.startswith("feedback.") for e in errors)


def test_dlq_record_matches_its_schema():
    from jsonschema import Draft202012Validator

    from sql_agent.events import settings
    from sql_agent.events.dlq import build_dlq_record

    with open(settings.DLQ_SCHEMA_PATH, encoding="utf-8") as f:
        schema = json.load(f)
    rec = build_dlq_record(b"{not json", ["invalid_json"], "validation", "sql_queries", 2, 41)
    assert list(Draft202012Validator(schema).iter_errors(rec)) == []
