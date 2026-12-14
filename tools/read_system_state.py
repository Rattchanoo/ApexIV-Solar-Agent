
import json
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_FILE = BASE_DIR / "data" / "simulated_30d_15m_loads_battery.json"
RUNTIME_STATE_FILE = BASE_DIR / "data" / "simulation_runtime_state.json"


def read_system_state():
    """
    Read the latest system state.

    Persisted runtime values take priority over historical simulation data.
    Historical data is used as the initial baseline when runtime values
    are not available.
    """

    if not DATA_FILE.exists():
        raise FileNotFoundError(
            f"Simulation data file not found: {DATA_FILE}\n"
            "Run simulate_loads_battery.py first."
        )

    with DATA_FILE.open("r", encoding="utf-8") as file:
        data = json.load(file)

    records = data.get("records", [])

    if not records:
        raise ValueError("Simulation data file contains no records.")

    latest = records[-1]

    runtime_state = None

    if RUNTIME_STATE_FILE.exists():
        with RUNTIME_STATE_FILE.open("r", encoding="utf-8") as runtime_file:
            runtime_state = json.load(runtime_file)

    # Historical baseline values
    timestamp = latest.get("timestamp_utc")
    pv_generation_kw = latest.get("pv_generation_kw", 0)
    total_load_kw = latest.get("total_load_kw", 0)
    battery_soc_pct = latest.get("battery_soc_pct", 0)
    battery_charge_kw = latest.get("battery_charge_kw", 0)
    battery_discharge_kw = latest.get("battery_discharge_kw", 0)
    grid_import_kw = latest.get("grid_import_kw", 0)
    curtailed_pv_kw = latest.get("curtailed_pv_kw", 0)
    active_loads = latest.get("active_loads", "")

    # Runtime values override historical values when available.
    if runtime_state is not None:
        timestamp = (
            runtime_state.get("updated_at")
            or runtime_state.get("created_at")
            or timestamp
        )

        pv_generation_kw = runtime_state.get(
            "pv_generation_kw", pv_generation_kw
        )

        battery_soc_pct = runtime_state.get(
            "battery_soc_pct", battery_soc_pct
        )

        grid_import_kw = runtime_state.get(
            "grid_import_kw", grid_import_kw
        )

        battery_charge_kw = runtime_state.get(
            "battery_charge_kw", battery_charge_kw
        )

        battery_discharge_kw = runtime_state.get(
            "battery_discharge_kw", battery_discharge_kw
        )

        curtailed_pv_kw = runtime_state.get(
            "curtailed_pv_kw", curtailed_pv_kw
        )

        runtime_loads = runtime_state.get("loads", {})

        if runtime_loads:
            active_load_ids = [
                load_id
                for load_id, load in runtime_loads.items()
                if load.get("active", False)
            ]

            active_loads = ",".join(active_load_ids)

            total_load_kw = sum(
                float(load.get("power_kw", 0))
                for load in runtime_loads.values()
                if load.get("active", False)
            )

    # Determine battery operating status.
    if battery_charge_kw > 0:
        battery_status = "charging"
    elif battery_discharge_kw > 0:
        battery_status = "discharging"
    else:
        battery_status = "idle"

    return {
        "timestamp": timestamp,
        "pv_generation_kw": pv_generation_kw,
        "total_load_kw": total_load_kw,
        "battery_soc_pct": battery_soc_pct,
        "battery_charge_kw": battery_charge_kw,
        "battery_discharge_kw": battery_discharge_kw,
        "battery_status": battery_status,
        "grid_import_kw": grid_import_kw,
        "curtailed_pv_kw": curtailed_pv_kw,
        "active_loads": active_loads,
        "runtime_state_updated_at": (
            runtime_state.get("updated_at")
            if runtime_state
            else None
        ),
    }


def print_system_state(state):
    """Print the current system state."""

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

