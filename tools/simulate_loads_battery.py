import csv
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import random

# إعدادات المحاكاة
DAYS = 30
INTERVAL_MINUTES = 15
STEPS_PER_DAY = (24 * 60) // INTERVAL_MINUTES
TOTAL_STEPS = DAYS * STEPS_PER_DAY
RANDOM_SEED = 42

# مواصفات افتراضية للنموذج الأولي (ليست مواصفات بطارية فعلية)
PV_PEAK_CAPACITY_KW = 25.0
BATTERY_CAPACITY_KWH = 60.0
BATTERY_MIN_SOC_PCT = 30.0
BATTERY_INITIAL_SOC_PCT = 75.0
BATTERY_MAX_SOC_PCT = 100.0
BATTERY_MAX_CHARGE_KW = 15.0
BATTERY_MAX_DISCHARGE_KW = 15.0
BATTERY_CHARGE_EFFICIENCY = 0.95
BATTERY_DISCHARGE_EFFICIENCY = 0.95

LOADS_CATALOG = [
    {
        "load_id": "cold_storage_cooling",
        "name_ar": "تبريد المخزن",
        "power_kw": 6.5,
        "priority": "critical",
        "deferrable": False,
        "flexibility": "low",
        "latest_completion_hour": 24,
    },
    {
        "load_id": "irrigation_pump",
        "name_ar": "مضخة الري",
        "power_kw": 8.0,
        "priority": "flexible",
        "deferrable": True,
        "flexibility": "high",
        "latest_completion_hour": 18,
    },
    {
        "load_id": "facility_lighting",
        "name_ar": "إضاءة المنشأة",
        "power_kw": 2.0,
        "priority": "deferrable",
        "deferrable": True,
        "flexibility": "medium",
        "latest_completion_hour": 23,
    },
]


def simulate_pv_generation_kw(
    hour_float: float, day_index: int, rng: random.Random
) -> tuple[float, float]:
    """إرجاع الإشعاع الشمسي (W/m²) والتوليد الشمسي (kW)."""
    if hour_float < 5.5 or hour_float > 18.5:
        return 0.0, 0.0

    normalized_day_pos = (hour_float - 5.5) / 13.0
    clear_sky_irradiance = 950.0 * math.sin(math.pi * normalized_day_pos)
    seasonal_factor = 1.0 + 0.06 * math.sin(2 * math.pi * day_index / DAYS)
    cloud_cover_pct = max(0.0, min(85.0, rng.gauss(18.0, 16.0)))
    cloud_attenuation = 1.0 - 0.75 * (cloud_cover_pct / 100.0)
    irradiance = max(
        0.0, clear_sky_irradiance * seasonal_factor * cloud_attenuation
    )
    pv_kw = PV_PEAK_CAPACITY_KW * irradiance / 1000.0
    return round(irradiance, 2), round(pv_kw, 3)


def determine_active_loads(
    hour_int: int, pv_kw: float, soc_pct: float
) -> tuple[list[str], float]:
    """تحديد الأحمال النشطة وإجمالي استطاعتها."""
    active_ids = ["cold_storage_cooling"]
    total_load_kw = 6.5

    if 8 <= hour_int <= 16 and soc_pct > BATTERY_MIN_SOC_PCT + 5:
        active_ids.append("irrigation_pump")
        total_load_kw += 8.0

    if hour_int >= 18 or hour_int < 6:
        active_ids.append("facility_lighting")
        total_load_kw += 2.0

    return active_ids, round(total_load_kw, 3)


def dispatch_energy(
    pv_kw: float, load_kw: float, soc_pct: float, dt_hours: float
) -> dict:
    """
    موازنة الطاقة في كل فترة:
    1) الطاقة الشمسية تغطي الحمل أولاً.
    2) الفائض يشحن البطارية ضمن حدود القدرة والسعة.
    3) عند العجز تفرغ البطارية ضمن حدود القدرة والحد الأدنى للشحن.
    4) المتبقي فقط يُسحب من الشبكة.
    """
    surplus_kw = max(0.0, pv_kw - load_kw)
    deficit_kw = max(0.0, load_kw - pv_kw)

    charge_kw = 0.0
    discharge_kw = 0.0
    grid_import_kw = 0.0
    curtailed_pv_kw = 0.0

    battery_energy_kwh = BATTERY_CAPACITY_KWH * soc_pct / 100.0
    min_energy_kwh = BATTERY_CAPACITY_KWH * BATTERY_MIN_SOC_PCT / 100.0
    max_energy_kwh = BATTERY_CAPACITY_KWH * BATTERY_MAX_SOC_PCT / 100.0

    if surplus_kw > 0:
        # القدرة الممكن استقبالها مع مراعاة الحد الأقصى للشحن والسعة المتبقية
        room_in_battery_kwh = max(0.0, max_energy_kwh - battery_energy_kwh)
        max_charge_from_pv_kw = (
            room_in_battery_kwh
            / (dt_hours * BATTERY_CHARGE_EFFICIENCY)
            if dt_hours > 0 else 0.0
        )
        charge_kw = min(
            surplus_kw, BATTERY_MAX_CHARGE_KW, max_charge_from_pv_kw
        )
        stored_energy_kwh = (
            charge_kw * dt_hours * BATTERY_CHARGE_EFFICIENCY
        )
        next_energy_kwh = battery_energy_kwh + stored_energy_kwh
        curtailed_pv_kw = max(0.0, surplus_kw - charge_kw)

    elif deficit_kw > 0:
        available_energy_kwh = max(0.0, battery_energy_kwh - min_energy_kwh)
        # أقصى قدرة يمكن توفيرها للأحمال بعد احتساب كفاءة التفريغ
        max_deliverable_kw = min(
            BATTERY_MAX_DISCHARGE_KW,
            (available_energy_kwh * BATTERY_DISCHARGE_EFFICIENCY / dt_hours)
            if dt_hours > 0 else 0.0,
        )
        discharge_kw = min(deficit_kw, max_deliverable_kw)
        withdrawn_energy_kwh = (
            discharge_kw * dt_hours / BATTERY_DISCHARGE_EFFICIENCY
        )
        next_energy_kwh = battery_energy_kwh - withdrawn_energy_kwh
        grid_import_kw = max(0.0, deficit_kw - discharge_kw)

    else:
        next_energy_kwh = battery_energy_kwh

    next_energy_kwh = min(max_energy_kwh, max(min_energy_kwh, next_energy_kwh))
    next_soc_pct = (next_energy_kwh / BATTERY_CAPACITY_KWH) * 100.0

    return {
        "battery_soc_pct": round(next_soc_pct, 2),
        "battery_charge_kw": round(charge_kw, 3),
        "battery_discharge_kw": round(discharge_kw, 3),
        "grid_import_kw": round(grid_import_kw, 3),
        "curtailed_pv_kw": round(curtailed_pv_kw, 3),
    }


def run_simulation() -> dict:
    rng = random.Random(RANDOM_SEED)
    start_dt = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
    dt_hours = INTERVAL_MINUTES / 60.0

    soc_pct = BATTERY_INITIAL_SOC_PCT
    prev_pv_kw = 0.0
    records = []

    for step in range(TOTAL_STEPS):
        current_dt = start_dt + timedelta(minutes=step * INTERVAL_MINUTES)
        day_index = step // STEPS_PER_DAY
        hour_int = current_dt.hour
        hour_float = hour_int + current_dt.minute / 60.0

        irradiance_wm2, pv_kw = simulate_pv_generation_kw(
            hour_float, day_index, rng
        )

        if prev_pv_kw > 0.5:
            pv_change_pct = ((pv_kw - prev_pv_kw) / prev_pv_kw) * 100.0
        else:
            pv_change_pct = 0.0

        sudden_pv_drop = pv_change_pct < -30.0

        active_loads, total_load_kw = determine_active_loads(
            hour_int, pv_kw, soc_pct
        )

        dispatch = dispatch_energy(
            pv_kw=pv_kw,
            load_kw=total_load_kw,
            soc_pct=soc_pct,
            dt_hours=dt_hours,
        )
        soc_pct = dispatch["battery_soc_pct"]
        prev_pv_kw = pv_kw

        records.append({
            "step": step,
            "day": day_index + 1,
            "timestamp_utc": current_dt.isoformat(),
            "hour": hour_int,
            "minute": current_dt.minute,
            "irradiance_wm2": irradiance_wm2,
            "pv_generation_kw": pv_kw,
            "pv_change_15m_pct": round(pv_change_pct, 2),
            "sudden_pv_drop_gt_30pct_15m": sudden_pv_drop,
            "battery_soc_pct": soc_pct,
            "battery_charge_kw": dispatch["battery_charge_kw"],
            "battery_discharge_kw": dispatch["battery_discharge_kw"],
            "total_load_kw": total_load_kw,
            "grid_import_kw": dispatch["grid_import_kw"],
            "curtailed_pv_kw": dispatch["curtailed_pv_kw"],
            "active_loads": ",".join(active_loads),
        })

    return {
        "metadata": {
            "data_classification": "Synthetic / Simulated Data",
            "contains_personal_data": False,
            "description": (
                "بيانات محاكاة مصطنعة لمدة 30 يوماً بفاصل 15 دقيقة "
                "(2,880 قراءة)، مع موازنة الطاقة وحدود البطارية وكفاءتها."
            ),
            "simulation_parameters": {
                "days": DAYS,
                "interval_minutes": INTERVAL_MINUTES,
                "total_readings": TOTAL_STEPS,
                "random_seed": RANDOM_SEED,
                "pv_peak_capacity_kw": PV_PEAK_CAPACITY_KW,
                "battery_capacity_kwh": BATTERY_CAPACITY_KWH,
                "battery_min_soc_pct": BATTERY_MIN_SOC_PCT,
                "battery_initial_soc_pct": BATTERY_INITIAL_SOC_PCT,
                "battery_max_charge_kw": BATTERY_MAX_CHARGE_KW,
                "battery_max_discharge_kw": BATTERY_MAX_DISCHARGE_KW,
                "battery_charge_efficiency": BATTERY_CHARGE_EFFICIENCY,
                "battery_discharge_efficiency": BATTERY_DISCHARGE_EFFICIENCY,
            },
            "loads_catalog": LOADS_CATALOG,
        },
        "records": records,
    }


def save_outputs(
    simulation_data: dict, json_path: Path, csv_path: Path
) -> None:
    json_path.parent.mkdir(parents=True, exist_ok=True)

    with open(json_path, "w", encoding="utf-8") as f_json:
        json.dump(simulation_data, f_json, ensure_ascii=False, indent=2)

    records = simulation_data["records"]
    if records:
        with open(csv_path, "w", newline="", encoding="utf-8") as f_csv:
            writer = csv.DictWriter(f_csv, fieldnames=list(records[0].keys()))
            writer.writeheader()
            writer.writerows(records)


if __name__ == "__main__":
    result = run_simulation()
    out_json = Path("data/simulated_30d_15m_loads_battery.json")
    out_csv = Path("data/simulated_30d_15m_loads_battery.csv")
    save_outputs(result, out_json, out_csv)

    records = result["records"]
    soc_values = [r["battery_soc_pct"] for r in records]
    total_grid_kwh = sum(r["grid_import_kw"] for r in records) * (
        INTERVAL_MINUTES / 60.0
    )

    print(f"تم توليد {len(records)} قراءة.")
    print(f"أقل نسبة شحن: {min(soc_values):.2f}%")
    print(f"أعلى نسبة شحن: {max(soc_values):.2f}%")
    print(f"إجمالي السحب من الشبكة: {total_grid_kwh:.2f} kWh")
    print(f"JSON: {out_json}")
    print(f"CSV:  {out_csv}")
