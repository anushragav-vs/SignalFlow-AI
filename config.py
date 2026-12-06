"""
SignalFlow AI - Centralized Application Configuration
Provides strongly-typed, environment-aware configuration across local and cloud services.
"""

import os
from typing import Dict, List, Optional
from dataclasses import dataclass, field

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

FINANCIAL_DISCLAIMER = (
    "Research and educational purposes only. This is not financial advice or an automated trading system. "
    "SignalFlow AI does not execute trades or provide guaranteed returns."
)

DEFAULT_RSS_FEEDS = {
    "Yahoo Finance Markets": "https://feeds.finance.yahoo.com/rss/2.0/headline?s=^GSPC,^DJI,^IXIC",
    "Yahoo Finance Top Stories": "https://feeds.finance.yahoo.com/rss/2.0/headline?s=EURUSD=X,GBPUSD=X,GC=F,SI=F",
    "CNBC Market News": "https://www.cnbc.com/id/10000664/device/rss/rss.html",
    "MarketWatch Top Stories": "https://feeds.content.dowjones.io/public/rss/mw_topstories",
    "Wall Street Journal Markets": "https://feeds.a.dj.com/rss/RSSMarketsMain.xml",
}


def _parse_bool_env(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


@dataclass
class AppConfig:
    # Local System One Decision Engine
    decider_checkpoint: str = os.environ.get(
        "STRANDS_DECIDER_CHECKPOINT",
        "StrandsAgents/strands-decider-2B-qwen3.5-v1-2610"
    )
    decider_server_url: str = os.environ.get(
        "STRANDS_DECIDER_SERVER_URL",
        "http://localhost:8000/ask"
    )
    decider_device: str = os.environ.get("STRANDS_DEVICE", "cpu")

    # Policy Routing Thresholds & Rust Gatekeeper Feature Flags
    min_confidence_threshold: float = float(
        os.environ.get("MIN_CONFIDENCE_THRESHOLD", "0.80")
    )
    rust_policy_enabled: bool = _parse_bool_env("RUST_POLICY_ENABLED", False)
    rust_policy_fallback_to_python: bool = _parse_bool_env(
        "RUST_POLICY_FALLBACK_TO_PYTHON", True
    )
    rust_policy_max_batch_size: int = int(
        os.environ.get("RUST_POLICY_MAX_BATCH_SIZE", "500")
    )
    rust_policy_max_concurrency: int = int(
        os.environ.get("RUST_POLICY_MAX_CONCURRENCY", "4")
    )

    # System Two Google AI Studio Cloud Analysis
    gemini_api_key: Optional[str] = os.environ.get("GEMINI_API_KEY")
    gemini_model_id: str = os.environ.get("GEMINI_MODEL_ID", "gemini-3.5-flash-lite")
    gemini_timeout_sec: int = int(os.environ.get("GEMINI_TIMEOUT_SEC", "30"))

    # Forex & Commodity Market Data Configuration (Twelve Data & Providers)
    twelve_data_api_key: Optional[str] = os.environ.get("TWELVE_DATA_API_KEY")
    forex_provider_default: str = os.environ.get("FOREX_PROVIDER_DEFAULT", "twelvedata")
    forex_rate_limit_per_min: int = int(os.environ.get("FOREX_RATE_LIMIT_PER_MIN", "8"))

    # Centralized Market Universe & Dynamic US Mega-Cap Equity Ranking Configuration
    stock_universe_provider: str = os.environ.get("STOCK_UNIVERSE_PROVIDER", "nasdaq")
    stock_universe_api_key: Optional[str] = (
        os.environ.get("STOCK_UNIVERSE_API_KEY") or os.environ.get("FMP_API_KEY")
    )
    stock_universe_refresh_interval_sec: int = int(
        os.environ.get("STOCK_UNIVERSE_REFRESH_INTERVAL_SEC", "21600")
    )
    stock_universe_cache_ttl_sec: int = int(
        os.environ.get("STOCK_UNIVERSE_CACHE_TTL_SEC", "86400")
    )
    stock_universe_max_stocks: int = int(
        os.environ.get("STOCK_UNIVERSE_MAX_STOCKS", "20")
    )
    stock_universe_exclude_etfs: bool = _parse_bool_env("STOCK_UNIVERSE_EXCLUDE_ETFS", True)
    stock_universe_exclude_funds: bool = _parse_bool_env("STOCK_UNIVERSE_EXCLUDE_FUNDS", True)
    stock_universe_exclude_adrs: bool = _parse_bool_env("STOCK_UNIVERSE_EXCLUDE_ADRS", True)
    stock_universe_exclude_non_us: bool = _parse_bool_env("STOCK_UNIVERSE_EXCLUDE_NON_US", True)
    stock_universe_deduplicate_share_classes: bool = _parse_bool_env(
        "STOCK_UNIVERSE_DEDUPLICATE_SHARE_CLASSES", True
    )
    stock_universe_auto_refresh: bool = _parse_bool_env(
        "STOCK_UNIVERSE_AUTO_REFRESH", False
    )

    # Persistence
    sqlite_db_path: str = os.environ.get("SQLITE_DB_PATH", "signalflow.db")

    # RSS Configuration
    rss_feeds: Dict[str, str] = field(default_factory=lambda: DEFAULT_RSS_FEEDS.copy())
    max_items_per_feed: int = int(os.environ.get("MAX_ITEMS_PER_FEED", "10"))

    # Disclaimers & Tags
    disclaimer: str = FINANCIAL_DISCLAIMER
    project_tags: List[str] = field(
        default_factory=lambda: ["#strands-decider-2b", "#policy", "#google-gemini", "#fintech"]
    )

    def is_gemini_configured(self) -> bool:
        return bool(self.gemini_api_key and self.gemini_api_key.strip())

    def get_masked_api_key(self) -> str:
        """
        Returns masked representation of API key for health check display.
        Never reveals the full key.
        """
        if not self.gemini_api_key or not self.gemini_api_key.strip():
            return "NOT_CONFIGURED"
        k = self.gemini_api_key.strip()
        if len(k) <= 8:
            return "********"
        return f"{k[:4]}...{k[-4:]} ({len(k)} chars)"

    def is_twelve_data_configured(self) -> bool:
        return bool(self.twelve_data_api_key and self.twelve_data_api_key.strip())

    def get_masked_twelve_data_key(self) -> str:
        """
        Returns masked representation of Twelve Data API key for health check display.
        Never reveals the full key.
        """
        if not self.twelve_data_api_key or not self.twelve_data_api_key.strip():
            return "NOT_CONFIGURED"
        k = self.twelve_data_api_key.strip()
        if len(k) <= 8:
            return "********"
        return f"{k[:4]}...{k[-4:]} ({len(k)} chars)"

    def is_stock_universe_key_configured(self) -> bool:
        return bool(self.stock_universe_api_key and self.stock_universe_api_key.strip())

    def get_masked_stock_universe_key(self) -> str:
        """Returns masked representation of stock universe provider API key without exposing secret."""
        if not self.stock_universe_api_key or not self.stock_universe_api_key.strip():
            return "NOT_CONFIGURED"
        k = self.stock_universe_api_key.strip()
        if len(k) <= 8:
            return "********"
        return f"{k[:4]}...{k[-4:]} ({len(k)} chars)"


config = AppConfig()
