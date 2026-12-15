from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

CLAUDE_DEFAULT_MODEL = "claude-opus-5-5"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", populate_by_name=True,
                                      protected_namespaces=())

    app_env: str = "local"
    auth_mode: str = "local_demo"
    database_admin_url: SecretStr
    database_url: SecretStr
    analytics_database_url: SecretStr
    app_db_password: SecretStr
    reader_db_password: SecretStr
    # "anthropic" calls Claude through the Anthropic SDK with ANTHROPIC_API_KEY.
    # "openai" calls any OpenAI-compatible endpoint (an Azure deployment, the local gateway).
    model_provider: Literal["openai", "anthropic"] = "openai"
    anthropic_api_key: SecretStr = Field(SecretStr(""), validation_alias="ANTHROPIC_API_KEY")
    # How hard Claude thinks before answering. Claude Opus 5.5 defaults to medium.
    model_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    # Any OpenAI-compatible endpoint: an Azure deployment, or the local model gateway.
    model_base_url: str = Field("", validation_alias=AliasChoices("MODEL_BASE_URL", "AZURE_OPENAI_BASE_URL"))
    model_api_key: SecretStr = Field(SecretStr(""), validation_alias=AliasChoices("MODEL_API_KEY", "AZURE_OPENAI_API_KEY"))
    model_chat: str = Field("", validation_alias=AliasChoices("MODEL_CHAT", "AZURE_CHAT_DEPLOYMENT"))
    model_use_responses_api: bool = True
    model_embedding_base_url: str = Field("", validation_alias=AliasChoices("MODEL_EMBEDDING_BASE_URL", "AZURE_EMBEDDING_BASE_URL"))
    model_embedding_api_key: SecretStr = Field(SecretStr(""), validation_alias=AliasChoices("MODEL_EMBEDDING_API_KEY", "AZURE_EMBEDDING_API_KEY"))
    model_embedding: str = Field("", validation_alias=AliasChoices("MODEL_EMBEDDING", "AZURE_EMBEDDING_DEPLOYMENT"))
    # An Azure OpenAI resource for embeddings: the endpoint as the portal shows it
    # (https://<resource>.openai.azure.com/) and its key. Used when MODEL_EMBEDDING_BASE_URL
    # is blank; MODEL_EMBEDDING names the deployment, such as text-embedding-3-large.
    azure_openai_endpoint: str = Field("", validation_alias="AZURE_OPENAI_ENDPOINT")
    azure_openai_api_key: SecretStr = Field(SecretStr(""), validation_alias="AZURE_OPENAI_API_KEY")
    # The embedding model's vector size. Some models also want an instruction before a
    # search query or a document (mxbai-embed-large, nomic-embed-text). A local server such
    # as Ollama needs no key.
    embedding_dimensions: int = Field(3072, ge=1, le=16000)
    model_embedding_query_prefix: str = ""
    model_embedding_document_prefix: str = ""
    input_dir: Path = Path("data/input")
    export_dir: Path = Path("storage/exports")
    context_registry: Path = Path("context/registry.yaml")
    app_timezone: str = "Asia/Dubai"
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5180",
        "http://127.0.0.1:5180",
    ]
    sql_timeout_ms: int = 10000
    max_query_rows: int = 1000
    model_timeout_seconds: int = 60
    max_concurrent_jobs: int = 2
    # Fernet key that encrypts connection passwords and API keys in the integration portal.
    # setup_local.py generates one; without it the portal refuses to store a secret.
    integration_secret_key: SecretStr = Field(SecretStr(""), validation_alias="INTEGRATION_SECRET_KEY")

    @field_validator("model_base_url", "model_embedding_base_url", mode="before")
    @classmethod
    def sdk_base_url(cls, value):
        """Accept a copied v1 operation URL; SDK clients append their own operation."""
        if not value:
            return ""
        url = urlsplit(str(value).strip())
        path = url.path.rstrip("/")
        for operation in ("/responses", "/embeddings"):
            if path.endswith("/openai/v1" + operation):
                path = path[: -len(operation)]
        return urlunsplit((url.scheme, url.netloc, path + "/", url.query, url.fragment))

    @field_validator("azure_openai_endpoint", mode="before")
    @classmethod
    def azure_v1_url(cls, value):
        """The resource serves the OpenAI-compatible v1 API under /openai/v1/. Accepts the
        bare resource endpoint, a v1 URL, or a copied deployment URL
        (.../openai/deployments/<name>/embeddings?api-version=...)."""
        if not value:
            return ""
        url = urlsplit(str(value).strip())
        root = url.path.rstrip("/").partition("/openai")[0]
        return urlunsplit((url.scheme, url.netloc, root + "/openai/v1/", "", ""))

    @model_validator(mode="after")
    def require_local_boundary(self):
        if self.app_env != "local" or self.auth_mode != "local_demo":
            raise ValueError(
                "This release supports local_demo only; production identity is required before deployment."
            )
        return self

    @property
    def claude(self) -> bool:
        return self.model_provider == "anthropic"

    @property
    def chat_model(self) -> str:
        return self.model_chat or (CLAUDE_DEFAULT_MODEL if self.claude else "")

    @property
    def chat_configured(self) -> bool:
        if self.claude:
            return bool(self.anthropic_api_key.get_secret_value())
        return bool(self.model_base_url and self.model_api_key.get_secret_value()
                    and self.model_chat)

    @property
    def azure_embeddings(self) -> bool:
        """Embeddings go to the Azure resource unless MODEL_EMBEDDING_BASE_URL names another."""
        return bool(self.azure_openai_endpoint and not self.model_embedding_base_url)

    @property
    def embedding_base_url(self) -> str:
        return self.model_embedding_base_url or self.azure_openai_endpoint or self.model_base_url

    @property
    def embedding_api_key(self) -> str:
        """The key for embedding_base_url: never another endpoint's key sent to Azure."""
        explicit = self.model_embedding_api_key.get_secret_value()
        if self.azure_embeddings:
            return explicit or self.azure_openai_api_key.get_secret_value()
        return explicit or self.model_api_key.get_secret_value()

    @property
    def embeddings_configured(self) -> bool:
        # A local server such as Ollama needs no key; Azure does.
        return bool(self.embedding_base_url and self.model_embedding
                    and (self.embedding_api_key or not self.azure_embeddings))

    @property
    def embedding_endpoint_label(self) -> str:
        """Host and model of the embedding endpoint, for display. Never the key."""
        if not self.embeddings_configured:
            return "not configured"
        host = urlsplit(self.embedding_base_url).netloc
        return f"{host} ({self.model_embedding}, {self.embedding_dimensions} dimensions)"

    @property
    def model_endpoint_label(self) -> str:
        """Host of the model endpoint, for display. Never the key."""
        if self.claude:
            return f"Anthropic API ({self.chat_model})"
        return urlsplit(self.model_base_url).netloc or "not configured"


@lru_cache
def settings() -> Settings:
    return Settings()
