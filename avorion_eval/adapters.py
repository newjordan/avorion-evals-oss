"""One isolated decision per request. No retries or output repair."""
from __future__ import annotations

import base64
import http.client
import json
import os
import shlex
import subprocess
import urllib.error
import urllib.parse
import urllib.request

MAX_REPLY = 1_048_576


class AgentError(Exception):
    """No usable provider response. Messages are safe to include in reports."""


def _unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("duplicate object field")
    return result


def strict_json(raw):
    """Avoid ambiguous answers, nonfinite numbers and invalid UTF-8."""
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    value = json.loads(raw, object_pairs_hook=_unique)
    json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
    return value


def encode(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def command_agent(command, timeout):
    args = shlex.split(command)
    if not args:
        raise ValueError("provide a command")
    env = os.environ.copy()
    env.pop("AVORION_EVAL_API_KEY", None)

    def call(case):
        try:
            response = subprocess.run(args, input=encode(case) + b"\n", env=env,
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                      timeout=timeout, check=False)
        except subprocess.TimeoutExpired:
            raise AgentError("agent timed out") from None
        except OSError:
            raise AgentError("could not start agent") from None
        if response.returncode:
            raise AgentError(f"agent exited with code {response.returncode}")
        if len(response.stdout) > MAX_REPLY:
            raise AgentError("agent response exceeded 1 MiB")
        return response.stdout

    return call


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def chat_client(base_url, model, timeout, max_tokens):
    """Chat Completions transport. The caller explicitly selects the endpoint."""
    parsed = urllib.parse.urlsplit(base_url)
    if (parsed.scheme not in ("http", "https") or not parsed.hostname
            or parsed.username is not None or parsed.query or parsed.fragment):
        raise ValueError("supply an HTTP(S) API base without credentials, query or fragment")
    if parsed.scheme == "http" and parsed.hostname not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("use HTTPS for remote endpoints or forward the port to localhost")
    if not model or not model.strip():
        raise ValueError("a model name is required")
    headers = {"Content-Type": "application/json"}
    key = os.environ.get("AVORION_EVAL_API_KEY")
    if key:
        headers["Authorization"] = "Bearer " + key
    opener = urllib.request.build_opener(_NoRedirect())

    def call(prompt, payload, png=None):
        content = encode(payload).decode()
        if png is not None:
            uri = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
            content = [{"type": "text", "text": content},
                       {"type": "image_url", "image_url": {"url": uri}}]
        data = {"model": model, "temperature": 0, "max_tokens": max_tokens,
                "messages": [{"role": "system", "content": prompt},
                             {"role": "user", "content": content}]}
        request = urllib.request.Request(base_url.rstrip("/") + "/chat/completions",
                                         data=encode(data), headers=headers)
        try:
            with opener.open(request, timeout=timeout) as response:
                raw = response.read(MAX_REPLY + 1)
        except urllib.error.HTTPError as exc:
            raise AgentError(f"HTTP {exc.code}") from None
        except (OSError, ValueError, http.client.HTTPException):
            raise AgentError("provider unavailable or timed out") from None
        if len(raw) > MAX_REPLY:
            raise AgentError("provider response exceeded 1 MiB")
        try:
            choice = strict_json(raw)["choices"][0]
            answer = choice["message"]["content"]
            if not isinstance(answer, str):
                raise ValueError()
        except (ValueError, KeyError, IndexError, TypeError, RecursionError):
            raise AgentError("invalid Chat Completions envelope") from None
        if choice.get("finish_reason") == "length":
            raise AgentError("provider truncated the answer")
        return answer

    return call
