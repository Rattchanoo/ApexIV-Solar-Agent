from __future__ import annotations

import json
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
SIMULATION_FILE = BASE_DIR / "data" / "simulated_30d_15m_loads_battery.json"


def _load_latest_record(sim_file: Path = SIMULATION_FILE) -> dict[str, Any]:
    if not sim_file.exists():
        raise FileNotFoundError(
            f"Simulation file not found: {sim_file}\n"
            "Run simulate_loads_battery.py first."
        )

    with sim_file.open("r", encoding="utf-8") as f:
        data = json.load(f)

    records = data.get("records", [])
    if not records:
        raise ValueError("Simulation file contains no records.")

    return records[-1]


def read_inverter_state(sim_file: Path = SIMULATION_FILE) -> dict[str, Any]:
    """Read the latest simulation record and derive the inverter operational state."""
    latest = _load_latest_record(sim_file)

    pv_kw = float(latest.get("pv_generation_kw", 0.0))
    charge_kw = float(latest.get("battery_charge_kw", 0.0))
    discharge_kw = float(latest.get("battery_discharge_kw", 0.0))
    load_kw = float(latest.get("total_load_kw", 0.0))
    grid_kw = float(latest.get("grid_import_kw", 0.0))
    curtailed_kw = float(latest.get("curtailed_pv_kw", 0.0))
    sudden_drop = bool(latest.get("sudden_pv_drop_gt_30pct_15m", False))

    if pv_kw > 0 and charge_kw > 0:
        mode = "solar_supply_and_battery_charge"
    elif pv_kw > 0:
        mode = "solar_supply"
    elif discharge_kw > 0:
        mode = "battery_discharge_supply"
    elif grid_kw > 0:
        mode = "grid_pass_through"
    else:
        mode = "standby"

    return {
        "timestamp": latest.get("timestamp_utc"),
        "inverter_status": "online",
        "inverter_mode": mode,
        "pv_input_kw": pv_kw,
        "ac_output_load_kw": load_kw,
        "battery_charge_kw": charge_kw,
        "battery_discharge_kw": discharge_kw,
        "grid_import_kw": grid_kw,
        "curtailed_pv_kw": curtailed_kw,
        "nominal_efficiency": 0.95,
        "sudden_pv_drop_alert": sudden_drop,
    }


if __name__ == "__main__":
    print(json.dumps(read_inverter_state(), ensure_ascii=False, indent=2))