#! /usr/bin/env python
# -*- coding: utf-8 -*-
"""Map-provider URLs and display-only coordinate conversion."""

import base64
import hashlib
import hmac
import json
import urllib.error
import urllib.parse
import urllib.request

import numpy as np


_AMAP_BATCH_SIZE = 40
_AMAP_CONVERT_URL = (
    "https://restapi.amap.com/v3/assistant/coordinate/convert")
_AMAP_STATIC_URL = "https://restapi.amap.com/v3/staticmap"
_GOOGLE_STATIC_HOST = "https://maps.googleapis.com"


class MapProviderError(ValueError):
    """Raised when a map provider rejects or cannot complete a request."""


def resolve_map_provider(provider, google_api_key=None, amap_api_key=None):
    """Resolve auto selection and validate explicit map-provider keys."""
    provider = (provider or 'auto').lower()
    if provider not in ('auto', 'none', 'google', 'amap'):
        raise ValueError(
            "map_provider must be auto, none, google, or amap")
    if provider == 'auto':
        if amap_api_key:
            return 'amap'
        if google_api_key:
            return 'google'
        return 'none'
    if provider == 'google' and not google_api_key:
        raise ValueError(
            "google map provider requires google_api_key")
    if provider == 'amap' and not amap_api_key:
        raise ValueError("amap map provider requires amap_api_key")
    return provider


def fetch_url_bytes(url, timeout=15):
    """Fetch a provider response while hiding credentials from errors."""
    try:
        return urllib.request.urlopen(url, timeout=timeout).read()
    except (urllib.error.URLError, OSError) as error:
        raise MapProviderError(
            "map provider request failed: {0}".
            format(getattr(error, 'reason', error))) from error


def convert_wgs84_to_gcj02(portals_ll, amap_api_key,
                           fetch=fetch_url_bytes):
    """Convert WGS-84 radians to GCJ-02 radians with AMap Web Service."""
    if not amap_api_key:
        raise ValueError("amap_api_key is required for coordinate conversion")

    portals_degrees = np.rad2deg(np.asarray(portals_ll, dtype=float))
    converted = []
    for start in range(0, len(portals_degrees), _AMAP_BATCH_SIZE):
        batch = portals_degrees[start:start + _AMAP_BATCH_SIZE]
        locations = '|'.join(
            "{0:.6f},{1:.6f}".format(lon, lat)
            for lon, lat in batch)
        query = urllib.parse.urlencode({
            'locations': locations,
            'coordsys': 'gps',
            'output': 'json',
            'key': amap_api_key,
        }, safe='|,')
        response_bytes = fetch(_AMAP_CONVERT_URL + '?' + query)
        try:
            response = json.loads(response_bytes.decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise MapProviderError(
                "AMap coordinate conversion returned invalid JSON") from error
        if str(response.get('status')) != '1':
            raise MapProviderError(
                "AMap coordinate conversion failed: {0}".
                format(response.get('info', 'unknown error')))

        locations_result = response.get('locations', '')
        batch_converted = []
        try:
            for location in locations_result.split(';'):
                lon, lat = location.split(',')
                batch_converted.append((float(lon), float(lat)))
        except (TypeError, ValueError) as error:
            raise MapProviderError(
                "AMap coordinate conversion returned invalid locations") \
                from error
        if len(batch_converted) != len(batch):
            raise MapProviderError(
                "AMap coordinate conversion returned {0} of {1} points".
                format(len(batch_converted), len(batch)))
        converted.extend(batch_converted)

    return np.deg2rad(np.asarray(converted, dtype=float))


def google_static_map_url(center, zoom, api_key, api_secret=None):
    """Build a Google Static Maps request URL."""
    path = ("/maps/api/staticmap?size=640x640&"
            "style=feature:poi%7Celement:labels.text%7C"
            "visibility:off&style=feature:poi.business%7C"
            "visibility:off&style=feature:road%7C"
            "element:labels.icon%7Cvisibility:off&"
            "style=feature:transit%7Cvisibility:off&"
            "center={0},{1}&zoom={2}&key={3}".
            format(center[1], center[0], zoom, api_key))
    if api_secret is not None:
        key = base64.urlsafe_b64decode(api_secret)
        signature = hmac.new(
            key, path.encode('UTF-8'), hashlib.sha1)
        signature = base64.urlsafe_b64encode(
            signature.digest()).decode('UTF-8')
        path += '&signature={0}'.format(signature)
    return _GOOGLE_STATIC_HOST + path


def amap_static_map_url(center, zoom, api_key):
    """Build an AMap Static Map request URL for a GCJ-02 center."""
    query = urllib.parse.urlencode({
        'location': "{0:.6f},{1:.6f}".format(center[0], center[1]),
        'zoom': int(zoom),
        'size': '640*640',
        'scale': 1,
        'traffic': 0,
        'key': api_key,
    }, safe=',*')
    return _AMAP_STATIC_URL + '?' + query
