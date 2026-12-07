import pytest

from pii_pseudonymizer.live_metrics import Process, Session, percentile


def test_median_and_p95_from_the_first_message():
    session = Session()
    assert session.masking()["count"] == 0
    first = session.add_masking(150)
    assert (first["count"], first["median_ms"], first["p95_ms"], first["slowest_ms"]) == (
        1,
        150,
        150,
        150,
    )


def test_numbers_cover_the_whole_session_and_the_chart_the_last_twelve():
    session = Session()
    for value in range(1, 21):
        stats = session.add_masking(value * 10)
    assert stats["count"] == 20
    assert stats["last"] == [value * 10.0 for value in range(9, 21)]
    assert stats["median_ms"] == 105.0
    assert stats["p95_ms"] == pytest.approx(percentile([v * 10 for v in range(1, 21)], 0.95))
    assert stats["median_ms"] <= stats["p95_ms"] <= stats["slowest_ms"] == 200


def test_cpu_is_a_share_of_the_whole_machine():
    sample = Process().sample()
    assert 0 <= sample["cpu_percent"] <= 100
    assert 0 < sample["rss_bytes"] < sample["total_bytes"]
