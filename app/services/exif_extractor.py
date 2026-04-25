import io
import piexif
from PIL import Image
from app.models.claim import TruthMetadata, GpsCoordinates, ExifFlags

def _dms_to_decimal(dms_tuple, ref: bytes) -> float:
    d, m, s = [v[0] / v[1] for v in dms_tuple]
    decimal = d + m / 60 + s / 3600
    if ref in (b'S', b'W'):
        decimal = -decimal
    return round(decimal, 6)

def extract_truth_metadata(image_bytes: bytes) -> TruthMetadata:
    try:
        img = Image.open(io.BytesIO(image_bytes))
        raw_exif = img.info.get("exif", b"")
        if not raw_exif:
            return TruthMetadata(flags=ExifFlags(gps_missing=True, timestamp_missing=True))

        exif = piexif.load(raw_exif)
    except Exception:
        return TruthMetadata(flags=ExifFlags(gps_missing=True, timestamp_missing=True))

    # Timestamp — EXIF format is "YYYY:MM:DD HH:MM:SS"; normalise to ISO "YYYY-MM-DD HH:MM:SS"
    ts_raw = exif.get("Exif", {}).get(piexif.ExifIFD.DateTimeOriginal)
    if ts_raw:
        ts_str = ts_raw.decode(errors="ignore")
        # Replace the first two colons in the date part only
        timestamp = ts_str[:10].replace(":", "-") + ts_str[10:]
    else:
        timestamp = None

    # GPS — guard both lat and lon before accepting either
    gps = exif.get("GPS", {})
    lat = lon = None
    if gps.get(piexif.GPSIFD.GPSLatitude) and gps.get(piexif.GPSIFD.GPSLongitude):
        lat = _dms_to_decimal(gps[piexif.GPSIFD.GPSLatitude], gps.get(piexif.GPSIFD.GPSLatitudeRef, b'N'))
        lon = _dms_to_decimal(gps[piexif.GPSIFD.GPSLongitude], gps.get(piexif.GPSIFD.GPSLongitudeRef, b'E'))

    # Camera info
    ifd0 = exif.get("0th", {})
    make = ifd0.get(piexif.ImageIFD.Make, b"").decode(errors="ignore").strip()
    model = ifd0.get(piexif.ImageIFD.Model, b"").decode(errors="ignore").strip()
    software = ifd0.get(piexif.ImageIFD.Software, b"").decode(errors="ignore").strip()

    return TruthMetadata(
        capture_timestamp_utc=timestamp,
        gps_coordinates=GpsCoordinates(lat=lat, lon=lon),
        camera_make=make,
        camera_model=model,
        software_edited=software,
        has_gps=lat is not None,
        flags=ExifFlags(
            gps_missing=lat is None,
            software_edit_detected=bool(software),
            timestamp_missing=timestamp is None,
        )
    )
