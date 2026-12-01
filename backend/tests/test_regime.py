import os
import sys
from decimal import Decimal

os.environ.setdefault("DATABASE_URL", "postgresql://demo:demo@127.0.0.1:1/demo")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:1/0")
os.environ.setdefault("PROJECT_ID", "hexin-0041")
os.environ.setdefault("JWT_SECRET", "test-secret-that-is-long-enough-to-satisfy")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from domain.regime import ProposalRequest, analyse  # noqa: E402
from domain.gp import EDGE_PAIRS  # noqa: E402


def readings(offset):
    rows = []
    for humidity in (42, 50, 58, 66):
        for dwell in (12, 24):
            drift = float(Decimal(humidity - 42) / 100 + Decimal(dwell - 12) / 200)
            rows.append({
                "humidity_pct": float(humidity),
                "dwell_hours": float(dwell),
                "northwest_mm": offset + drift * 1.2,
                "northeast_mm": offset + drift * 0.8,
                "southwest_mm": offset + drift * 0.7,
                "southeast_mm": offset + drift * 0.9,
                "measured_by": "fixture",
            })
    return rows


def frame(offset, humidity="55", dwell="18"):
    return {
        "humidity_pct": Decimal(humidity),
        "dwell_hours": Decimal(dwell),
        "lift_max_mm": Decimal("0.700"),
        "edge_spread_max_mm": Decimal("0.250"),
        "readings": readings(offset),
    }


def test_both_limits_decide_the_outcome():
    low = analyse(frame(0.17))
    high = analyse(frame(0.71))
    assert low["clear"] is False
    assert high["clear"] is False
    # The low board's corner lifts are inside 0.70, yet the adjacent-corner gap
    # bound still exceeds the 0.25 mm spread limit, so the edge is what binds.
    assert all(corner["upper_mm"] <= 0.700 for corner in low["corners"])
    assert any(edge["upper_mm"] > 0.250 for edge in low["edges"])
    assert len(low["edges"]) == len(EDGE_PAIRS)


def test_predictions_are_upper_bounds_of_the_estimates():
    result = analyse(frame(0.17))
    for item in result["corners"] + result["edges"]:
        assert item["upper_mm"] >= item["estimate_mm"]
    assert result["sigma"] > 0


def test_outside_measured_envelope_is_not_clear():
    # 70% is a legal climate, but the fixture only read 42-66%, so it lies
    # outside the measured envelope and the row must keep its old setting.
    result = analyse(frame(0.17, humidity="70"))
    assert result["clear"] is False
    assert "outside" in result["reason"].lower()


def test_illegal_climate_is_not_clear():
    result = analyse(frame(0.17, humidity="20"))
    assert result["clear"] is False
    assert "greater than or equal to 25" in result["reason"]


def test_row_may_give_per_frame_readings():
    form = ProposalRequest.model_validate({
        "ref": "REG-0001",
        "frames": [
            {"ref": "FIT-A", "humidity_pct": "52", "dwell_hours": "20"},
            {"ref": "FIT-B", "humidity_pct": "57", "dwell_hours": "14"},
        ],
    })
    assert [entry.ref for entry in form.frames] == ["FIT-A", "FIT-B"]
    assert form.frames[0].humidity_pct == Decimal("52")


def test_row_readings_may_be_shared():
    form = ProposalRequest.model_validate({
        "ref": "REG-0001",
        "humidity_pct": "55",
        "dwell_hours": "18",
        "frames": ["FIT-A", "FIT-B"],
    })
    assert all(entry.humidity_pct is None for entry in form.frames)


def test_a_row_without_readings_is_rejected():
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        ProposalRequest.model_validate({"ref": "REG-0001", "frames": ["FIT-A"]})
