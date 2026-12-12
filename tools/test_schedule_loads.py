import math
import sys
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TOOLS_DIR.parent
for p in (str(PROJECT_ROOT), str(TOOLS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

try:
    from tools.schedule_loads import (
        DT_H,
        STEPS_PER_DAY,
        LoadRequest,
        build_requests,
        schedule_loads,
        to_control_commands,
    )
except ModuleNotFoundError:
    from schedule_loads import (
        DT_H,
        STEPS_PER_DAY,
        LoadRequest,
        build_requests,
        schedule_loads,
        to_control_commands,
    )


def bell_pv(peak=20.0):
    return [
        max(0.0, peak * math.sin(math.pi * ((s * DT_H) - 5.5) / 13))
        if 5.5 <= s * DT_H <= 18.5
        else 0.0
        for s in range(STEPS_PER_DAY)
    ]


FLAT = [0.1] * 24


def irrigation():
    return LoadRequest("irrigation_pump", 8.0, 4.0, 6, 18)


def test_irrigation_goes_to_solar_peak():
    res = schedule_loads([irrigation()], bell_pv(), FLAT, base_load_kw=6.5)
    item = res["schedule"][0]
    start_h = int(item["start"][:2])
    assert 9 <= start_h <= 11  # قرب الذروة الشمسية
    assert item["pv_share_pct"] > 80


def test_respects_window_and_duration():
    res = schedule_loads([irrigation()], bell_pv(), FLAT, 6.5)
    item = res["schedule"][0]
    assert item["start"] >= "06:00" and item["end"] <= "18:00"


def test_cheap_tariff_wins_without_sun():
    pv = [0.0] * STEPS_PER_DAY
    tariff = [0.3] * 24
    tariff[2:6] = [0.05] * 4  # أرخص ساعات الفجر
    req = LoadRequest("pump", 5.0, 2.0, 0, 24)
    item = schedule_loads([req], pv, tariff, 0.0)["schedule"][0]
    assert item["start"] == "02:00"


def test_infeasible_window_reported():
    req = LoadRequest("x", 5.0, 5.0, 10, 12)
    res = schedule_loads([req], bell_pv(), FLAT, 0.0)
    assert res["schedule"] == [] and res["unscheduled"][0]["load_id"] == "x"


def test_two_loads_do_not_double_count_solar():
    a = LoadRequest("a", 10.0, 4.0, 6, 18)
    b = LoadRequest("b", 10.0, 4.0, 6, 18)
    res = schedule_loads([a, b], bell_pv(peak=12.0), FLAT, 0.0)
    shares = {i["load_id"]: i["pv_share_pct"] for i in res["schedule"]}
    assert min(shares.values()) < max(shares.values()) + 1e-9
    assert sum(1 for v in shares.values() if v >= 99) <= 1  # الشمس لا تكفي الاثنين كاملاً


def test_build_requests_and_commands():
    catalog = [
        {"load_id": "cold", "power_kw": 6.5, "deferrable": False, "latest_completion_hour": 24},
        {"load_id": "irrigation_pump", "power_kw": 8.0, "deferrable": True, "latest_completion_hour": 18},
    ]
    reqs = build_requests(catalog)
    assert [r.load_id for r in reqs] == ["irrigation_pump"]
    cmds = to_control_commands(schedule_loads(reqs, bell_pv(), FLAT, 6.5))
    assert cmds[0]["command"] == "schedule_load" and ":" in cmds[0]["value"]