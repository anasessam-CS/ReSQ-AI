import re
from collections.abc import Mapping
from contextlib import closing
from http.client import HTTPSConnection, HTTPException
from time import monotonic
from urllib.parse import SplitResult, parse_qs, unquote, unquote_plus, urlencode, urljoin, urlsplit


GOOGLE_MAPS_URL = "https://www.google.com/maps"
_MAPS_HOSTS = {"google.com", "www.google.com", "maps.google.com",
               "google.com.eg", "www.google.com.eg", "maps.google.com.eg"}
_NUMBER = r"[+-]?[0-9]{1,3}(?:\.[0-9]{1,16})?"
_PAIR = rf"({_NUMBER})\s*,\s*({_NUMBER})"
_SHARE_LINK_ERROR = "الصق رابط Google Maps كامل ومباشر لموقع أو لدبوس واحد."
_PIN_ERROR = "الرابط مفيهوش إحداثيات واضحة للموقع. حط دبوس على الخريطة وانسخ رابط المشاركة."
_SHORT_LINK_ERROR = "تعذر فتح رابط Google Maps المختصر. افتح الرابط وانسخ الرابط الكامل للموقع."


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


def _maps_link_kind(url: SplitResult) -> str | None:
    host, path = url.hostname, url.path
    if url.scheme != "https" or url.netloc.lower() != host:
        return None
    if host == "maps.app.goo.gl" and re.fullmatch(r"/[\w-]{3,128}/?", path, re.ASCII):
        return "short"
    if host in {"goo.gl", "www.goo.gl"} and re.fullmatch(r"/maps/[\w-]{3,128}/?", path, re.ASCII):
        return "short"
    if host in _MAPS_HOSTS and (
        path == "/maps" or path.startswith("/maps/")
        or (host.startswith("maps.") and path in {"", "/"})
    ):
        return "full"
    return None


def _split_maps_url(value: str) -> SplitResult:
    if not value or len(value) > 8192 or "\\" in value or re.search(r"[\s\x00-\x1f\x7f]", value):
        raise ValueError(_SHARE_LINK_ERROR)
    try:
        url = urlsplit(value)
    except ValueError:
        raise ValueError(_SHARE_LINK_ERROR) from None
    if not _maps_link_kind(url):
        raise ValueError(_SHARE_LINK_ERROR)
    return url


def _expand_maps_url(url: SplitResult) -> SplitResult:
    deadline = monotonic() + 5
    seen = set()
    for _ in range(3):
        target = (url.hostname, url.path)
        remaining = deadline - monotonic()
        if remaining <= 0 or target in seen:
            break
        seen.add(target)
        try:
            # Request only the share ID. Never send query strings, cookies, or a report.
            with closing(HTTPSConnection(url.hostname, timeout=min(remaining, 2))) as connection:
                connection.request("HEAD", url.path)
                response = connection.getresponse()
                if response.status not in {301, 302, 303, 307, 308}:
                    break
                location = response.getheader("Location")
            if not location:
                break
            url = _split_maps_url(urljoin(url.geturl(), location))
        except (ValueError, OSError, HTTPException):
            break
        if _maps_link_kind(url) == "full":
            return url
    raise ValueError(_SHORT_LINK_ERROR)


def _share_coordinates(latitude: str, longitude: str) -> tuple[float, float]:
    lat, lon = float(latitude), float(longitude)
    if -90 <= lat <= 90 and -180 <= lon <= 180:
        return lat, lon
    raise ValueError(_PIN_ERROR)


def google_maps_shared_coordinates(value: str) -> tuple[float, float]:
    """Read a coordinate pin from a single Google Maps HTTPS share link."""
    url = _split_maps_url(value.strip())
    if _maps_link_kind(url) == "short":
        url = _expand_maps_url(url)
    try:
        query = parse_qs(url.query, max_num_fields=100)
    except ValueError:
        raise ValueError(_SHARE_LINK_ERROR) from None
    path = url.path.removeprefix("/maps").strip("/")
    sections = path.split("/")
    if sections[0] == "dir" or "daddr" in query or "pano" in query.get("map_action", []) or "c" in query.get("layer", []):
        raise ValueError(_PIN_ERROR)

    query_pins = {
        _share_coordinates(*match.groups())
        for key in ("query", "q")
        for entry in query.get(key, [])
        if (match := re.fullmatch(_PAIR, entry.strip().removeprefix("loc:")))
    }
    if len(query_pins) == 1:
        return next(iter(query_pins))
    if len(query_pins) > 1:
        raise ValueError(_PIN_ERROR)

    if sections[0] in {"place", "search"} and len(sections) > 1:
        label = unquote_plus(sections[1])
        if match := re.fullmatch(_PAIR, label.strip()):
            return _share_coordinates(*match.groups())
        place_pins = {
            _share_coordinates(*match)
            for section in sections[2:]
            if section.startswith("data=")
            for match in re.findall(rf"!3d({_NUMBER})!4d({_NUMBER})(?=!|$)", unquote(section))
        }
        if len(place_pins) == 1:
            return next(iter(place_pins))
        viewport = sections[2] if len(sections) > 2 and label.casefold() in {"dropped pin", "دبوس مثبّت", "دبوس مثبت"} else ""
    else:
        # A bare map URL can specify a center, but a named place's @ coordinates
        # are merely its camera position and must not override the selected pin.
        viewport = sections[0] if "q" not in query and "query" not in query else ""

    if match := re.fullmatch(rf"@{_PAIR},[0-9]+(?:\.[0-9]+)?z", viewport):
        return _share_coordinates(*match.groups())
    if not path and "q" not in query and "query" not in query:
        center = query.get("ll", [])
        if len(center) == 1 and (match := re.fullmatch(_PAIR, center[0])):
            return _share_coordinates(*match.groups())
    raise ValueError(_PIN_ERROR)
