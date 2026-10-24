"""OAuth 2.0 + PKCE Open Banking AISP Client for Fath (فتح).

Connects Smart Wealth (port 5002) as a registered Third-Party Provider (AISP)
to the Fath Saudi Open Banking Sandbox (port 5001) using RFC 7636 S256 PKCE.
"""

from __future__ import annotations

import base64
import hashlib
import os
import secrets
import sys
import urllib.parse
from typing import Any

try:
    import requests
except ImportError:  # pragma: no cover
    from pip._vendor import requests  # type: ignore[no-redef]
    sys.modules.setdefault("requests", requests)

# Public URL used exclusively for browser-facing OAuth authorization redirects
FATH_PUBLIC_URL = os.environ.get("FATH_PUBLIC_URL", "http://localhost:5001").rstrip("/")

# Internal URL used for server-to-server REST API calls (supports Docker service names)
FATH_INTERNAL_URL = os.environ.get(
    "FATH_INTERNAL_URL",
    os.environ.get("FATH_BASE_URL", "http://localhost:5001"),
).rstrip("/")

# Registered callback URI for Smart Wealth inside Fath's oauth_clients table
SMART_WEALTH_REDIRECT_URI = os.environ.get(
    "FATH_REDIRECT_URI",
    "http://localhost:5002/oauth/fath/callback",
)

# Pre-seeded OAuth client identifier and SAMA AIS scopes
FATH_CLIENT_ID = "smart_wealth_client"
FATH_SCOPES = "accounts:read balances:read transactions:read"
REQUEST_TIMEOUT_SECONDS = 10


class FathConnectionError(Exception):
    """Raised when the Fath Open Banking server is unreachable or returns an unexpected error."""


class FathAuthError(Exception):
    """Raised when OAuth token exchange fails or an access token is expired/revoked (HTTP 401/403)."""


def generate_pkce_pair() -> tuple[str, str]:
    """Generate a high-entropy PKCE (code_verifier, code_challenge) pair using S256."""
    # Generate a cryptographically random URL-safe verifier string
    code_verifier = secrets.token_urlsafe(32)
    # Compute SHA-256 digest over the ASCII representation of code_verifier
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    # Base64url-encode the digest and strip '=' padding per RFC 7636 Section 4.2
    code_challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return code_verifier, code_challenge


def build_authorization_url(code_challenge: str, state: str | None = None) -> str:
    """Build the full browser redirect URL to Fath's OAuth 2.0 consent page."""
    params: dict[str, str] = {
        "response_type": "code",
        "client_id": FATH_CLIENT_ID,
        "redirect_uri": SMART_WEALTH_REDIRECT_URI,
        "scope": FATH_SCOPES,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    if state:
        params["state"] = state

    query_string = urllib.parse.urlencode(params)
    return f"{FATH_PUBLIC_URL}/oauth/authorize?{query_string}"


def exchange_code_for_token(auth_code: str, code_verifier: str) -> str:
    """Exchange a single-use authorization code and PKCE verifier for a Bearer access token."""
    url = f"{FATH_INTERNAL_URL}/oauth/token"
    payload = {
        "grant_type": "authorization_code",
        "client_id": FATH_CLIENT_ID,
        "code": auth_code,
        "code_verifier": code_verifier,
        "redirect_uri": SMART_WEALTH_REDIRECT_URI,
    }
    try:
        response = requests.post(url, json=payload, timeout=REQUEST_TIMEOUT_SECONDS)
    except requests.RequestException as exc:
        raise FathConnectionError(f"Could not connect to Fath token endpoint: {exc}") from exc

    if response.status_code in (400, 401, 403):
        try:
            err_data = response.json()
            err_msg = err_data.get("error_description") or err_data.get("error") or "Token exchange failed"
        except ValueError:
            err_msg = "Token exchange rejected by Fath"
        raise FathAuthError(err_msg)

    if response.status_code >= 500:
        raise FathConnectionError(f"Fath server error ({response.status_code}) during token exchange")

    try:
        data = response.json()
    except ValueError as exc:
        raise FathConnectionError("Invalid JSON response from Fath token endpoint") from exc

    access_token = data.get("access_token")
    if not access_token:
        raise FathAuthError("No access_token returned by Fath")

    return str(access_token)


def fetch_accounts(access_token: str) -> list[dict[str, Any]]:
    """Fetch consented bank accounts from Fath's SAMA AIS /open-banking/v1/accounts endpoint."""
    url = f"{FATH_INTERNAL_URL}/open-banking/v1/accounts"
    headers = {"Authorization": f"Bearer {access_token}"}
    try:
        response = requests.get(url, headers=headers, timeout=REQUEST_TIMEOUT_SECONDS)
    except requests.RequestException as exc:
        raise FathConnectionError(f"Could not connect to Fath accounts endpoint: {exc}") from exc

    if response.status_code in (401, 403):
        raise FathAuthError("Access token is expired, invalid, or revoked")

    if response.status_code != 200:
        raise FathConnectionError(f"Unexpected status {response.status_code} fetching accounts from Fath")

    try:
        payload = response.json()
    except ValueError as exc:
        raise FathConnectionError("Invalid JSON response from Fath accounts endpoint") from exc

    accounts = payload.get("data", [])
    return accounts if isinstance(accounts, list) else []


def fetch_transactions(access_token: str, account_id: int | str) -> list[dict[str, Any]]:
    """Fetch up to 100 transactions for a specific bank account from Fath's SAMA AIS endpoint."""
    url = f"{FATH_INTERNAL_URL}/open-banking/v1/accounts/{account_id}/transactions"
    headers = {"Authorization": f"Bearer {access_token}"}
    params = {"pageSize": 100}
    try:
        response = requests.get(url, headers=headers, params=params, timeout=REQUEST_TIMEOUT_SECONDS)
    except requests.RequestException as exc:
        raise FathConnectionError(f"Could not connect to Fath transactions endpoint: {exc}") from exc

    if response.status_code in (401, 403):
        raise FathAuthError("Access token is expired, invalid, or revoked")

    if response.status_code != 200:
        raise FathConnectionError(f"Unexpected status {response.status_code} fetching transactions from Fath")

    try:
        payload = response.json()
    except ValueError as exc:
        raise FathConnectionError("Invalid JSON response from Fath transactions endpoint") from exc

    transactions = payload.get("data", [])
    return transactions if isinstance(transactions, list) else []


def revoke_token(access_token: str) -> bool:
    """Revoke an active Fath access token, ignoring network failures if Fath is offline."""
    url = f"{FATH_INTERNAL_URL}/oauth/revoke"
    payload = {"token": access_token, "client_id": FATH_CLIENT_ID}
    try:
        response = requests.post(url, json=payload, timeout=REQUEST_TIMEOUT_SECONDS)
        return response.status_code == 200
    except requests.RequestException:
        return False
