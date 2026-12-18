"""payOS v2 hosted payment links. https://payos.vn/docs/api/"""

import hmac
import json
import os
import re
from urllib.parse import urlsplit

import requests


API = "https://api-merchant.payos.vn/v2/payment-requests"
CHECKOUT = "https://pay.payos.vn"


class PayOSError(Exception):
    """Only stable local error codes may be persisted or exposed."""


class LinkNotFound(PayOSError):
    pass


def _value(value):
    # payOS Python SDK CryptoProvider.create_signature_from_object, v2.
    if value in (None, "null", "undefined"):
        return ""
    if isinstance(value, (list, dict, bool)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return str(value)


def _signature(data, key):
    message = "&".join(f"{k}={_value(data[k])}" for k in sorted(data))
    return hmac.digest(key, message.encode("utf-8"), "sha256").hex()


def checkout_url(link_id, url=None):
    if not isinstance(link_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", link_id):
        raise PayOSError("invalid_link")
    # GET returns the link id, but unlike POST it omits checkoutUrl.
    if url is None:
        return f"{CHECKOUT}/web/{link_id}"
    if not isinstance(url, str) or not url.startswith(CHECKOUT + "/") or any(
        ch.isspace() or ch == "\\" or ord(ch) < 32 for ch in url
    ):
        raise PayOSError("invalid_checkout")
    path = urlsplit(url).path
    if path.startswith("/web/") and path.rstrip("/") != f"/web/{link_id}":
        raise PayOSError("invalid_checkout")
    return url


class PayOS:
    def __init__(self, client_id, api_key, checksum_key, return_url, cancel_url):
        self.headers = {"x-client-id": client_id, "x-api-key": api_key}
        self.key = checksum_key.encode()
        self.return_url = return_url
        self.cancel_url = cancel_url

    @classmethod
    def from_env(cls):
        if os.getenv("WMS_PAYOS_ENABLED") != "1":
            return None
        creds = [os.getenv("WMS_PAYOS_" + name, "").strip() for name in ("CLIENT_ID", "API_KEY", "CHECKSUM_KEY")]
        back = os.getenv("WMS_PAYOS_RETURN_URL", "").strip()
        cancel = os.getenv("WMS_PAYOS_CANCEL_URL", "").strip() or back
        for url in (back, cancel):
            parsed = urlsplit(url)
            if (not all(creds) or parsed.scheme != "https" or not parsed.hostname
                    or parsed.username is not None or parsed.password is not None or parsed.fragment):
                raise RuntimeError("payOS requires credentials and fixed HTTPS return and cancel URLs.")
        return cls(*creds, back, cancel)

    def verify(self, envelope):
        if not isinstance(envelope, dict) or not isinstance(envelope.get("data"), dict):
            raise PayOSError("invalid_envelope")
        data = envelope["data"]
        signature = envelope.get("signature")
        if not isinstance(signature, str) or not re.fullmatch("[a-fA-F0-9]{64}", signature):
            raise PayOSError("invalid_signature")
        try:
            expected = _signature(data, self.key)
        except (ValueError, RecursionError):
            raise PayOSError("invalid_envelope") from None
        if not hmac.compare_digest(signature.lower(), expected):
            raise PayOSError("invalid_signature")
        return data

    def _request(self, method, url, body=None):
        try:
            response = requests.request(method, url, headers=self.headers, json=body,
                                        timeout=(3, 8), allow_redirects=False)
            if method == "GET" and response.status_code == 404:
                raise LinkNotFound("not_found")
            if response.status_code != 200:
                raise PayOSError("provider_http_error")
            envelope = response.json()
        except (requests.RequestException, ValueError):
            raise PayOSError("provider_unavailable") from None
        if not isinstance(envelope, dict) or envelope.get("code") != "00":
            raise PayOSError("provider_rejected")
        return self.verify(envelope)

    def create(self, order, amount):
        body = {"orderCode": order, "amount": amount, "description": "WMS",
                "returnUrl": self.return_url, "cancelUrl": self.cancel_url}
        body["signature"] = _signature(body, self.key)
        data = self._request("POST", API, body)
        if (data.get("currency") != "VND" or data.get("status") != "PENDING"
                or not data.get("checkoutUrl")):
            raise PayOSError("invalid_create")
        return data

    def lookup(self, order):
        return self._request("GET", f"{API}/{order}")
