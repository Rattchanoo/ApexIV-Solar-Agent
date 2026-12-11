
import json
from pathlib import Path
from datetime import datetime


# مسار ملف بيانات المحاكاة
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_FILE = BASE_DIR / "data" / "simulated_30d_15m_loads_battery.json"


def read_system_state():
    """
    قراءة آخر سجل من بيانات المحاكاة وإرجاع حالة النظام الحالية.
    """

    # التأكد من وجود الملف
    if not DATA_FILE.exists():
        raise FileNotFoundError(
            f"ملف البيانات غير موجود: {DATA_FILE}\n"
            "شغّلي simulate_loads_battery.py أولاً."
        )

    # قراءة بيانات JSON
    with open(DATA_FILE, "r", encoding="utf-8") as file:
        data = json.load(file)

    # استخراج السجلات
    records = data.get("records", [])

    if not records:
        raise ValueError("ملف البيانات لا يحتوي على أي قراءات.")

    # أخذ آخر قراءة
    latest = records[-1]

    # تحديد حالة البطارية
    charge = latest.get("battery_charge_kw", 0)
    discharge = latest.get("battery_discharge_kw", 0)

    if charge > 0:
        battery_status = "charging"
    elif discharge > 0:
        battery_status = "discharging"
    else:
        battery_status = "idle"

    # تجهيز حالة النظام
    system_state = {
        "timestamp": latest.get("timestamp_utc"),
        "pv_generation_kw": latest.get("pv_generation_kw", 0),
        "total_load_kw": latest.get("total_load_kw", 0),
        "battery_soc_pct": latest.get("battery_soc_pct", 0),
        "battery_charge_kw": charge,
        "battery_discharge_kw": discharge,
        "battery_status": battery_status,
        "grid_import_kw": latest.get("grid_import_kw", 0),
        "curtailed_pv_kw": latest.get("curtailed_pv_kw", 0),
        "active_loads": latest.get("active_loads", "")
    }

    return system_state


def print_system_state(state):
    """طباعة حالة النظام بشكل واضح."""

    print("\n========== SYSTEM STATE ==========")

    print(f"Timestamp: {state['timestamp']}")
    print(f"Solar Production: {state['pv_generation_kw']} kW")
    print(f"Total Load: {state['total_load_kw']} kW")

    print(f"Battery SoC: {state['battery_soc_pct']} %")
    print(f"Battery Status: {state['battery_status']}")

    print(f"Battery Charging: {state['battery_charge_kw']} kW")
    print(f"Battery Discharging: {state['battery_discharge_kw']} kW")

    print(f"Grid Import: {state['grid_import_kw']} kW")
    print(f"Curtailed Solar: {state['curtailed_pv_kw']} kW")

    print(f"Active Loads: {state['active_loads']}")

    print("==================================\n")


if __name__ == "__main__":
    try:
        state = read_system_state()
        print_system_state(state)

    except (FileNotFoundError, ValueError, json.JSONDecodeError) as error:
        print(f"Error: {error}")

