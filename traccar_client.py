import os, requests
from typing import List

TRACCAR_BASE_URL = os.getenv("TRACCAR_BASE_URL", "").rstrip("/")
TRACCAR_USERNAME = os.getenv("TRACCAR_USERNAME", "")
TRACCAR_PASSWORD = os.getenv("TRACCAR_PASSWORD", "")

class TraccarError(Exception): pass

def _session():
    if not TRACCAR_BASE_URL or not TRACCAR_USERNAME or not TRACCAR_PASSWORD:
        raise TraccarError("Traccar not configured")
    s = requests.Session()
    s.auth = (TRACCAR_USERNAME, TRACCAR_PASSWORD)
    s.headers.update({"Accept": "application/json"})
    return s

def fetch_positions_by_device_ids(device_ids: List[int]):
    if not device_ids: return {}
    sess = _session()
    params = [("deviceId", str(did)) for did in device_ids]
    url = f"{TRACCAR_BASE_URL}/api/positions"
    r = sess.get(url, params=params, timeout=10)
    if r.status_code != 200:
        raise TraccarError(f"Traccar error: {r.status_code} {r.text[:200]}")
    out = {}
    for item in r.json():
        out[item.get("deviceId")] = item
    return out
