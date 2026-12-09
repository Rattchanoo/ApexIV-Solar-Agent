import json
from pathlib import Path
import urllib.request

# قائمة شاملة لمحافظات ومناطق الأردن الرئيسية
JORDAN_REGIONS = {
    "amman": {"name": "عمّان", "lat": 31.9539, "lon": 35.9106},
    "irbid": {"name": "إربد", "lat": 32.5556, "lon": 35.8500},
    "zarqa": {"name": "الزرقاء", "lat": 32.0728, "lon": 36.0880},
    "balqa": {"name": "البلقاء (السلط)", "lat": 32.0392, "lon": 35.7272},
    "madaba": {"name": "مأدبا", "lat": 31.7160, "lon": 35.7941},
    "jerash": {"name": "جرش", "lat": 32.2747, "lon": 35.8961},
    "ajloun": {"name": "عجلون", "lat": 32.3326, "lon": 35.7518},
    "mafraq": {"name": "المفرق", "lat": 32.3429, "lon": 36.2081},
    "karak": {"name": "الكرك", "lat": 31.1853, "lon": 35.7048},
    "tafilah": {"name": "الطفيلة", "lat": 30.8338, "lon": 35.6044},
    "maan": {"name": "معان", "lat": 30.1962, "lon": 35.7342},
    "aqaba": {"name": "العقبة", "lat": 29.5321, "lon": 35.0063},
    "north_jordan_valley": {
        "name": "الأغوار الشمالية والوسطى",
        "lat": 32.1900,
        "lon": 35.6200,
    },
    "south_jordan_valley": {
        "name": "الأغوار الجنوبية (غور الصافي)",
        "lat": 31.0333,
        "lon": 35.4833,
    },
}


def get_weather_for_region(
    region_key: str | None = None,
    forecast_days: int = 1,
    custom_lat: float | None = None,
    custom_lon: float | None = None,
    custom_name: str = "موقع مخصص",
) -> dict:
  """تجلب توقعات الطقس والإشعاع الشمسي لمنطقة في الأردن أو لإحداثيات مخصصة."""
  if custom_lat is not None and custom_lon is not None:
    lat, lon = custom_lat, custom_lon
    label = custom_name
    key = region_key or "custom_location"
  else:
    if region_key not in JORDAN_REGIONS:
      raise ValueError(
          f"المنطقة غير موجودة. اختر من: {list(JORDAN_REGIONS.keys())}"
      )
    region = JORDAN_REGIONS[region_key]
    lat, lon = region["lat"], region["lon"]
    label = region["name"]
    key = region_key

  url = (
      "https://api.open-meteo.com/v1/forecast"
      f"?latitude={lat}&longitude={lon}"
      "&hourly=temperature_2m,cloud_cover,shortwave_radiation"
      f"&timezone=auto&forecast_days={forecast_days}"
  )

  with urllib.request.urlopen(url, timeout=15) as response:
    data = json.loads(response.read().decode("utf-8"))

  return {
      "region_key": key,
      "region_name": label,
      "latitude": lat,
      "longitude": lon,
      "hourly": data["hourly"],
  }


if __name__ == "__main__":
  Path("data").mkdir(exist_ok=True)
  all_regions_weather = {}

  for key in JORDAN_REGIONS:
    all_regions_weather[key] = get_weather_for_region(key, forecast_days=1)
    print(f"تم جلب بيانات: {JORDAN_REGIONS[key]['name']}")

  output_file = Path("data/jordan_weather_all_regions.json")
  with open(output_file, "w", encoding="utf-8") as f:
    json.dump(all_regions_weather, f, ensure_ascii=False, indent=2)

  print(
      f"\nتم حفظ بيانات جميع المناطق ({len(JORDAN_REGIONS)} منطقة) في:"
      f" {output_file}"
  )