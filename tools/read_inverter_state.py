
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parent.parent

SIMULATION_FILE = (
    BASE_DIR / "data" / "simulated_30d_15m_loads_battery.json"
)

RUNTIME_STATE_FILE = (
    BASE_DIR / "data" / "simulation_runtime_state.json"
)


def _load_latest_record(
    sim_file: Path = SIMULATION_FILE,
) -> dict[str, Any]:

    if not sim_file.exists():
        raise FileNotFoundError(
            f"Simulation file not found: {sim_file}\n"
            "Run simulate_loads_battery.py first."
        )

    with sim_file.open("r", encoding="utf-8") as file:
        data = json.load(file)

    records = data.get("records", [])

    if not records:
        raise ValueError("Simulation file contains no records.")

    return records[-1]


def read_inverter_state(
    sim_file: Path = SIMULATION_FILE,
    runtime_file: Path = RUNTIME_STATE_FILE,
) -> dict[str, Any]:
    """
    Read inverter-related values from runtime state when available.
    Fall back to the latest historical simulation record.
    """

    latest = _load_latest_record(sim_file)

    timestamp = latest.get("timestamp_utc")
    pv_kw = float(latest.get("pv_generation_kw", 0.0))
    charge_kw = float(latest.get("battery_charge_kw", 0.0))
    discharge_kw = float(latest.get("battery_discharge_kw", 0.0))
    load_kw = float(latest.get("total_load_kw", 0.0))
    grid_kw = float(latest.get("grid_import_kw", 0.0))
    curtailed_kw = float(latest.get("curtailed_pv_kw", 0.0))

    sudden_drop = bool(
        latest.get("sudden_pv_drop_gt_30pct_15m", False)
    )

    runtime_available = runtime_file.exists()

    if runtime_available:
        with runtime_file.open("r", encoding="utf-8") as file:
            runtime = json.load(file)

        timestamp = (
            runtime.get("updated_at")
            or runtime.get("created_at")
            or timestamp
        )

        pv_kw = float(runtime.get("pv_generation_kw", pv_kw))
        charge_kw = float(runtime.get("battery_charge_kw", charge_kw))
        discharge_kw = float(
            runtime.get("battery_discharge_kw", discharge_kw)
        )
        grid_kw = float(runtime.get("grid_import_kw", grid_kw))
        curtailed_kw = float(
            runtime.get("curtailed_pv_kw", curtailed_kw)
        )

        runtime_loads = runtime.get("loads", {})

        if runtime_loads:
            load_kw = sum(
                float(load.get("power_kw", 0.0))
                for load in runtime_loads.values()
                if load.get("active", False)
            )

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
        "timestamp": timestamp,
        "inverter_status": (
            "simulated_online" if runtime_available else "historical_data"
        ),
        "inverter_mode": mode,
        "pv_input_kw": pv_kw,
        "ac_output_load_kw": load_kw,
        "battery_charge_kw": charge_kw,
        "battery_discharge_kw": discharge_kw,
        "grid_import_kw": grid_kw,
        "curtailed_pv_kw": curtailed_kw,
        "nominal_efficiency": 0.95,
        "sudden_pv_drop_alert": sudden_drop,
        "data_source": (
            "runtime_state" if runtime_available else "historical_simulation"
        ),
    }


if __name__ == "__main__":
    try:
        state = read_inverter_state()
        print(json.dumps(state, ensure_ascii=False, indent=2))

    except (FileNotFoundError, ValueError, json.JSONDecodeError) as error:
        print(f"Error: {error}")
