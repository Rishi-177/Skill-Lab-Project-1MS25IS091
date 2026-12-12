"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str
    gemini_model: str
    max_file_bytes: int
    max_text_bytes: int
    max_pdf_pages: int
    max_image_dimension: int
    gemini_timeout_ms: int
    rate_limit_per_minute: int
    validate_rate_limit_per_minute: int
    trust_proxy_hops: int
    gemini_fallback_model: str = "gemini-3.5-flash-lite"


def get_settings() -> Settings:
    render_flag = os.getenv("RENDER", "").strip().lower() in {"1", "true", "yes"}
    default_hops = "1" if render_flag else "0"
    try:
        trust_proxy_hops = max(0, int(os.getenv("TRUST_PROXY_HOPS", default_hops)))
    except ValueError:
        trust_proxy_hops = 0

    try:
        rate_limit = max(1, int(os.getenv("RATE_LIMIT_PER_MINUTE", "20")))
    except ValueError:
        rate_limit = 20

    model = os.getenv("GEMINI_MODEL", "gemini-4-hydrogen").strip() or "gemini-4-hydrogen"
    fallback_model = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite").strip()

    return Settings(
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=model,
        gemini_fallback_model=fallback_model,
        max_file_bytes=10 * 1024 * 1024,  # 10 MB
        max_text_bytes=200 * 1024,        # 200 KB
        max_pdf_pages=10,
        max_image_dimension=2048,
        gemini_timeout_ms=45_000,
        rate_limit_per_minute=rate_limit,
        validate_rate_limit_per_minute=120,
        trust_proxy_hops=trust_proxy_hops,
    )
