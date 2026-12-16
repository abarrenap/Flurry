"""Match the desktop weather to real conditions from Open-Meteo.

Open-Meteo needs no account and no API key. Data by Open-Meteo (CC BY 4.0).
All network calls run asynchronously through QtNetwork. The pure functions
below map data to weather modes and are covered by the offline test mode.
"""
import json
from dataclasses import dataclass

from PySide6.QtCore import QObject, QUrl, QUrlQuery, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

FORECAST_URL = 'https://api.open-meteo.com/v1/forecast'
GEOCODE_URL = 'https://geocoding-api.open-meteo.com/v1/search'
USER_AGENT = 'Flurry/1.0 (desktop weather matching)'
REFRESH_MS = 15 * 60 * 1000
RETRY_MS = 2 * 60 * 1000

SNOW, RAIN, STORM, LEAVES, PETALS, FIREFLIES, METEORS, MIST, CLOUDS, CLEAR = range(10)

# WMO weather interpretation codes used by Open-Meteo.
WMO = {
    0: (CLEAR, 'Clear'),
    1: (CLEAR, 'Mainly clear'),
    2: (CLOUDS, 'Partly cloudy'),
    3: (CLOUDS, 'Overcast'),
    45: (MIST, 'Fog'),
    48: (MIST, 'Rime fog'),
    51: (RAIN, 'Light drizzle'),
    53: (RAIN, 'Drizzle'),
    55: (RAIN, 'Dense drizzle'),
    56: (RAIN, 'Freezing drizzle'),
    57: (RAIN, 'Dense freezing drizzle'),
    61: (RAIN, 'Light rain'),
    63: (RAIN, 'Rain'),
    65: (RAIN, 'Heavy rain'),
    66: (RAIN, 'Freezing rain'),
    67: (RAIN, 'Heavy freezing rain'),
    71: (SNOW, 'Light snow'),
    73: (SNOW, 'Snow'),
    75: (SNOW, 'Heavy snow'),
    77: (SNOW, 'Snow grains'),
    80: (RAIN, 'Light showers'),
    81: (RAIN, 'Showers'),
    82: (RAIN, 'Violent showers'),
    85: (SNOW, 'Snow showers'),
    86: (SNOW, 'Heavy snow showers'),
    95: (STORM, 'Thunderstorm'),
    96: (STORM, 'Thunderstorm with hail'),
    99: (STORM, 'Heavy thunderstorm with hail'),
}
# Codes that should never look light, even when precipitation rate is low.
MIN_AMOUNT = {63: 1, 65: 2, 73: 1, 75: 2, 81: 1, 82: 2, 86: 2, 95: 1, 96: 2, 99: 2}


@dataclass
class Outlook:
    mode: int
    amount: int
    label: str
    temperature: float | None = None


def outlook_from_open_meteo(payload):
    """Convert an Open-Meteo forecast response into an Outlook."""
    current = payload.get('current') or {}
    try:
        code = int(current.get('weather_code', -1))
    except (TypeError, ValueError):
        code = -1
    mode, label = WMO.get(code, (CLOUDS, 'Cloudy'))

    def number(key):
        value = current.get(key)
        if value is None:
            return 0.0
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0

    rain = number('precipitation')
    snowfall = number('snowfall')
    gusts = number('wind_gusts_10m')
    temperature = None
    if current.get('temperature_2m') is not None:
        try:
            temperature = round(float(current['temperature_2m']), 1)
        except (TypeError, ValueError):
            temperature = None

    if mode == SNOW and snowfall > 0:
        rate = snowfall
        amount = 0 if rate < 0.4 else 1 if rate < 1.5 else 2
    else:
        rate = rain
        amount = 0 if rate < 0.5 else 1 if rate < 2.5 else 2
    amount = max(amount, MIN_AMOUNT.get(code, 0))
    if mode in (CLEAR, MIST, CLOUDS):
        amount = 1
    if mode == RAIN and gusts >= 70:
        mode, label = STORM, 'Windy rain'
    return Outlook(mode=mode, amount=amount, label=label, temperature=temperature)


def parse_places(payload):
    """Extract valid places from an Open-Meteo geocoding response."""
    places = []
    for item in payload.get('results') or []:
        if not isinstance(item, dict):
            continue
        try:
            name = str(item.get('name') or '').strip()
            latitude = float(item['latitude'])
            longitude = float(item['longitude'])
        except (KeyError, TypeError, ValueError):
            continue
        if not name or not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
            continue
        places.append({
            'name': name,
            'latitude': latitude,
            'longitude': longitude,
            'country': str(item.get('country') or '').strip(),
            'admin1': str(item.get('admin1') or '').strip(),
        })
    return places


def parse_place(raw):
    """Validate a saved place (dict or JSON text). Return None when invalid."""
    if isinstance(raw, dict):
        data = raw
    elif isinstance(raw, str) and raw.strip():
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            return None
    else:
        return None
    if not isinstance(data, dict):
        return None
    try:
        name = str(data.get('name') or '').strip()
        latitude = float(data['latitude'])
        longitude = float(data['longitude'])
    except (KeyError, TypeError, ValueError):
        return None
    if not name or not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        return None
    return {
        'name': name,
        'latitude': latitude,
        'longitude': longitude,
        'country': str(data.get('country') or ''),
        'admin1': str(data.get('admin1') or ''),
    }


def place_text(place):
    parts = [place.get('name', '')]
    country = place.get('country', '')
    if country and country != parts[0]:
        parts.append(country)
    return ', '.join(part for part in parts if part)


def forecast_url(place):
    url = QUrl(FORECAST_URL)
    query = QUrlQuery()
    query.addQueryItem('latitude', f"{place['latitude']:.4f}")
    query.addQueryItem('longitude', f"{place['longitude']:.4f}")
    query.addQueryItem(
        'current',
        'weather_code,precipitation,rain,snowfall,wind_gusts_10m,cloud_cover,is_day,temperature_2m',
    )
    query.addQueryItem('timezone', 'auto')
    url.setQuery(query)
    return url


def geocode_url(name):
    url = QUrl(GEOCODE_URL)
    query = QUrlQuery()
    query.addQueryItem('name', name)
    query.addQueryItem('count', '6')
    query.addQueryItem('language', 'en')
    query.addQueryItem('format', 'json')
    url.setQuery(query)
    return url


class WeatherService(QObject):
    """Async Open-Meteo client: forecast refresh and city search."""
    updated = Signal(object)
    failed = Signal(str)
    found = Signal(list)
    searchFailed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.net = QNetworkAccessManager(self)
        self.place = None
        self._generation = 0
        self._search_generation = 0

    def set_place(self, place):
        self.place = place

    def _request(self, url):
        request = QNetworkRequest(url)
        request.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, USER_AGENT)
        if hasattr(request, 'setTransferTimeout'):
            request.setTransferTimeout(15000)
        return self.net.get(request)

    @staticmethod
    def _error_text(reply):
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        if isinstance(status, int) and status >= 400:
            if status == 429:
                return 'Weather service is busy'
            return f'Weather service returned HTTP {status}'
        return 'Weather service is offline'

    def refresh(self):
        if not self.place:
            return
        self._generation += 1
        generation = self._generation
        reply = self._request(forecast_url(self.place))
        reply.finished.connect(lambda g=generation, r=reply: self._forecast_done(g, r))

    def _forecast_done(self, generation, reply):
        reply.deleteLater()
        if generation != self._generation:
            return
        if reply.error() != QNetworkReply.NetworkError.NoError:
            self.failed.emit(self._error_text(reply))
            return
        try:
            payload = json.loads(bytes(reply.readAll()).decode('utf-8'))
            outlook = outlook_from_open_meteo(payload)
        except Exception:
            self.failed.emit('Weather data is not valid')
            return
        self.updated.emit(outlook)

    def search(self, query):
        query = query.strip()
        if len(query) < 2:
            self.searchFailed.emit('Type at least 2 letters')
            return
        self._search_generation += 1
        generation = self._search_generation
        reply = self._request(geocode_url(query))
        reply.finished.connect(lambda g=generation, r=reply: self._search_done(g, r))

    def _search_done(self, generation, reply):
        reply.deleteLater()
        if generation != self._search_generation:
            return
        if reply.error() != QNetworkReply.NetworkError.NoError:
            self.searchFailed.emit(self._error_text(reply))
            return
        try:
            payload = json.loads(bytes(reply.readAll()).decode('utf-8'))
        except Exception:
            self.searchFailed.emit('Weather data is not valid')
            return
        self.found.emit(parse_places(payload))
