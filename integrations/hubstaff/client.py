import os
from pathlib import Path
from time import time
from urllib.parse import urlparse

import httpx
from dotenv import dotenv_values, load_dotenv, set_key

ENV_FILE = str(Path(__file__).resolve().parents[2] / ".env")
load_dotenv(ENV_FILE)


def _require_https_url(name: str) -> str:
    url = os.getenv(name)
    if not url or urlparse(url).scheme != "https":
        raise ValueError(f"{name} must be a valid https:// URL.")
    return url.rstrip("/")


class HubstaffClient:
    def __init__(self):
        config = dotenv_values(ENV_FILE)
        self.auth_url = _require_https_url("HUBSTAFF_AUTH_URL")
        self.api_url = _require_https_url("HUBSTAFF_API_URL")
        self.access_token = config.get("HUBSTAFF_ACCESS_TOKEN")
        self.expires_at = float(config.get("HUBSTAFF_TOKEN_EXPIRES_AT") or 0)

    def authenticate(self):
        refresh_token = dotenv_values(ENV_FILE).get("HUBSTAFF_PERSONAL_ACCESS_TOKEN")
        if not refresh_token:
            raise ValueError("Missing configuration: HUBSTAFF_PERSONAL_ACCESS_TOKEN")
        response = httpx.post(
            self.auth_url,
            data={"grant_type": "refresh_token", "refresh_token": refresh_token},
            timeout=30,
        )

        if response.is_error:
            try:
                error = response.json().get("error", "unknown_error")
            except ValueError:
                error = "unknown_error"

            raise RuntimeError(
                f"Hubstaff authentication failed: {response.status_code} - {error}"
            )

        tokens = response.json()
        self.access_token = tokens["access_token"]
        self.expires_at = time() + tokens["expires_in"] - 60

        set_key(ENV_FILE, "HUBSTAFF_PERSONAL_ACCESS_TOKEN", tokens["refresh_token"])
        set_key(ENV_FILE, "HUBSTAFF_ACCESS_TOKEN", self.access_token)
        set_key(ENV_FILE, "HUBSTAFF_TOKEN_EXPIRES_AT", str(self.expires_at))
        os.chmod(ENV_FILE, 0o600)

    def _request(self, endpoint: str, params: dict | None = None) -> httpx.Response:
        return httpx.get(
            f"{self.api_url}/{endpoint}",
            headers={"Authorization": f"Bearer {self.access_token}"},
            params=params,
            timeout=30,
        )

    def get(self, endpoint: str, params: dict | None = None) -> dict:
        if not self.access_token or time() >= self.expires_at:
            self.authenticate()

        response = self._request(endpoint, params)

        if response.status_code == 401:
            self.authenticate()
            response = self._request(endpoint, params)

        response.raise_for_status()
        return response.json()

    def get_all(self, endpoint: str, key: str, params: dict | None = None) -> list[dict]:
        params = dict(params or {})
        records = []

        while True:
            data = self.get(endpoint, params)
            records.extend(data.get(key, []))
            next_page = data.get("pagination", {}).get("next_page_start_id")

            if not next_page:
                return records

            params["page_start_id"] = next_page
