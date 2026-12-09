import csv
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import random

# 1. إعدادات عامة للمحاكاة (مطابقة للمقترح: 30 يوماً، كل 15 دقيقة = 2,880 قراءة)
DAYS = 30
INTERVAL_MINUTES = 15
STEPS_PER_DAY = (24 * 60) // INTERVAL_MINUTES  # 96 قراءة في اليوم الواحد
TOTAL_STEPS = DAYS * STEPS_PER_DAY  # 2,880 قراءة لـ 30 يوماً

# بذرة عشوائية ثابتة لضمان إمكانية إعادة توليد نفس البيانات بدقة (Reproducibility)
RANDOM_SEED = 42

# 2. مواصفات المنظومة الشمسية والبطارية (ضمن نطاق 20-30 kW المذكور في المقترح)
PV_PEAK_CAPACITY_KW = 25.0  # قدرة ذروة الألواح الشمسية (بين 20 و 30 kW)
BATTERY_CAPACITY_KWH = 60.0  # سعة البطارية الإجمالية بالكيلوواط ساعة
BATTERY_MIN_SOC_PCT = 30.0  # الحد الأدنى المسموح لشحن البطارية (30%)
BATTERY_INITIAL_SOC_PCT = 75.0  # نسبة الشحن الابتدائية للبطارية (%)

# 3. تعريف الأحمال التشغيلية (ري، تبريد، إضاءة) وخصائص كل حمل
LOADS_CATALOG = [
    {
        "load_id": "cold_storage_cooling",
        "name_ar": "تبريد المخزن",
        "power_kw": 6.5,
        "priority": "critical",  # حرج لا يُمس
        "deferrable": False,
        "flexibility": "low",
        "latest_completion_hour": 24,
    },
    {
        "load_id": "irrigation_pump",
        "name_ar": "مضخة الري",
        "power_kw": 8.0,
        "priority": "flexible",  # مرن يُنقل لساعات الذروة الشمسية
        "deferrable": True,
        "flexibility": "high",
        "latest_completion_hour": 18,
    },
    {
        "load_id": "facility_lighting",
        "name_ar": "إضاءة المنشأة",
        "power_kw": 2.0,
        "priority": "deferrable",  # قابل للتأجيل أو التخفيض عند ضيق الطاقة
        "deferrable": True,
        "flexibility": "medium",
        "latest_completion_hour": 23,
    },
]


def simulate_pv_generation_kw(hour_float: float, day_index: int, rng: random.Random) -> tuple[float, float]:
    """
    تحسب الإشعاع الشمسي التقديري (W/m^2) والتوليد الشمسي (kW) عند لحظة معينة،
    مع محاكاة تقلب الغيوم واحتمال انخفاض مفاجئ في الإنتاج.
    """
    # نهار شمسي تقريبي بين الساعة 05:30 و 18:30
    if hour_float < 5.5 or hour_float > 18.5:
        return 0.0, 0.0

    # منحنى جيب تمام/جيب يبلغ ذروته عند الساعة 12:00 ظهراً
    normalized_day_pos = (hour_float - 5.5) / (18.5 - 5.5)  # من 0.0 إلى 1.0
    clear_sky_irradiance = 950.0 * math.sin(math.pi * normalized_day_pos)

    # تغير موسمي طفيف عبر الثلاثين يوماً
    seasonal_factor = 1.0 + 0.06 * math.sin(2 * math.pi * day_index / DAYS)

    # نسبة غيوم عشوائية ضمن حدود منطقية (0% إلى 85%)
    cloud_cover_pct = max(0.0, min(85.0, rng.gauss(18.0, 16.0)))

    # أثر الغيوم على الإشعاع
    cloud_attenuation = 1.0 - 0.75 * (cloud_cover_pct / 100.0)
    irradiance_wm2 = max(0.0, clear_sky_irradiance * seasonal_factor * cloud_attenuation)

    # تحويل الإشعاع إلى قدرة شمسية بالكيلوواط (نسبة إلى 1000 W/m^2)
    pv_kw = PV_PEAK_CAPACITY_KW * (irradiance_wm2 / 1000.0)
    return round(irradiance_wm2, 2), round(pv_kw, 3)


def determine_active_loads(hour_int: int, pv_kw: float, soc_pct: float) -> tuple[list[str], float, float]:
    """
    تحدد الأحمال النشطة وحملها الإجمالي (kW) في خطوة المحاكاة الحالية،
    مع إرجاع (قائمة الأحمال الفعالة، إجمالي استطاعة الأحمال kW، السحب من الشبكة kW).
    """
    active_ids = []
    total_load_kw = 0.0

    # 1. التبريد: حرج ويعمل باستمرار
    active_ids.append("cold_storage_cooling")
    total_load_kw += 6.5

    # 2. مضخة الري: تُفضّل خلال ساعات النهار/الذروة الشمسية إذا لم يكن الشحن منخفضاً جداً
    if 8 <= hour_int <= 16 and soc_pct > BATTERY_MIN_SOC_PCT + 5:
        active_ids.append("irrigation_pump")
        total_load_kw += 8.0

    # 3. الإضاءة: تعمل مساءً وفي الساعات المظلمة
    if hour_int >= 18 or hour_int < 6:
        active_ids.append("facility_lighting")
        total_load_kw += 2.0

    # حساب السحب الصافي من الشبكة (إذا كان الحمل أكبر من التوليد الشمسي)
    grid_import_kw = max(0.0, total_load_kw - pv_kw)
    return active_ids, round(total_load_kw, 3), round(grid_import_kw, 3)


def run_simulation() -> dict:
    """تشغّل المحاكاة الكاملة لـ 30 يوماً (2,880 قراءة) وتُرجع النتيجة المنظمة."""
    rng = random.Random(RANDOM_SEED)
    start_dt = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
    dt_hours = INTERVAL_MINUTES / 60.0  # 0.25 ساعة لكل قراءة

    soc_pct = BATTERY_INITIAL_SOC_PCT
    prev_pv_kw = 0.0
    records = []

    for step in range(TOTAL_STEPS):
        current_dt = start_dt + timedelta(minutes=step * INTERVAL_MINUTES)
        day_index = step // STEPS_PER_DAY
        step_in_day = step % STEPS_PER_DAY
        hour_int = current_dt.hour
        hour_float = hour_int + (current_dt.minute / 60.0)

        irradiance_wm2, pv_kw = simulate_pv_generation_kw(hour_float, day_index, rng)

        # حساب نسبة التغير في الإنتاج الشمسي خلال الـ 15 دقيقة مقارنة بالقراءة السابقة
        if prev_pv_kw > 0.5:
            pv_change_pct = ((pv_kw - prev_pv_kw) / prev_pv_kw) * 100.0
        else:
            pv_change_pct = 0.0

        sudden_pv_drop_over_30pct = pv_change_pct < -30.0

        active_loads, total_load_kw, grid_import_kw = determine_active_loads(
            hour_int=hour_int,
            pv_kw=pv_kw,
            soc_pct=soc_pct,
        )

        # تحديث حالة شحن البطارية (SoC) بناءً على فائض أو عجز الطاقة خلال 0.25 ساعة
        net_power_kw = pv_kw - total_load_kw
        energy_delta_kwh = net_power_kw * dt_hours
        soc_delta_pct = (energy_delta_kwh / BATTERY_CAPACITY_KWH) * 100.0

        next_soc = max(BATTERY_MIN_SOC_PCT, min(100.0, soc_pct + soc_delta_pct))
        # إذا كان هناك عجز لم تغطه البطارية فوق الحد الأدنى، يُسحب من الشبكة
        if soc_pct + soc_delta_pct < BATTERY_MIN_SOC_PCT:
            uncovered_kwh = (BATTERY_MIN_SOC_PCT - (soc_pct + soc_delta_pct)) / 100.0 * BATTERY_CAPACITY_KWH
            grid_import_kw = round(grid_import_kw + (uncovered_kwh / dt_hours), 3)

        soc_pct = round(next_soc, 2)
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
            "sudden_pv_drop_gt_30pct_15m": sudden_pv_drop_over_30pct,
            "battery_soc_pct": soc_pct,
            "total_load_kw": total_load_kw,
            "grid_import_kw": grid_import_kw,
            "active_loads": active_ids_str if (active_ids_str := ",".join(active_loads)) else "",
        })

    return {
        "metadata": {
            "data_classification": "Synthetic / Simulated Data (Generated by Team Simulator)",
            "contains_personal_data": False,
            "description": (
                "بيانات محاكاة مصطنعة يولدها الفريق بلغة Python لمزرعة أو منشأة متوسطة "
                "تغطي 30 يوماً بفاصل زمني كل 15 دقيقة (2,880 قراءة زمنية) دون أي بيانات شخصية."
            ),
            "simulation_parameters": {
                "days": DAYS,
                "interval_minutes": INTERVAL_MINUTES,
                "total_readings": TOTAL_STEPS,
                "random_seed": RANDOM_SEED,
                "pv_peak_capacity_kw": PV_PEAK_CAPACITY_KW,
                "battery_capacity_kwh": BATTERY_CAPACITY_KWH,
                "battery_min_soc_pct": BATTERY_MIN_SOC_PCT,
            },
            "loads_catalog": LOADS_CATALOG,
        },
        "records": records,
    }


def save_outputs(simulation_data: dict, json_path: Path, csv_path: Path) -> None:
    """يحفظ بيانات المحاكاة بصيغتي JSON و CSV داخل مجلد data."""
    json_path.parent.mkdir(parents=True, exist_ok=True)

    with open(json_path, "w", encoding="utf-8") as f_json:
        json.dump(simulation_data, f_json, ensure_ascii=False, indent=2)

    records = simulation_data["records"]
    if records:
        fieldnames = list(records[0].keys())
        with open(csv_path, "w", newline="", encoding="utf-8") as f_csv:
            writer = csv.DictWriter(f_csv, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(records)


if __name__ == "__main__":
    result = run_simulation()
    out_json = Path("data/simulated_30d_15m_loads_battery.json")
    out_csv = Path("data/simulated_30d_15m_loads_battery.csv")
    save_outputs(result, out_json, out_csv)
    print(f"تم توليد {len(result['records'])} قراءة زمنية (30 يوماً كل 15 دقيقة).")
    print(f"ملف JSON: {out_json}")
    print(f"ملف CSV:  {out_csv}")