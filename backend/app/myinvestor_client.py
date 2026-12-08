# Adapted from finanze (https://github.com/finanze/finanze),
# finanze/infrastructure/client/entity/financial/myinvestor/v2/myinvestor_client.py,
# licensed under the GNU Affero General Public License v3.0. This file is distributed
# under the same license. Changes: synchronous `requests`, read-only funds subset, no reCAPTCHA,
# no keychain, no caching.
"""Read-only client for MyInvestor's private web-app API (no public API exists): fund holdings and orders.

Talks only to api.myinvestor.es. Credentials are sent once to log in and never
kept: the caller holds the access token for the duration of one sync.
"""

import uuid
from datetime import date

import requests

BASE_URL = "https://api.myinvestor.es"
TIMEOUT = 30
GET_DATE_FORMAT = "%Y%m%d"


class MyInvestorError(Exception):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class LoginResult:
    """status: "ok" (token set), "code" (OTP pending: pass process_id + code back),
    "invalid_credentials", "invalid_code", "captcha" (MyInvestor wants reCAPTCHA), "error"."""

    def __init__(self, status: str, process_id: str | None = None, message: str = ""):
        self.status = status
        self.process_id = process_id
        self.message = message


class MyInvestorClient:
    def __init__(self, device_id: str | None = None, session: requests.Session | None = None):
        self.device_id = device_id or str(uuid.uuid4())
        self._http = session or requests.Session()
        self._token: str | None = None

    def _headers(self) -> dict:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Referer": BASE_URL,
            "Origin": BASE_URL,
            "User-Agent": (
                "Mozilla/5.0 (Linux; Android 11; moto g(20)) AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/95.0.4638.74 Mobile Safari/537.36"
            ),
            "x-myinvestor-app": "version=3.135.1,platform=web",
            "x-device-id": self.device_id,
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    def _post(self, path: str, body: dict | None) -> requests.Response:
        return self._http.post(BASE_URL + path, json=body, headers=self._headers(), timeout=TIMEOUT)

    def _get(self, path: str):
        resp = self._http.get(BASE_URL + path, headers=self._headers(), timeout=TIMEOUT)
        if not resp.ok:
            # only the error envelope's code/message, never the rest of the body: it can carry personal data
            try:
                status = resp.json().get("status") or {}
                detail = " ".join(str(status.get(k, "")) for k in ("code", "message")).strip()
            except (ValueError, AttributeError):
                detail = ""
            raise MyInvestorError(f"GET {path.split('?')[0]} -> {resp.status_code} {detail}".strip(), resp.status_code)
        return resp.json()["payload"]["data"]

    # ---- login ----

    def login(self, username: str, password: str, process_id: str | None = None, code: str | None = None) -> LoginResult:
        creds = {"customerId": username, "password": password}
        if process_id and code:
            return self._complete_otp(creds, process_id, code)
        return self._request_token(creds)

    def _request_token(self, creds: dict) -> LoginResult:
        resp = self._post("/login/api/v2/auth/token", creds)
        if resp.status_code == 202:
            return self._start_otp(resp.json())
        return self._token_result(resp, invalid="invalid_credentials")

    def _token_result(self, resp: requests.Response, invalid: str) -> LoginResult:
        if resp.ok:
            try:
                self._token = resp.json()["payload"]["data"]["accessToken"]
            except (KeyError, TypeError, ValueError):
                return LoginResult("error", message="Respuesta de login sin token")
            return LoginResult("ok")
        if resp.status_code == 400:
            return LoginResult(invalid)
        if resp.status_code == 403:
            status = (resp.json() or {}).get("status", {})
            if status.get("code") == "SECURITY_001":
                return LoginResult("captcha", message=status.get("message", ""))
            return LoginResult("error", message=status.get("message", ""))
        return LoginResult("error", message=f"Código inesperado {resp.status_code}")

    def _start_otp(self, body: dict) -> LoginResult:
        data = (body.get("payload") or {}).get("data") or {}
        otp_id, signature_request_id = data.get("otpId"), data.get("signatureRequestId")
        if otp_id and signature_request_id:
            return LoginResult("code", process_id=f"{otp_id}|{signature_request_id}")
        methods = [m for g in data.get("pendingSignatureMethods") or [] for m in (g if isinstance(g, list) else [g])]
        if signature_request_id and "OTP_SMS" in methods:
            resp = self._post(f"/signature/api/v3/public/signature/{signature_request_id}?method=OTP_SMS", None)
            if resp.ok:
                signature_id = resp.json()["payload"]["data"]["signatureId"]
                return LoginResult("code", process_id=f"{signature_request_id}|{signature_id}")
        return LoginResult("error", message="MyInvestor pidió un segundo factor no soportado")

    def _complete_otp(self, creds: dict, process_id: str, code: str) -> LoginResult:
        left, _, right = process_id.partition("|")
        if len(code) != 6 or not left or not right:
            return LoginResult("invalid_code")
        if _is_uuid(left):
            # SMS signature flow: validate the signature, then ask for the token again
            resp = self._post(f"/signature/api/v3/public/signature/{left}/validate/{right}", {"code": code})
            if not resp.ok or resp.json()["payload"]["data"].get("status") != "COMPLETE":
                return LoginResult("invalid_code")
            resp = self._post("/login/api/v2/auth/token", creds)
            if resp.status_code == 202:
                return LoginResult("error", message="MyInvestor sigue pidiendo firma tras el SMS")
            return self._token_result(resp, invalid="invalid_credentials")
        resp = self._post("/login/api/v2/auth/token", {**creds, "otpId": left, "signatureRequestId": right, "code": code})
        return self._token_result(resp, invalid="invalid_code")

    # ---- data (read-only) ----

    def security_accounts(self) -> list[dict]:
        return self._get("/cperf-server/api/v2/securities-accounts/self-basic")

    def security_account_details(self, securities_account_id: str) -> dict:
        return self._get(f"/cperf-server/api/v2/securities-accounts/{securities_account_id}")

    def fund_orders(self, securities_account_id: str, from_date: date, to_date: date) -> list[dict]:
        return self._get(
            f"/cperf-server/api/v2/securities-accounts/{securities_account_id}/orders"
            f"?dateFrom={from_date.strftime(GET_DATE_FORMAT)}&dateTo={to_date.strftime(GET_DATE_FORMAT)}"
        )

    def fund_order_details(self, securities_account_id: str, order_id: str) -> dict:
        return self._get(f"/cperf-server/api/v2/securities-accounts/{securities_account_id}/orders/{order_id}")


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False
