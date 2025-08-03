"""Configuration models for Phase 2 (Crawl & Extract)"""

from pydantic import BaseModel, Field
from typing import Dict, Any, Optional, List, Literal
from enum import Enum


class FetcherType(str, Enum):
    """Available content fetchers"""
    FIRECRAWL = "firecrawl"
    PLAYWRIGHT = "playwright"


class FirecrawlStrategy(str, Enum):
    """Firecrawl fetching strategies"""
    SCRAPE = "scrape"      # Single page
    CRAWL = "crawl"        # Multi-page crawl
    MAP_BATCH = "map_batch"  # Batch URL processing


class ProxyMode(str, Enum):
    """Proxy configuration modes"""
    FREE = "free"
    RESIDENTIAL = "residential"
    NONE = "none"


class FirecrawlConfig(BaseModel):
    """Firecrawl API configuration"""
    api_key: str = Field(..., description="Firecrawl API key")
    api_url: str = Field(
        default="https://api.firecrawl.dev/v0",
        description="Firecrawl API base URL"
    )
    default_strategy: FirecrawlStrategy = Field(
        default=FirecrawlStrategy.SCRAPE,
        description="Default fetching strategy"
    )
    crawl_depth: int = Field(default=2, ge=1, le=5, description="Depth for crawl strategy")
    max_pages_per_crawl: int = Field(default=50, ge=1, le=500, description="Max pages per crawl")
    timeout: int = Field(default=60, ge=10, le=300, description="Request timeout in seconds")
    include_html: bool = Field(default=True, description="Include raw HTML in response")
    include_markdown: bool = Field(default=True, description="Include markdown conversion")
    wait_for_selector: Optional[str] = Field(default=None, description="CSS selector to wait for")


class PlaywrightConfig(BaseModel):
    """Playwright browser configuration"""
    enabled: bool = Field(default=True, description="Enable Playwright as fallback")
    headless: bool = Field(default=True, description="Run browser in headless mode")
    stealth_mode: bool = Field(default=True, description="Enable stealth plugins")
    timeout: int = Field(default=30, ge=5, le=120, description="Page load timeout in seconds")
    wait_until: Literal["load", "domcontentloaded", "networkidle"] = Field(
        default="networkidle",
        description="When to consider page loaded"
    )
    viewport_width: int = Field(default=1920, description="Browser viewport width")
    viewport_height: int = Field(default=1080, description="Browser viewport height")
    user_agent: Optional[str] = Field(default=None, description="Custom user agent")
    screenshot: bool = Field(default=False, description="Capture screenshots")
    api_sniff: bool = Field(default=False, description="Enable API call sniffing (expensive)")
    max_concurrent: int = Field(default=3, ge=1, le=10, description="Max concurrent browsers")


class PaginationStrategy(BaseModel):
    """Individual pagination detection strategy"""
    enabled: bool = Field(default=True)
    priority: int = Field(default=0, description="Lower number = higher priority")
    max_pages: int = Field(default=30, ge=1, le=100)
    

class PaginationConfig(BaseModel):
    """Pagination detection configuration"""
    enabled: bool = Field(default=True, description="Enable pagination detection")
    strategies: Dict[str, PaginationStrategy] = Field(
        default={
            "sitemap": PaginationStrategy(priority=1, max_pages=100),
            "json_ld": PaginationStrategy(priority=2),
            "rel_next": PaginationStrategy(priority=3),
            "numeric_anchors": PaginationStrategy(priority=4),
            "url_template": PaginationStrategy(priority=5),
            "dom_load_more": PaginationStrategy(priority=6, enabled=False)  # Requires Playwright
        },
        description="Pagination detection strategies"
    )
    marginal_gain_threshold: float = Field(
        default=0.05,
        ge=0.0,
        le=1.0,
        description="Stop when new content < threshold (5% default)"
    )
    max_total_pages: int = Field(default=50, ge=1, le=500, description="Global page limit")
    follow_redirects: bool = Field(default=True, description="Follow pagination redirects")


class DomainPolicy(BaseModel):
    """Per-domain fetching policy"""
    pattern: str = Field(..., description="Domain pattern (e.g., *.example.com)")
    fetcher: FetcherType = Field(default=FetcherType.FIRECRAWL)
    strategy_params: Dict[str, Any] = Field(default_factory=dict)
    priority: int = Field(default=0, description="Policy priority (lower = higher)")


class ErrorPolicy(BaseModel):
    """Error handling configuration"""
    max_retries: int = Field(default=2, ge=0, le=5, description="Max retry attempts")
    retry_delay: float = Field(default=1.0, ge=0.1, le=30.0, description="Initial retry delay")
    retry_multiplier: float = Field(default=2.0, ge=1.0, le=5.0, description="Exponential backoff")
    failure_threshold: float = Field(
        default=0.05,
        ge=0.0,
        le=1.0,
        description="Acceptable failure rate (5% default)"
    )
    continue_on_error: bool = Field(default=True, description="Continue processing on errors")


class CrawlerConfig(BaseModel):
    """Complete crawler configuration"""
    mode: Literal["auto", "manual"] = Field(default="auto", description="URL source mode")
    input_file: Optional[str] = Field(default=None, description="Manual URLs file path")
    max_urls: int = Field(default=2000, ge=1, le=10000, description="Max URLs to process")
    max_concurrent: int = Field(default=10, ge=1, le=50, description="Concurrent fetches")
    batch_size: int = Field(default=10, ge=1, le=100, description="URLs per batch")
    
    proxy_mode: ProxyMode = Field(default=ProxyMode.FREE)
    firecrawl: FirecrawlConfig
    playwright: PlaywrightConfig = Field(default_factory=PlaywrightConfig)
    pagination: PaginationConfig = Field(default_factory=PaginationConfig)
    error_policy: ErrorPolicy = Field(default_factory=ErrorPolicy)
    
    domain_policies: List[DomainPolicy] = Field(
        default=[
            DomainPolicy(
                pattern="*.gov",
                fetcher=FetcherType.FIRECRAWL,
                strategy_params={"strategy": "crawl", "depth": 2}
            ),
            DomainPolicy(
                pattern="*",
                fetcher=FetcherType.FIRECRAWL,
                strategy_params={"strategy": "scrape"},
                priority=999  # Default catch-all
            )
        ],
        description="Domain-specific policies"
    )


class Phase2Config(BaseModel):
    """Complete Phase 2 configuration"""
    run_mode: Literal["normal", "retry", "continue"] = Field(
        default="normal",
        description="Run mode: normal (new), retry (failed only), continue (resume)"
    )
    input_urls_file: str = Field(
        default="phase1_urls.txt",
        description="Input URLs file (relative to run directory)"
    )
    crawler_config: CrawlerConfig
    
    output_options: Dict[str, bool] = Field(
        default={
            "save_html": True,
            "save_markdown": True,
            "compress_bundles": True,
            "generate_report": True
        },
        description="Output format options"
    )
    
    cost_limits: Dict[str, float] = Field(
        default={
            "max_total_cost": 100.0,
            "max_firecrawl_cost": 80.0,
            "max_playwright_cost": 20.0
        },
        description="Cost limits in USD"
    )