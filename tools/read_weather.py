
import argparse
import json
from pathlib import Path
from datetime import datetime


BASE_DIR = Path(__file__).resolve().parent.parent
WEATHER_FILE = BASE_DIR / "data" / "jordan_weather_all_regions.json"


def load_weather_data():
    if not WEATHER_FILE.exists():
        raise FileNotFoundError(
            f"Weather file not found: {WEATHER_FILE}\n"
            "Run fetch_weather.py first."
        )

    with open(WEATHER_FILE, "r", encoding="utf-8") as file:
        return json.load(file)


def find_hourly_data(data, path=""):
    results = []

    if isinstance(data, dict):
        hourly = data.get("hourly")

        if isinstance(hourly, dict):
            if isinstance(hourly.get("time"), list):
                results.append({
                    "region": path or "Unknown",
                    "hourly": hourly
                })

        for key, value in data.items():
            if isinstance(value, (dict, list)):
                child_path = f"{path}/{key}" if path else str(key)
                results.extend(find_hourly_data(value, child_path))

    elif isinstance(data, list):
        for index, value in enumerate(data):
            child_path = f"{path}/{index}"
            results.extend(find_hourly_data(value, child_path))

    return results


def select_region(weather_data, region_name=None):
    candidates = find_hourly_data(weather_data)

    if not candidates:
        raise ValueError(
            "No valid hourly weather data found in the JSON file."
        )

    if region_name:
        matches = [
            item for item in candidates
            if region_name.lower() in item["region"].lower()
        ]

        if not matches:
            available = [item["region"] for item in candidates]
            raise ValueError(
                f"Region '{region_name}' was not found. "
                f"Available regions: {available}"
            )

        return matches[0]

    return candidates[0]


def get_value(values, index, default=None):
    if not isinstance(values, list) or index >= len(values):
        return default

    return values[index]


def classify_solar_conditions(radiation, cloud_cover):
    if radiation is None:
        return "Unknown"

    if radiation >= 600 and (cloud_cover is None or cloud_cover < 40):
        return "Excellent"

    if radiation >= 300:
        return "Good"

    if radiation >= 100:
        return "Moderate"

    return "Low"


def build_weather_forecast(hourly, number_of_hours=12):
    times = hourly.get("time", [])
    temperatures = hourly.get("temperature_2m", [])
    cloud_cover = hourly.get("cloud_cover", [])
    radiation = hourly.get("shortwave_radiation", [])

    forecast = []

    for index, timestamp in enumerate(times[:number_of_hours]):
        temperature = get_value(temperatures, index)
        clouds = get_value(cloud_cover, index)
        solar_radiation = get_value(radiation, index)

        conditions = classify_solar_conditions(
            solar_radiation,
            clouds
        )

        forecast.append({
            "timestamp": timestamp,
            "temperature_c": temperature,
            "cloud_cover_pct": clouds,
            "solar_radiation_w_m2": solar_radiation,
            "solar_conditions": conditions
        })

    return forecast


def print_weather_report(region, forecast):
    print("\n========== WEATHER FORECAST ==========")
    print(f"Region: {region}")
    print(f"Forecast Hours: {len(forecast)}")
    print("--------------------------------------")

    for item in forecast:
        print(f"Time: {item['timestamp']}")
        print(f"Temperature: {item['temperature_c']} C")
        print(f"Cloud Cover: {item['cloud_cover_pct']} %")
        print(
            f"Solar Radiation: "
            f"{item['solar_radiation_w_m2']} W/m2"
        )
        print(f"Solar Conditions: {item['solar_conditions']}")
        print("--------------------------------------")

    print("======================================\n")


def read_weather(region_name=None, number_of_hours=12):
    data = load_weather_data()

    selected = select_region(data, region_name)

    forecast = build_weather_forecast(
        selected["hourly"],
        number_of_hours
    )

    return {
        "region": selected["region"],
        "forecast": forecast
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Read weather forecasts for the solar energy agent."
    )

    parser.add_argument(
        "--region",
        type=str,
        default=None,
        help="Region name to read, for example: amman"
    )

    parser.add_argument(
        "--hours",
        type=int,
        default=12,
        help="Number of forecast hours to display."
    )

    args = parser.parse_args()

    try:
        result = read_weather(
            region_name=args.region,
            number_of_hours=args.hours
        )

        print_weather_report(
            result["region"],
            result["forecast"]
        )

    except (FileNotFoundError, ValueError, json.JSONDecodeError) as error:
        print(f"Error: {error}")

