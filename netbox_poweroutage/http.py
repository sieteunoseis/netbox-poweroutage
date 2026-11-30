"""Shared HTTP session for source adapters."""

import requests

from . import __version__

USER_AGENT = f"netbox-poweroutage/{__version__}"


def session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
    return s


def get_json(sess: requests.Session, url: str, params: dict | None = None, timeout: int = 30):
    response = sess.get(url, params=params, timeout=timeout)
    response.raise_for_status()
    return response.json()


def post_json(sess: requests.Session, url: str, body: dict, timeout: int = 30):
    response = sess.post(url, json=body, timeout=timeout)
    response.raise_for_status()
    return response.json()
