from __future__ import annotations

from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]

ROLES = ("orchestrator", "rewrite", "analyst", "sanction", "admin_procedure", "synthesizer", "memory")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: SecretStr | None = None
    deepseek_api_key: SecretStr | None = None
    cohere_api_key: SecretStr | None = None
    tavily_api_key: SecretStr | None = None

    llm_default_model: str = "gemini-3.5-flash-lite"
    llm_fallback_models: str = "gemini-3.1-flash-lite,gemini-flash-lite-latest,gemini-2.5-flash-lite,gemini-2.5-flash"
    llm_orchestrator_model: str | None = None
    llm_rewrite_model: str | None = None
    llm_analyst_model: str | None = None
    llm_sanction_model: str | None = None
    llm_admin_procedure_model: str | None = None
    llm_synthesizer_model: str | None = None
    llm_memory_model: str | None = None
    deepseek_base_url: str = "https://api.deepseek.com"
    llm_timeout_seconds: float = 30
    llm_max_retries: int = 2
    agent_max_retries: int = Field(1, ge=0, le=3)

    database_url: str | None = None
    redis_url: str = "redis://127.0.0.1:6379/0"
    qdrant_url: str = "http://127.0.0.1:6333"
    qdrant_collection: str = "traffic_law"

    ai_prewarm: bool = True
    chat_timeout_seconds: float = Field(180, ge=10)
    memory_ttl_seconds: int = Field(86400, ge=60)
    memory_keep_messages: int = Field(6, ge=2, le=20)
    memory_summarize_after: int = Field(12, ge=4, le=50)
    memory_answer_max_chars: int = Field(1500, ge=200)

    embedding_model: str = "huyydangg/DEk21_hcmute_embedding"
    embedding_revision: str = "0d62d9a05011eb5a7eeccab1c57bd20d7b5c931e"
    embedding_device: str = "cpu"

    parent_dict_path: Path = Path("data-ingestion/parent_dict.json")
    rerank_model: str = "rerank-v3.5"
    score_threshold: float = Field(0.4, ge=0, le=1)
    knowledge_top_k: int = Field(5, ge=1, le=20)

    tavily_search_depth: str = "basic"
    tavily_max_results: int = Field(3, ge=1, le=10)
    tavily_include_domains: str = "vbpl.vn,chinhphu.vn,thuvienphapluat.vn,luatvietnam.vn"
    web_content_max_chars: int = 3000
    mcp_retrieval_url: str = "http://127.0.0.1:8100/mcp"
    mcp_rerank_url: str = "http://127.0.0.1:8200/mcp"
    mcp_timeout_seconds: float = 30

    @property
    def parent_dict_file(self) -> Path:
        p = self.parent_dict_path
        return p if p.is_absolute() else ROOT / p

    @property
    def fallback_models(self) -> list[str]:
        return [m.strip() for m in self.llm_fallback_models.split(",") if m.strip()]

    @property
    def include_domains(self) -> list[str]:
        return [d.strip() for d in self.tavily_include_domains.split(",") if d.strip()]

    def model_for(self, role: str) -> str:
        if role not in ROLES:
            raise ValueError(f"Vai trò lạ '{role}'. Hợp lệ: {', '.join(ROLES)}")
        return getattr(self, f"llm_{role}_model") or self.llm_default_model

    @staticmethod
    def secret(value: SecretStr | None) -> str:
        return value.get_secret_value().strip() if value else ""


settings = Settings()


if __name__ == "__main__":
    for name, value in settings.model_dump().items():
        print(f"{name:28} = {value}")
    print("\nModel theo vai trò:", {r: settings.model_for(r) for r in ROLES})
