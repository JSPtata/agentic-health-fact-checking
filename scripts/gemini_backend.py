"""Gemini adapter. Existing callers retain validation and attempt budgets."""
import io
import json
import os
import urllib.request


def enabled():
    return os.environ.get("HEALTH_MODEL_BACKEND") == "gemini"


def identity(model):
    return "gemini:remote-unpinned:" + model


def generate(payload, timeout=180):
    from google import genai
    from google.genai import types

    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise OSError("GEMINI_API_KEY is not set")

    options = payload.get("options", {})
    contents = "\n\n".join(
        "[" + message.get("role", "user") + "]\n" + message["content"]
        for message in payload["messages"]
    )

    try:
        with genai.Client(
            api_key=key,
            http_options=types.HttpOptions(
                timeout=int(timeout * 1000),
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        ) as client:
            response = client.models.generate_content(
                model=payload["model"],
                contents=contents,
                config=types.GenerateContentConfig(
                    temperature=options.get("temperature", 0),
                    max_output_tokens=options.get("num_predict", 2048),
                    response_mime_type="application/json",
                    response_json_schema=payload["format"],
                ),
            )
    except Exception as error:
        code = getattr(error, "code", None)
        if not isinstance(code, (int, str)):
            code = type(error).__name__
        safe_code = str(code).replace(key, "[REDACTED]")
        raise OSError(
            "Gemini request failed (" + safe_code + "); "
            "check quota, model access or service status. "
            "Saved attempt retained."
        ) from None

    candidates = response.candidates or []
    if len(candidates) != 1:
        raise ValueError("Gemini returned no unique response candidate")

    reason = candidates[0].finish_reason
    finish = getattr(reason, "name", None) or str(reason).split(".")[-1]
    usage = response.usage_metadata
    content = response.text

    if not isinstance(content, str) or not content.strip():
        raise ValueError("Gemini returned no text")

    return {
        "message": {"content": content},
        "done": True,
        "done_reason": (
            "stop" if finish == "STOP"
            else "length" if finish == "MAX_TOKENS"
            else finish.lower()
        ),
        "prompt_eval_count": getattr(usage, "prompt_token_count", None),
        "eval_count": getattr(usage, "candidates_token_count", None),
        "transport": {
            "backend": "gemini",
            "requested_model": payload["model"],
            "returned_model": getattr(response, "model_version", None),
            "finish_reason": finish,
            "weights_pinned": False,
        },
    }


def open_chat(payload, timeout=180):
    if enabled():
        return io.BytesIO(json.dumps(generate(payload, timeout)).encode())

    request = urllib.request.Request(
        "http://127.0.0.1:11434/api/chat",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    return urllib.request.urlopen(request, timeout=timeout)


def planner_post(url, *, json, timeout):
    if not enabled():
        import requests
        return requests.post(url, json=json, timeout=timeout)

    result = generate(
        json,
        timeout=timeout[-1] if isinstance(timeout, tuple) else timeout,
    )

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return result

    return Response()
