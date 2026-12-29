from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_fast_model: str = "openai/gpt-oss-20b"
    groq_vision_model: str = "qwen/qwen3.8-27b"
    groq_audio_model: str = "whisper-large-v3-turbo"
    database_url: str = "postgresql://postgres@localhost:5432/gosip"
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""
    search_provider: str = "tavily"
    search_api_key: str = ""
    auth_mode: str = "supabase"
    cors_origins: str = "http://localhost:3000"
    upload_dir: str = "uploads"

    example_investigation_id: str = ""  # one finished investigation that anyone may read, chosen by the operator

    max_review_iterations: int = 1
    agent_max_attempts: int = 3
    agent_timeout_s: int = 300
    llm_timeout_s: int = 60
    max_sources_per_round: int = 6
    max_concurrent_investigations: int = 2
    max_investigations_per_user_per_day: int = 10
    heartbeat_stale_s: int = 90
    retry_backoff_s: float = 1.5

    # WATCHTOWER. The scheduler can run inside the API (default) or in its own process: python -m app.worker
    run_scheduler: bool = True
    watch_tick_s: float = 10
    watch_lease_s: int = 120
    watch_cycle_timeout_s: int = 900
    watch_max_attempts: int = 3            # times one check may be picked up again after a crash
    watch_daily_searches: int = 120        # shared by all monitoring, so new investigations keep their share
    watch_daily_ai_calls: int = 60
    watch_reserved_search_credits: int = 150  # stop monitoring searches when the provider has fewer left this month
    watch_max_sessions_per_user: int = 5

    # Community evidence
    community_per_sender_per_day: int = 10
    community_waiting_per_link: int = 50   # submissions that may wait for review before the link stops taking more
    community_max_bytes: int = 40 * 1024 * 1024  # one submission; Supabase's free plan stores files up to 50 MB


@lru_cache
def get_settings() -> Settings:
    return Settings()
