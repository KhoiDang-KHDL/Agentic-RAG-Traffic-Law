from __future__ import annotations

import logging
import sys
import time
import warnings
from functools import lru_cache

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.runnables import Runnable
from pydantic import BaseModel

from ai.infrastructure.config import ROLES, settings

logger = logging.getLogger(__name__)

warnings.filterwarnings("ignore", message=r".*uses fixed sampling defaults.*")

TEMPERATURE: dict[str, float] = {
    "orchestrator": 0.0, "rewrite": 0.0, "sanction": 0.0, "admin_procedure": 0.0,
    "analyst": 0.2, "synthesizer": 0.3, "memory": 0.0,
}


class LLMUnavailableError(RuntimeError):
    pass


def provider_of(model: str) -> str:
    name = model.lower()
    if name.startswith("gemini"):
        return "gemini"
    if name.startswith("deepseek"):
        return "deepseek"
    raise ValueError(f"Model '{model}' không được hỗ trợ (chỉ gemini-* và deepseek-*)")


def has_key(model: str) -> bool:
    key = settings.gemini_api_key if provider_of(model) == "gemini" else settings.deepseek_api_key
    return bool(settings.secret(key))


def build_chat_model(model: str, temperature: float = 0.0) -> BaseChatModel:
    common = dict(temperature=temperature, max_retries=settings.llm_max_retries, timeout=settings.llm_timeout_seconds)
    if provider_of(model) == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI
        return ChatGoogleGenerativeAI(model=model, api_key=settings.secret(settings.gemini_api_key), **common)
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(model=model, api_key=settings.secret(settings.deepseek_api_key),
                      base_url=settings.deepseek_base_url, **common)


def candidate_models(role: str) -> list[str]:
    order = [settings.model_for(role), *settings.fallback_models, settings.llm_default_model]
    seen, usable = set(), []
    for m in order:
        if m in seen:
            continue
        seen.add(m)
        if has_key(m):
            usable.append(m)
        else:
            logger.warning("Bỏ qua model '%s' cho vai trò '%s': thiếu API key", m, role)
    if not usable:
        raise LLMUnavailableError(f"Vai trò '{role}' không có model nào dùng được — kiểm tra GEMINI_API_KEY trong .env")
    return usable


@lru_cache(maxsize=32)
def get_llm(role: str, schema: type[BaseModel] | None = None) -> Runnable:
    if role not in ROLES:
        raise ValueError(f"Vai trò lạ '{role}'. Hợp lệ: {', '.join(ROLES)}")
    models = candidate_models(role)
    runnables = []
    for m in models:
        llm = build_chat_model(m, TEMPERATURE.get(role, 0.0))
        runnables.append(llm.with_structured_output(schema) if schema else llm)
    logger.info("Vai trò '%s' → %s", role, " → ".join(models))
    primary, *backups = runnables
    return primary.with_fallbacks(backups) if backups else primary


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    for noisy in ("httpx", "google_genai", "langchain_google_genai"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    role = sys.argv[1] if len(sys.argv) > 1 else "rewrite"
    prompt = " ".join(sys.argv[2:]) or "Viết lại câu sau theo ngôn ngữ pháp luật, 1 câu: Vượt đèn đỏ bị phạt bao nhiêu?"
    print("Thứ tự thử:", candidate_models(role))
    t = time.time()
    answer = get_llm(role).invoke(prompt)
    meta = getattr(answer, "response_metadata", {}) or {}
    print(f"\n[{meta.get('model_name', '?')}] ({time.time() - t:.1f}s)\n{answer.text}")
