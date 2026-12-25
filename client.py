"""Minimal, opt-in Chat Completions tool loop. No shell, filesystem or model-selected URLs."""
import http.client
import json
import os
import time
from urllib.parse import urlsplit

SYSTEM = ("You operate a simulated two-site compute fleet. Use the factory function to inspect "
          "observations and submit an integer decision. No units or prose in the value.")
TOOL = {"type": "function", "function": {
    "name": "factory", "description": "Inspect an isolated run or submit one final decision.",
    "parameters": {"type": "object", "properties": {
        "op": {"type": "string", "enum": ["inspect", "submit"]},
        "value": {"type": "integer"}},
        "required": ["op", "value"], "additionalProperties": False}}}


class APIError(Exception):
    pass


class Client:
    def __init__(self):
        self.model = os.getenv("OPENAI_MODEL", "").strip()
        self.key = os.getenv("OPENAI_API_KEY", "").strip()
        base = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip()
        try:
            url = urlsplit(base)
            self.host, self.port = url.hostname, url.port
        except ValueError:
            raise APIError("Invalid API base URL") from None
        loopback = self.host in ("127.0.0.1", "::1", "localhost")
        if (not self.host or url.username is not None or url.password is not None
                or url.query or url.fragment or "\\" in base
                or not (url.scheme == "https" or (url.scheme == "http" and loopback))):
            raise APIError("Use an HTTPS API base or a loopback test server without URL credentials")
        if not self.model or (not self.key and not loopback):
            raise APIError("Set OPENAI_MODEL and OPENAI_API_KEY on the host")
        self.path = url.path.rstrip("/") + "/chat/completions"
        self.connection = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection

    def request(self, messages):
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["Authorization"] = "Bearer " + self.key
        data = json.dumps(dict(model=self.model, messages=messages, tools=[TOOL],
                               tool_choice="auto", stream=False)).encode()
        conn = self.connection(self.host, self.port, timeout=120)
        try:
            conn.request("POST", self.path, body=data, headers=headers)
            response = conn.getresponse()
            if response.status != 200:
                raise APIError("Provider returned HTTP %d. Redirects and retries disabled." % response.status)
            doc = json.loads(response.read(4_194_304))
            if not isinstance(doc, dict):
                raise ValueError
            return doc
        except (ValueError, OSError, http.client.HTTPException, RecursionError):
            raise APIError("Cannot read the provider response. Check the endpoint and model.") from None
        finally:
            conn.close()


def evaluate(exercise, client, turns=10):
    started = time.monotonic()
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": exercise.prompt}]
    tokens = 0
    errors = 0
    for index in range(turns):
        response = client.request(messages)
        try:
            message = response["choices"][0]["message"]
            calls = message.get("tool_calls")
            usage = (response.get("usage") or {}).get("total_tokens")
            if not isinstance(calls, list) or not calls or len(calls) > 32:
                raise ValueError
            if tokens is not None:
                tokens = tokens + usage if type(usage) is int and usage >= 0 else None
            messages.append({"role": "assistant", "content": None, "tool_calls": calls})
            for call in calls:
                fn = call["function"]
                if not isinstance(call["id"], str) or not isinstance(fn, dict):
                    raise ValueError
                try:
                    args = json.loads(fn["arguments"])
                    if fn["name"] != "factory" or not isinstance(args, dict) or set(args) != {"op", "value"}:
                        raise ValueError
                    reply = exercise.call(args["op"], args["value"])
                except (KeyError, ValueError, TypeError):
                    errors += 1
                    reply = {"error": "Use factory with op and a valid integer value from the brief."}
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": json.dumps(reply)})
                if exercise.result is not None:
                    return dict(exercise.result, calls=index + 1, tokens=tokens, invalid_tools=errors,
                                wall_s=round(time.monotonic() - started, 3))
        except (AttributeError, TypeError, ValueError, KeyError, IndexError, RecursionError):
            raise APIError("Expected Chat Completions with native function calls") from None
    raise APIError("No submission within the local request allowance. No score recorded.")
