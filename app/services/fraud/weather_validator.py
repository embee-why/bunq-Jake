import httpx
from app.models.claim import TruthMetadata

async def get_weather_at_incident(meta: TruthMetadata) -> dict:
    if not meta.has_gps or not meta.capture_timestamp_utc:
        return {"available": False, "reason": "no_gps_or_timestamp"}

    date_str = meta.capture_timestamp_utc[:10]  # "YYYY-MM-DD"
    lat = meta.gps_coordinates.lat
    lon = meta.gps_coordinates.lon

    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(
            "https://archive-api.open-meteo.com/v1/archive",
            params={
                "latitude": lat, "longitude": lon,
                "start_date": date_str, "end_date": date_str,
                "hourly": "precipitation,windspeed_10m,snowfall,weathercode"
            }
        )

    if resp.status_code != 200:
        return {"available": False, "reason": "api_error"}

    data = resp.json()
    # EXIF timestamp format: "2026:04:25 09:15:00"
    try:
        hour_idx = int(meta.capture_timestamp_utc[11:13])
    except (ValueError, IndexError):
        hour_idx = 12  # default to noon if parse fails

    hourly = data.get("hourly", {})
    return {
        "available": True,
        "precipitation_mm_h": hourly.get("precipitation", [0])[hour_idx],
        "wind_kmh": hourly.get("windspeed_10m", [0])[hour_idx],
        "snowfall_cm": hourly.get("snowfall", [0])[hour_idx],
        "weather_code": hourly.get("weathercode", [0])[hour_idx],
        "lat": lat, "lon": lon, "date": date_str, "hour": hour_idx
    }

def check_weather_damage_mismatch(weather: dict, damage_type: str) -> bool:
    if not weather.get("available"):
        return False
    precip = weather.get("precipitation_mm_h", 0)
    wind = weather.get("wind_kmh", 0)
    hail_or_storm_damage = damage_type in ("dent", "shatter", "flood")
    good_weather = precip < 2.0 and wind < 40.0
    return hail_or_storm_damage and good_weather
