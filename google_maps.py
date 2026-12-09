from collections.abc import Mapping
from urllib.parse import urlencode


GOOGLE_MAPS_URL = "https://www.google.com/maps"


def _coordinate_pair(point: Mapping | None) -> str | None:
    if point is None:
        return None

    lat, lon = point.get("lat"), point.get("lon")
    if type(lat) not in (float, int) or type(lon) not in (float, int):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return f"{lat},{lon}"


def google_maps_location(point: Mapping) -> str | None:
    coordinates = _coordinate_pair(point)
    if coordinates is None:
        return None
    return f"{GOOGLE_MAPS_URL}/search/?{urlencode({'api': 1, 'query': coordinates})}"


def google_maps_directions(start: Mapping | None, end: Mapping | None) -> str | None:
    origin = _coordinate_pair(start)
    destination = _coordinate_pair(end)
    if origin is None or destination is None:
        return None

    params = {"api": 1, "origin": origin, "destination": destination, "travelmode": "driving"}
    return f"{GOOGLE_MAPS_URL}/dir/?{urlencode(params)}"


def google_maps_embed(api_key: str, center: Mapping, zoom: int) -> str | None:
    coordinates = _coordinate_pair(center)
    if not api_key or coordinates is None:
        return None
    params = {"key": api_key, "center": coordinates, "zoom": zoom, "language": "ar", "region": "EG"}
    return f"{GOOGLE_MAPS_URL}/embed/v1/view?{urlencode(params)}"
