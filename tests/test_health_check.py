import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.health_check import evaluate, should_alert

NOW = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)


def facts(enrich_age=1, snapshot_age=1, harvester="running"):
    return {
        "heartbeats": {
            "enrichment_worker": ("running", NOW - timedelta(minutes=enrich_age)),
            "serper_harvester": (harvester, NOW),
        },
        "last_snapshot": NOW - timedelta(minutes=snapshot_age),
        "pending_jobs": 5,
    }


def test_healthy_pipeline_has_no_problems():
    problems, notes = evaluate(facts(), NOW, 50.0, None)
    assert problems == [] and notes == ["5 enrichment jobs waiting."]


def test_stopped_workers_low_disk_and_no_credits_are_problems():
    problems, _ = evaluate(facts(enrich_age=60, snapshot_age=30, harvester="CREDITS_EXHAUSTED"), NOW, 1.0, None)
    assert len(problems) == 4
    assert problems[0] == "Enrichment worker has stopped: last heartbeat 60 minutes ago."
    assert evaluate(facts(enrich_age=11464), NOW, 50.0, None)[0][0].endswith("7 days ago.")


def test_missing_heartbeat_counts_as_stopped():
    f = facts()
    f["heartbeats"] = {}
    f["last_snapshot"] = None
    problems, _ = evaluate(f, NOW, 50.0, None)
    assert problems[0].endswith("last heartbeat never.") and len(problems) == 2


def test_facebook_pause_is_a_note_not_a_problem():
    problems, notes = evaluate(facts(), NOW, 50.0, NOW + timedelta(hours=3))
    assert problems == [] and notes[0].startswith("Facebook scraper is paused")


def test_alerts_once_then_every_six_hours_or_when_problems_change():
    problems = ["b", "a"]
    assert should_alert(problems, {}, NOW)
    state = {"problems": ["a", "b"], "alerted_at": (NOW - timedelta(hours=1)).isoformat()}
    assert not should_alert(problems, state, NOW)
    assert should_alert(problems + ["c"], state, NOW)
    state["alerted_at"] = (NOW - timedelta(hours=7)).isoformat()
    assert should_alert(problems, state, NOW)
    assert not should_alert([], state, NOW)
