"""Temporary, read-only ALT-CAM integration readiness probe. No real customer data."""
import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(url, *, headers=None, body=None):
    try:
        opener = build_opener(NoRedirects())
        with opener.open(Request(url, headers=headers or {}, data=body), timeout=18) as response:
            return json.loads(response.read(1_000_001)), "OK"
    except HTTPError as exc:
        return {}, "HTTP_" + str(exc.code)
    except Exception:
        return {}, "REQUEST_FAILED"


def telegram(token):
    if not re.fullmatch(r"[0-9]{6,16}:[A-Za-z0-9_-]{30,65}", token):
        return "BAD_FORMAT"
    base = "https://api.telegram.org/bot" + token + "/"
    me, status = fetch(base + "getMe")
    if status != "OK":
        return status
    if not me.get("ok") or me.get("result", {}).get("username", "").lower() != "altcam_qa_oficeitbot":
        return "NOT_THE_QA_BOT"
    data, status = fetch(base + "getWebhookInfo")
    if status != "OK":
        return status
    if not data.get("ok"):
        return "WEBHOOK_CHECK_FAILED"
    return "QA_BOT_WEBHOOK_ALREADY_SET" if data.get("result", {}).get("url") else "QA_BOT_OK_NO_WEBHOOK"


def gemini(key):
    if not re.fullmatch(r"[A-Za-z0-9._-]{20,250}", key):
        return "BAD_FORMAT"
    root = "https://generativelanguage.googleapis.com/v1beta/"
    safe = {"x-goog-api-key": key}
    data, status = fetch(root + "models?pageSize=100", headers=safe)
    if status != "OK":
        return status
    configured = "models/gemini-3.5-flash-lite"
    if not any(m.get("name") == configured and "generateContent" in m.get("supportedGenerationMethods", []) for m in data.get("models", [])):
        return "KEY_OK_CONFIGURED_MODEL_NOT_LISTED"
    safe["Content-Type"] = "application/json"
    body = json.dumps({"contents": [{"parts": [{"text": "Reply with the single word OK."}]}], "generationConfig": {"maxOutputTokens": 32}}).encode()
    data, status = fetch(root + configured + ":generateContent", headers=safe, body=body)
    if status != "OK":
        return "MODEL_" + status
    text = [p.get("text") for c in data.get("candidates", []) for p in c.get("content", {}).get("parts", []) if not p.get("thought")]
    return "GENERATION_OK" if any(text) else "NO_TEXT_FROM_MODEL"


def probe():
    try:
        if os.getenv("ALT_CAM_QA_ONLY") != "1":
            print("QA_PROBE separate group not connected", flush=True)
            return
        print("QA_PROBE telegram=" + telegram(os.getenv("QA_TELEGRAM_TOKEN", "")), flush=True)
        print("QA_PROBE gemini=" + gemini(os.getenv("QA_GEMINI_API_KEY", "")), flush=True)
    except Exception:
        print("QA_PROBE failed safely", flush=True)


class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/health":
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"ok\n")

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    threading.Thread(target=probe, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", int(os.getenv("PORT", "10000"))), Health).serve_forever()
