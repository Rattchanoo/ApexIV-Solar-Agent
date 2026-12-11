
import json
from pathlib import Path
from datetime import datetime


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"

TARIFF_FILE = DATA_DIR / "jordan_tou_tariff.json"
SIMULATION_FILE = DATA_DIR / "simulated_30d_15m_loads_battery.json"


def load_json(file_path):
    """Load data from a JSON file."""

    if not file_path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")

    with open(file_path, "r", encoding="utf-8") as file:
        return json.load(file)


def time_to_minutes(time_text):
    """Convert HH:MM time format to minutes."""

    hour, minute = map(int, time_text.split(":"))
    return hour * 60 + minute


def is_time_in_window(current_time, window):
    """Check whether the current time falls within a tariff window."""

    start, end = window.split("-")

    current = time_to_minutes(current_time)
    start_minutes = time_to_minutes(start)
    end_minutes = time_to_minutes(end)

    if start_minutes < end_minutes:
        return start_minutes <= current < end_minutes

    return current >= start_minutes or current < end_minutes


def get_tariff_period(current_time, tou_periods):
    """Determine the current electricity tariff period."""

    matching_periods = []

    for period_name, period_info in tou_periods.items():
        for window in period_info.get("windows", []):
            if is_time_in_window(current_time, window):
                matching_periods.append(period_name)
                break

    if not matching_periods:
        return {
            "period": None,
            "label": "Unknown",
            "matching_periods": []
        }

    priority = ["peak", "partial_peak", "off_peak"]

    selected_period = next(
        (period for period in priority if period in matching_periods),
        matching_periods[0]
    )

    return {
        "period": selected_period,
        "label": selected_period.replace("_", " ").title(),
        "matching_periods": matching_periods
    }


def read_tariff_loads():
    """Read electricity tariff and load information."""

    tariff_data = load_json(TARIFF_FILE)
    simulation_data = load_json(SIMULATION_FILE)

    records = simulation_data.get("records", [])

    if not records:
        raise ValueError("Simulation file contains no records.")

    latest_record = records[-1]

    timestamp = latest_record.get("timestamp_utc")

    if not timestamp:
        raise ValueError("Latest record has no timestamp.")

    current_time = datetime.fromisoformat(
        timestamp.replace("Z", "+00:00")
    ).strftime("%H:%M")

    tariff_period = get_tariff_period(
        current_time,
        tariff_data.get("tou_periods", {})
    )

    rates = tariff_data.get(
        "rates_fils_per_kwh_by_period", {}
    )

    selected_period = tariff_period["period"]

    rate = rates.get(selected_period) if selected_period else None

    loads = simulation_data.get(
        "metadata", {}
    ).get("loads_catalog", [])

    loads_info = []

    for load in loads:
        loads_info.append({
            "load_id": load.get("load_id"),
            "name": load.get("name_en") or load.get("load_id"),
            "power_kw": load.get("power_kw"),
            "priority": load.get("priority"),
            "deferrable": load.get("deferrable"),
            "flexibility": load.get("flexibility"),
            "latest_completion_hour": load.get(
                "latest_completion_hour"
            )
        })

    warnings = []

    if rate is None:
        warnings.append(
            "Electricity rate is not available for the current tariff period."
        )

    if len(tariff_period["matching_periods"]) > 1:
        warnings.append(
            "Overlapping tariff periods detected in the tariff file."
        )

    return {
        "currency": tariff_data.get("currency"),
        "current_time": current_time,
        "tariff_period": tariff_period,
        "rate_fils_per_kwh": rate,
        "grid_emission_factor": tariff_data.get(
            "grid_emission_factor_kg_co2e_per_kwh"
        ),
        "loads": loads_info,
        "warnings": warnings
    }


def print_tariff_loads(data):
    """Display tariff and load information."""

    print("\n========== TARIFF & LOADS ==========")

    print(f"Current Time: {data['current_time']}")
    print(f"Tariff Period: {data['tariff_period']['period']}")
    print(f"Period Label: {data['tariff_period']['label']}")
    print(f"Electricity Rate: {data['rate_fils_per_kwh']} fils/kWh")
    print(f"Currency: {data['currency']}")

    print(
        f"Grid Emission Factor: "
        f"{data['grid_emission_factor']} kg CO2e/kWh"
    )

    print("\n---------- LOADS ----------")

    for load in data["loads"]:
        print(f"\nLoad: {load['name']}")
        print(f"Power: {load['power_kw']} kW")
        print(f"Priority: {load['priority']}")
        print(f"Deferrable: {load['deferrable']}")
        print(f"Flexibility: {load['flexibility']}")

    if data["warnings"]:
        print("\n---------- WARNINGS ----------")

        for warning in data["warnings"]:
            print(f"- {warning}")

    print("\n====================================")


if __name__ == "__main__":
    try:
        result = read_tariff_loads()
        print_tariff_loads(result)

    except (FileNotFoundError, ValueError, json.JSONDecodeError) as error:
        print(f"Error: {error}")

