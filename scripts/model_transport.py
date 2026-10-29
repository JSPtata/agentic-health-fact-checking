"""OpenRouter transport for the health-claim workflow."""

import io
import json
import os
import urllib.error
import urllib.request


ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
MAX_RESPONSE = 2_000_000


def backend():
    value = os.environ.get("HEALTH_MODEL_BACKEND", "ollama")
    if value not in ("ollama", "openrouter"):
        raise ValueError("Unsupported HEALTH_MODEL_BACKEND")
    return value


def validate_model(model):
    if (
        not isinstance(model, str)
        or "/" not in model
        or not model.endswith(":free")
    ):
        raise ValueError(
            "Select an explicit OpenRouter model ID ending in :free. "
            "Paid models and automatic routing are disabled."
        )
    return model


def model_identity(model):
    validate_model(model)
    return "openrouter:remote-unpinned:" + model


def generate(payload, timeout=180):
    model = validate_model(payload["model"])
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()

    if not key:
        raise OSError("OPENROUTER_API_KEY is not set")

    options = payload.get("options", {})

    body = {
        "model": model,
        "messages": payload["messages"],
        "stream": False,
        "temperature": options.get("temperature", 0),
        "max_tokens": options.get("num_predict", 2048),
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "health_assessment",
                "strict": True,
                "schema": payload["format"],
            },
        },
        "provider": {
            "allow_fallbacks": False,
            "require_parameters": True,
        },
    }

    request = urllib.request.Request(
        ENDPOINT,
        data=json.dumps(body).encode(),
        headers={
            "Authorization": "Bearer " + key,
            "Content-Type": "application/json",
        },
    )

    try:
        with urllib.request.urlopen(
            request, timeout=timeout
        ) as response:
            raw = response.read(MAX_RESPONSE + 1)

    except urllib.error.HTTPError as error:
        raise OSError(
            f"OpenRouter HTTP {error.code}. "
            "Check model access, structured-output support, "
            "quota or service availability. No automatic fallback."
        ) from None

    except (urllib.error.URLError, TimeoutError):
        raise OSError(
            "OpenRouter connection failed or timed out."
        ) from None

    if len(raw) > MAX_RESPONSE:
        raise ValueError("Oversized OpenRouter response")

    value = json.loads(raw)

    if value.get("error"):
        raise OSError(
            "OpenRouter returned a provider error; "
            "no verdict generated."
        )

    choices = value.get("choices")
    if not isinstance(choices, list) or len(choices) != 1:
        raise ValueError("Expected one response choice")

    choice = choices[0]
    content = choice.get("message", {}).get("content")

    if not isinstance(content, str):
        raise ValueError("Response has no text content")

    usage = value.get("usage") or {}
    cost = usage.get("cost")

    if cost is not None and (
        not isinstance(cost, (int, float)) or cost != 0
    ):
        raise OSError(
            "Nonzero or invalid cost reported. "
            "Stopped; check account usage before continuing."
        )

    return {
        "message": {"content": content},
        "done": True,
        "done_reason": choice.get("finish_reason"),
        "prompt_eval_count": usage.get("prompt_tokens"),
        "eval_count": usage.get("completion_tokens"),
        "transport": {
            "backend": "openrouter",
            "requested_model": model,
            "returned_model": value.get("model"),
            "provider": value.get("provider"),
            "request_id": value.get("id"),
            "usage": usage,
            "weights_pinned": False,
        },
    }


def open_chat(payload, timeout=180):
    if backend() == "openrouter":
        return io.BytesIO(
            json.dumps(generate(payload, timeout)).encode()
        )

    request = urllib.request.Request(
        "http://127.0.0.1:11434/api/chat",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    return urllib.request.urlopen(request, timeout=timeout)


def planner_post(url, *, json, timeout):
    if backend() == "ollama":
        import requests

        return requests.post(url, json=json, timeout=timeout)

    result = generate(
        json,
        timeout=timeout[-1]
        if isinstance(timeout, tuple)
        else timeout,
    )

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return result

    return Response()


def list_free_models():
    request = urllib.request.Request(
        "https://openrouter.ai/api/v1/models",
        headers={"Accept": "application/json"},
    )

    with urllib.request.urlopen(
        request, timeout=30
    ) as response:
        raw = response.read(8_000_001)

    if len(raw) > 8_000_000:
        raise ValueError("Oversized model catalog")

    found = []

    for item in json.loads(raw).get("data", []):
        model = item.get("id", "")
        pricing = item.get("pricing") or {}

        try:
            free = (
                float(pricing["prompt"]) == 0
                and float(pricing["completion"]) == 0
            )
        except (KeyError, TypeError, ValueError):
            continue

        supported = item.get("supported_parameters") or []

        if (
            model.endswith(":free")
            and free
            and (
                "response_format" in supported
                or "structured_outputs" in supported
            )
        ):
            found.append(model)

    return sorted(found)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="List advertised free structured-output models."
    )
    parser.add_argument(
        "--list-free-models",
        action="store_true",
        required=True,
    )
    parser.parse_args()

    try:
        models = list_free_models()
        print(
            "\n".join(models)
            if models
            else "No matching free models advertised."
        )
    except (OSError, ValueError, KeyError):
        parser.exit(
            2,
            "Catalog unavailable. Check your connection "
            "and the OpenRouter model page.\n",
        )