"""Runtime settings. Every value can be set with an environment variable prefixed AIGOV_."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AIGOV_", env_file=".env", extra="ignore")

    # Database. PostgreSQL in every real deployment; SQLite is only for local tests.
    database_url: str = "sqlite:///./aigov.db"

    # Authentication. "dev" trusts the X-User header (local use only). "oidc" validates bearer JWTs.
    auth_mode: str = "dev"
    # Public demo: in "dev" mode every role but demo_readonly_role needs this password, sent as
    # the X-Demo-Password header. Empty disables the check (any role, as before). This keeps a
    # public demo read-only for visitors; it is not a substitute for real authentication.
    demo_write_password: str = ""
    demo_readonly_role: str = "auditor"
    demo_contact_email: str = "info@sipresk.ca"
    oidc_issuer: str = ""
    oidc_audience: str = ""
    oidc_jwks_url: str = ""
    oidc_role_claim: str = "roles"
    oidc_tenant_claim: str = "tenant"

    # LLM gateway. Any OpenAI-compatible endpoint (for example vLLM). "mock" runs offline.
    llm_mode: str = "mock"
    llm_preset: str = ""  # a key from llm-models.yaml ("8b", "qwen14b", ...); empty = the file's default
    llm_host: str = "http://localhost"  # where the vLLM servers run; each preset has its own port
    llm_base_url: str = "http://localhost:8001/v1"  # only used with llm_preset "custom"
    llm_api_key: str = "not-needed"
    llm_model: str = "meta-llama/Llama-3.1-8B-Instruct"  # only used with llm_preset "custom"
    llm_timeout_s: float = 60.0
    llm_samples: int = 3  # runs per question; agreement across runs gives the confidence
    llm_temperature: float = 0.7  # for samples after the first (the first is always 0)
    llm_retries: int = 2  # extra tries per sample on a network error or unreadable JSON
    # How DADM Appendix C reaches the model: "level" states the lowest level read by the parser;
    # "table" gives the model the Appendix C row so it must work out the level itself.
    dadm_appendix: str = "level"

    # Privacy guard. The key turns sensitive values into stable tokens. Set it from a secret store.
    privacy_hmac_key: str = "change-me-in-every-deployment"
    privacy_block_on_residual: bool = True
    privacy_sensitive_terms: str = ""  # comma-separated tenant terms, e.g. project code names
    llm_max_classification: str = "PROTECTED B"  # highest marking the LLM endpoint is approved for

    # Assessment policy
    review_confidence_threshold: float = 0.60
    sla_days_high: int = 7
    sla_days_medium: int = 30

    # Data control, managed by the organization (NFR-04)
    data_residency_region: str = "ca-central"
    audit_retention_days: int = 2555  # 7 years
    evidence_retention_days: int = 2555

    default_language: str = "en"


@lru_cache
def get_settings() -> Settings:
    return Settings()
