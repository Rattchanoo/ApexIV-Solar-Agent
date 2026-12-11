from __future__ import annotations

from dataclasses import dataclass

INTERVAL_MIN = 15
STEPS_PER_HOUR = 60 // INTERVAL_MIN
STEPS_PER_DAY = 24 * STEPS_PER_HOUR
DT_H = INTERVAL_MIN / 60.0

# معلومات الجدولة الناقصة من LOADS_CATALOG (مدة التشغيل ونافذة البدء)
SCHEDULING_PARAMS = {
    "irrigation_pump": {"duration_hours": 4.0, "earliest_start_hour": 6},
    "facility_lighting": {"duration_hours": 5.0, "earliest_start_hour": 18},
}


@dataclass
class LoadRequest:
    load_id: str
    power_kw: float
    duration_hours: float
    earliest_start_hour: float
    latest_completion_hour: float

    @property
    def duration_steps(self) -> int:
        return round(self.duration_hours * STEPS_PER_HOUR)


def build_requests(loads_catalog: list[dict], params: dict | None = None) -> list[LoadRequest]:
    """يحوّل LOADS_CATALOG إلى طلبات جدولة (للأحمال المؤجلة فقط)."""
    params = params or SCHEDULING_PARAMS
    out = []
    for load in loads_catalog:
        if not load.get("deferrable"):
            continue
        p = params.get(load["load_id"])
        if p is None:
            continue  # لا نعرف مدته: لا نجدوله
        out.append(LoadRequest(
            load_id=load["load_id"],
            power_kw=float(load["power_kw"]),
            duration_hours=float(p["duration_hours"]),
            earliest_start_hour=float(p.get("earliest_start_hour", 0)),
            latest_completion_hour=float(load["latest_completion_hour"]),
        ))
    return out


def _step_prices(tariff_hourly: list[float]) -> list[float]:
    if len(tariff_hourly) != 24:
        raise ValueError("التعرفة يجب أن تحتوي 24 قيمة (سعر كل ساعة)")
    return [tariff_hourly[s // STEPS_PER_HOUR] for s in range(STEPS_PER_DAY)]


def _window_cost(start, req, residual_kw, prices):
    """كلفة تشغيل الحمل من الخطوة start، وحصة الطاقة الشمسية من استهلاكه."""
    cost = pv_kwh = 0.0
    for s in range(start, start + req.duration_steps):
        headroom = max(0.0, -residual_kw[s])        # فائض شمسي غير مستغل
        from_pv = min(req.power_kw, headroom)
        from_grid = req.power_kw - from_pv
        cost += from_grid * DT_H * prices[s]
        pv_kwh += from_pv * DT_H
    return cost, pv_kwh


def schedule_loads(
    requests: list[LoadRequest],
    pv_forecast_kw: list[float],
    tariff_hourly: list[float],
    base_load_kw: float | list[float] = 0.0,
) -> dict:
    """
    pv_forecast_kw : 96 قيمة (كل 15 دقيقة) لتوقع الإنتاج الشمسي kW.
    tariff_hourly  : 24 قيمة، سعر kWh لكل ساعة.
    base_load_kw   : الأحمال الثابتة (مثل التبريد): رقم أو 96 قيمة.
    """
    if len(pv_forecast_kw) != STEPS_PER_DAY:
        raise ValueError(f"توقع الإنتاج الشمسي يجب أن يحتوي {STEPS_PER_DAY} قيمة")
    base = ([base_load_kw] * STEPS_PER_DAY if isinstance(base_load_kw, (int, float))
            else list(base_load_kw))
    prices = _step_prices(tariff_hourly)

    # residual > 0: عجز يُغطى من الشبكة ، residual < 0: فائض شمسي متاح
    residual = [base[s] - pv_forecast_kw[s] for s in range(STEPS_PER_DAY)]

    # الأضيق نافذةً أولاً (أقل مرونة) ثم الأعلى استطاعة
    def slack(r):
        return (r.latest_completion_hour - r.earliest_start_hour) - r.duration_hours
    ordered = sorted(requests, key=lambda r: (slack(r), -r.power_kw))

    schedule, unscheduled = [], []
    for req in ordered:
        first = round(req.earliest_start_hour * STEPS_PER_HOUR)
        last_start = round(req.latest_completion_hour * STEPS_PER_HOUR) - req.duration_steps
        if last_start < first:
            unscheduled.append({"load_id": req.load_id, "reason": "النافذة أقصر من مدة التشغيل"})
            continue

        best = None
        for start in range(first, last_start + 1):
            cost, pv_kwh = _window_cost(start, req, residual, prices)
            if best is None or cost < best[0] - 1e-9:   # الأبكر عند التعادل
                best = (cost, start, pv_kwh)

        cost, start, pv_kwh = best
        end = start + req.duration_steps
        for s in range(start, end):
            residual[s] += req.power_kw          # الحمل صار جزءاً من الأساس
        total_kwh = req.power_kw * req.duration_hours
        schedule.append({
            "load_id": req.load_id,
            "start": _hhmm(start),
            "end": _hhmm(end),
            "energy_kwh": round(total_kwh, 2),
            "pv_share_pct": round(100 * pv_kwh / total_kwh, 1) if total_kwh else 0.0,
            "est_grid_cost": round(cost, 3),
            "reason": (f"أقل كلفة شبكة متوقعة ضمن النافذة؛ "
                       f"{round(100 * pv_kwh / total_kwh)}% من الطاقة شمسية"),
        })

    schedule.sort(key=lambda x: x["start"])
    return {"schedule": schedule, "unscheduled": unscheduled,
            "total_est_grid_cost": round(sum(i["est_grid_cost"] for i in schedule), 3)}


def _hhmm(step: int) -> str:
    minutes = step * INTERVAL_MIN
    return f"{(minutes // 60) % 24:02d}:{minutes % 60:02d}" if step < STEPS_PER_DAY else "24:00"


def to_control_commands(result: dict) -> list[dict]:
    """يحوّل الجدول إلى مقترحات لأداة التحكم (execute_control_command)."""
    return [{"command": "schedule_load", "target": item["load_id"],
             "value": item["start"], "reason": item["reason"]}
            for item in result["schedule"]]


if __name__ == "__main__":
    import json
    import math
    from simulate_loads_battery import LOADS_CATALOG

    # مثال تشغيل: توقع شمسي على شكل جرس + تعرفة أغلى مساءً
    pv = [max(0.0, 20 * math.sin(math.pi * ((s * DT_H) - 5.5) / 13)) if 5.5 <= s * DT_H <= 18.5 else 0.0
          for s in range(STEPS_PER_DAY)]
    tariff = [0.08] * 6 + [0.12] * 12 + [0.20] * 6
    res = schedule_loads(build_requests(LOADS_CATALOG), pv, tariff, base_load_kw=6.5)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    print(json.dumps(to_control_commands(res), ensure_ascii=False, indent=2))
