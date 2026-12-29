"""Provider-agnostic bounded LLM HTTP client with strict timeouts, schema validation & embeddings."""

import json
import logging
import re
from typing import Any, Callable, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from config import Config

from ..core.errors import LLMResponseError, LLMUnavailableError
from ..schemas.llm import CampaignBriefingOutput, LLMStatusResponse

T = TypeVar("T", bound=BaseModel)

logger = logging.getLogger("crowdshield.llm")

_PLACEHOLDERS = ("YOUR_", "CHANGE_ME", "CHANGE-ME", "REPLACE-WITH", "EXAMPLE")
_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE | re.DOTALL)
_SECRET_SCRUB_RE = re.compile(
    r"(?:sk-[A-Za-z0-9_\-]{8,}|AIza[A-Za-z0-9_\-]{10,}|AQ\.[A-Za-z0-9_\-\.]{16,}|gsk_[A-Za-z0-9_\-]{8,}|Bearer\s+[A-Za-z0-9_\-\.=]+)"
)
_PROVIDER_DEFAULT_CHAT_MODELS = {
    "openai": "gpt-4o-mini",
    "gemini": "gemini-3.5-flash-lite",
    "ollama": "llama3.2",
}
_PROVIDER_DEFAULT_EMBEDDING_MODELS = {
    "openai": "text-embedding-3-small",
    "gemini": "gemini-embedding-001",
    "ollama": "nomic-embed-text",
}


def _scrub_secrets(text: str) -> str:
    return _SECRET_SCRUB_RE.sub("[REDACTED]", text or "").strip()


def _extract_upstream_error(resp: httpx.Response) -> tuple[str, str]:
    """Safely extract (code, message) from an HTTP 4xx/5xx JSON body without leaking API keys."""
    err_code = ""
    err_msg = ""
    try:
        body = resp.json()
    except ValueError:
        body = None

    if isinstance(body, dict):
        err_obj = body.get("error")
        if isinstance(err_obj, dict):
            err_code = str(err_obj.get("code") or err_obj.get("type") or err_obj.get("status") or "").strip()
            err_msg = str(err_obj.get("message") or "").strip()
        elif isinstance(err_obj, str):
            err_msg = err_obj.strip()
        else:
            err_code = str(body.get("code") or "").strip()
            err_msg = str(body.get("message") or body.get("detail") or "").strip()

    if not err_msg:
        raw_txt = (getattr(resp, "text", "") or "").strip()
        err_msg = raw_txt[:200] if raw_txt else ""

    return _scrub_secrets(err_code)[:60], _scrub_secrets(err_msg)[:220]


def is_placeholder_api_key(raw: str | None) -> bool:
    val = (raw or "").strip()
    if not val:
        return True
    upper = val.upper()
    return any(marker in upper for marker in _PLACEHOLDERS)


def parse_structured_json(raw_text: str, schema_cls: type[T]) -> T:
    """Strip markdown fences if any, parse JSON, and validate strictly against Pydantic schema."""
    cleaned = _CODE_FENCE_RE.sub("", (raw_text or "").strip()).strip()
    if not cleaned:
        raise LLMResponseError("LLM returned empty structured output.")
    parsed: Any = None
    try:
        parsed = json.loads(cleaned)
    except ValueError as exc:
        first_brace = cleaned.find("{")
        last_brace = cleaned.rfind("}")
        if first_brace != -1 and last_brace > first_brace:
            try:
                parsed = json.loads(cleaned[first_brace : last_brace + 1])
            except ValueError as inner_exc:
                raise LLMResponseError(
                    "LLM returned malformed JSON instead of valid structured output."
                ) from inner_exc
        else:
            raise LLMResponseError(
                "LLM returned malformed JSON instead of valid structured output."
            ) from exc
    if not isinstance(parsed, dict):
        raise LLMResponseError("LLM structured response must be a JSON object.")
    try:
        return schema_cls.model_validate(parsed)
    except ValidationError as exc:
        raise LLMResponseError(
            f"LLM JSON failed structured schema validation: {exc.errors()[0].get('msg', 'invalid')}"
        ) from exc


class BoundedLLMClient:
    """Calls OpenAI-compatible, Ollama, or Gemini APIs with strict token, temperature & timeout limits."""

    def __init__(
        self,
        *,
        provider: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        embedding_model: str | None = None,
        temperature: float | None = None,
        timeout_seconds: float | None = None,
        max_input_tokens: int | None = None,
        max_output_tokens: int | None = None,
        transport: Callable[[str, str, dict, dict, float], dict[str, Any]] | None = None,
    ):
        self.provider = (provider or Config.LLM_PROVIDER or "openai").strip().lower()
        self.api_key = (api_key if api_key is not None else Config.LLM_API_KEY).strip()
        self.base_url = (base_url if base_url is not None else Config.LLM_BASE_URL).strip()
        raw_model = (model if model is not None else Config.LLM_MODEL or "").strip()
        if model is None and (not raw_model or (self.provider != "openai" and raw_model == "gpt-4o-mini")):
            raw_model = _PROVIDER_DEFAULT_CHAT_MODELS.get(self.provider, "gpt-4o-mini")
        self.model = raw_model or _PROVIDER_DEFAULT_CHAT_MODELS.get(self.provider, "gpt-4o-mini")

        raw_emb = (embedding_model if embedding_model is not None else Config.LLM_EMBEDDING_MODEL or "").strip()
        if embedding_model is None and (
            not raw_emb or (self.provider != "openai" and raw_emb == "text-embedding-3-small")
        ):
            raw_emb = _PROVIDER_DEFAULT_EMBEDDING_MODELS.get(self.provider, "text-embedding-3-small")
        self.embedding_model = raw_emb or _PROVIDER_DEFAULT_EMBEDDING_MODELS.get(
            self.provider, "text-embedding-3-small"
        )
        raw_temp = float(temperature if temperature is not None else Config.LLM_TEMPERATURE)
        # Clamp temperature cleanly to keep evidence summaries deterministic and grounded.
        self.temperature = max(0.0, min(0.3, raw_temp))
        self.timeout_seconds = max(1.0, min(60.0, float(timeout_seconds if timeout_seconds is not None else Config.LLM_TIMEOUT_SECONDS)))
        self.max_input_tokens = max(256, int(max_input_tokens if max_input_tokens is not None else Config.LLM_MAX_INPUT_TOKENS))
        self.max_output_tokens = max(64, int(max_output_tokens if max_output_tokens is not None else Config.LLM_MAX_OUTPUT_TOKENS))
        self._transport = transport

    def is_configured(self) -> bool:
        if self.provider == "ollama":
            return bool(self.base_url or "localhost" in self._resolved_openai_base())
        return not is_placeholder_api_key(self.api_key)

    def get_status(self) -> LLMStatusResponse:
        configured = self.is_configured()
        msg = (
            None
            if configured
            else f"LLM provider '{self.provider}' is not configured yet. Set LLM_API_KEY in backend/.env."
        )
        return LLMStatusResponse(
            provider=self.provider,
            model=self.model,
            embedding_model=self.embedding_model,
            configured=configured,
            temperature=self.temperature,
            max_input_tokens=self.max_input_tokens,
            max_output_tokens=self.max_output_tokens,
            timeout_seconds=self.timeout_seconds,
            configuration_message=msg,
        )

    def _resolved_openai_base(self) -> str:
        if self.base_url:
            return self.base_url.rstrip("/")
        if self.provider == "ollama":
            return "http://localhost:11434/v1"
        return "https://api.openai.com/v1"

    def _post_json(self, url: str, headers: dict[str, str], payload: dict[str, Any]) -> dict[str, Any]:
        if self._transport is not None:
            return self._transport("POST", url, headers, payload, self.timeout_seconds)

        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                resp = client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise LLMUnavailableError(
                "LLM provider timed out cleanly without blocking the server.",
                status_code=504,
                code="llm_timeout",
            ) from exc
        except httpx.HTTPError as exc:
            raise LLMUnavailableError(
                "Unable to reach LLM provider right now.",
                status_code=503,
                code="llm_unreachable",
            ) from exc

        if resp.status_code >= 500:
            err_code, _ = _extract_upstream_error(resp)
            logger.warning(
                "llm_upstream_error provider=%s model=%s upstream_status=%s code=%s",
                self.provider,
                self.model,
                resp.status_code,
                err_code or "server_error",
            )
            raise LLMUnavailableError(
                "Upstream LLM service returned a temporary server error.",
                status_code=503,
                code="llm_upstream_error",
            )
        if resp.status_code >= 400:
            err_code, err_msg = _extract_upstream_error(resp)
            logger.warning(
                "llm_upstream_rejected provider=%s model=%s upstream_status=%s code=%s",
                self.provider,
                self.model,
                resp.status_code,
                err_code or "http_error",
            )
            lowered = f"{err_code} {err_msg}".lower()
            if resp.status_code == 429 or "resource_exhausted" in lowered:
                if any(tok in lowered for tok in ("insufficient_quota", "credit_balance_exhausted", "quota", "billing", "credits", "resource_exhausted")):
                    raise LLMUnavailableError(
                        "LLM provider quota or API credits are exhausted. Wait for quota reset, switch provider in backend/.env, or clear LLM_API_KEY to use offline RAG search & deterministic investigations.",
                        status_code=503,
                        code="llm_quota_exceeded",
                    )
                raise LLMUnavailableError(
                    "LLM provider rate-limited this request (HTTP 429). Wait briefly and retry, or use Search Chunks (Offline).",
                    status_code=503,
                    code="llm_rate_limited",
                )
            if (
                resp.status_code in (401, 403)
                or "api_key_invalid" in lowered
                or "api key not valid" in lowered
                or ("invalid" in lowered and "api key" in lowered)
            ):
                raise LLMResponseError(
                    f"LLM provider rejected LLM_API_KEY (HTTP {resp.status_code}). Verify or rotate your key in backend/.env, or clear LLM_API_KEY for offline mode.",
                    status_code=502,
                    code="llm_auth_failed",
                )
            detail = f"{err_code}: {err_msg}" if err_code and err_msg else (err_msg or err_code)
            err_tag = "llm_model_not_found" if (resp.status_code == 404 or "not_found" in lowered) else "llm_bad_request"
            msg = f"LLM provider rejected the request (HTTP {resp.status_code})" + (f" — {detail}" if detail else ".")
            raise LLMResponseError(
                msg,
                status_code=502,
                code=err_tag,
            )
        try:
            return resp.json()
        except ValueError as exc:
            raise LLMResponseError("Upstream LLM did not return valid JSON envelope.") from exc

    def complete_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema_cls: type[T] = CampaignBriefingOutput,  # type: ignore[assignment]
    ) -> T:
        if not self.is_configured():
            raise LLMUnavailableError(self.get_status().configuration_message or "LLM provider is not configured.")

        if self.provider == "gemini":
            base = (self.base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
            headers = {
                "Content-Type": "application/json",
                "x-goog-api-key": self.api_key,
            }
            candidate_models = [self.model]
            if self.model.lower() in (
                "gemini-3.5-flash-lite",
                "gemini-3.1-flash-lite-preview",
                "gemini-3-flash-preview",
                "gemini-2.5-flash",
            ):
                candidate_models.append("gemini-flash-lite-latest")
            elif self.model.lower() == "gemini-flash-lite-latest":
                candidate_models.append("gemini-3.1-flash-lite-preview")

            data: dict[str, Any] | None = None
            last_exc: Exception | None = None
            for idx, target_model in enumerate(candidate_models):
                url = f"{base}/models/{target_model}:generateContent"
                generation_config: dict[str, Any] = {
                    "temperature": self.temperature,
                    "maxOutputTokens": self.max_output_tokens,
                    "responseMimeType": "application/json",
                }
                if target_model.lower().startswith("gemini-2.5"):
                    generation_config["thinkingConfig"] = {"thinkingBudget": 0}
                payload: dict[str, Any] = {
                    "systemInstruction": {"parts": [{"text": system_prompt}]},
                    "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                    "generationConfig": generation_config,
                }
                try:
                    data = self._post_json(url, headers, payload)
                    break
                except LLMUnavailableError as exc:
                    last_exc = exc
                    if exc.code == "llm_upstream_error" and idx + 1 < len(candidate_models):
                        continue
                    raise
                except LLMResponseError as exc:
                    last_exc = exc
                    if exc.code == "llm_bad_request" and "thinking" in exc.message.lower() and "thinkingConfig" in generation_config:
                        fallback_cfg = {k: v for k, v in generation_config.items() if k != "thinkingConfig"}
                        data = self._post_json(url, headers, {**payload, "generationConfig": fallback_cfg})
                        break
                    if exc.code == "llm_model_not_found" and idx + 1 < len(candidate_models):
                        continue
                    raise
            if data is None and last_exc is not None:
                raise last_exc
            try:
                raw_text = data["candidates"][0]["content"]["parts"][0]["text"]  # type: ignore[index]
            except (KeyError, IndexError, TypeError) as exc:
                raise LLMResponseError("Gemini response missing text candidate.") from exc
            return parse_structured_json(raw_text, schema_cls)

        # OpenAI / Groq / Ollama compatible /chat/completions
        base = self._resolved_openai_base()
        url = f"{base}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload: dict[str, Any] = {
            "model": self.model,
            "temperature": self.temperature,
            "max_tokens": self.max_output_tokens,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
            data = self._post_json(url, headers, payload)
        except LLMResponseError as exc:
            # Some local Ollama / OpenAI-compatible servers reject response_format on HTTP 400; retry once without it.
            if exc.code == "llm_bad_request" and ("response_format" in exc.message.lower() or "json_object" in exc.message.lower()):
                fallback_payload = {k: v for k, v in payload.items() if k != "response_format"}
                data = self._post_json(url, headers, fallback_payload)
            else:
                raise
        try:
            raw_text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMResponseError("Chat completion response missing message content.") from exc
        return parse_structured_json(raw_text, schema_cls)

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if not self.is_configured():
            raise LLMUnavailableError(self.get_status().configuration_message or "LLM provider is not configured.")

        if self.provider == "gemini":
            base = (self.base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
            vectors: list[list[float]] = []
            headers = {
                "Content-Type": "application/json",
                "x-goog-api-key": self.api_key,
            }
            for text in texts:
                url = f"{base}/models/{self.embedding_model}:embedContent"
                payload = {
                    "model": f"models/{self.embedding_model}",
                    "content": {"parts": [{"text": text}]},
                    "outputDimensionality": int(Config.VECTOR_EMBEDDING_DIM),
                }
                data = self._post_json(url, headers, payload)
                try:
                    vec = [float(v) for v in data["embedding"]["values"]]
                except (KeyError, TypeError, ValueError) as exc:
                    raise LLMResponseError("Gemini embedding response missing vector values.") from exc
                vectors.append(vec)
            return vectors

        base = self._resolved_openai_base()
        url = f"{base}/embeddings"
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = {
            "model": self.embedding_model,
            "input": texts,
            "dimensions": int(Config.VECTOR_EMBEDDING_DIM),
        }
        data = self._post_json(url, headers, payload)
        try:
            items = sorted(data["data"], key=lambda item: int(item.get("index", 0)))
            return [[float(v) for v in item["embedding"]] for item in items]
        except (KeyError, TypeError, ValueError) as exc:
            raise LLMResponseError("Embedding response missing vector data.") from exc
