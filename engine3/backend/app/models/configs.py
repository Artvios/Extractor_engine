"""Configuration models for API validation"""

from pydantic import BaseModel, Field
from typing import Dict, Any, Optional, List
from .phase2_config import Phase2Config, CrawlerConfig, FirecrawlConfig, PlaywrightConfig
from .phase3_config import Phase3Config, LLMConfig as Phase3LLMConfig, ExtractionJobConfig


class LLMConfig(BaseModel):
    """LLM configuration for seed expansion"""
    api_key: str = Field(..., description="API key for LLM service")
    api_url: str = Field(
        default="https://api.openai.com/v1/chat/completions",
        description="LLM API endpoint"
    )
    model: str = Field(default="gpt-3.5-turbo", description="Model to use")
    max_concurrency: int = Field(default=5, ge=1, le=20, description="Max concurrent requests")
    timeout: int = Field(default=30, ge=5, le=300, description="Request timeout in seconds")
    temperature: float = Field(default=0.7, ge=0.0, le=2.0, description="Generation temperature")
    max_queries_per_seed: int = Field(default=10, ge=1, le=50, description="Max queries per seed")


class SearchConfig(BaseModel):
    """Search service configuration"""
    max_concurrent: int = Field(default=10, ge=1, le=50, description="Max concurrent searches")
    timeout: int = Field(default=30, ge=5, le=300, description="Search timeout in seconds")
    results_per_query: int = Field(default=50, ge=10, le=100, description="Results per query")
    engines: List[str] = Field(
        default=["google", "bing", "duckduckgo"],
        description="Search engines to use"
    )
    retry_attempts: int = Field(default=3, ge=1, le=5, description="Retry attempts on failure")
    retry_delay: int = Field(default=2, ge=1, le=10, description="Delay between retries")


class RankingConfig(BaseModel):
    """URL ranking configuration"""
    weights: Dict[str, float] = Field(
        default={
            "keyword_match": 0.3,
            "company_tag": 0.25,
            "domain_authority": 0.2,
            "position_boost": 0.15,
            "url_pattern": 0.1
        },
        description="Signal weights for ranking"
    )
    min_score: float = Field(default=0.3, ge=0.0, le=1.0, description="Minimum score threshold")
    max_results: int = Field(default=100, ge=10, le=500, description="Maximum results to return")


class Phase1Config(BaseModel):
    """Complete Phase 1 configuration"""
    seeds_file: str = Field(default="seeds/default.txt", description="Path to seeds file")
    llm_config: LLMConfig
    search_config: SearchConfig = Field(default_factory=SearchConfig)
    ranking_config: RankingConfig = Field(default_factory=RankingConfig)
    searxng_url: str = Field(default="http://searxng:8080", description="SearxNG base URL")
    tag_groups_path: str = Field(default="tag_groups/company.csv", description="Tag groups file")


class Phase0Config(BaseModel):
    """Phase 0 self-test configuration"""
    test_name: str = Field(default="phase0_selftest", description="Test name")
    test_data: Dict[str, Any] = Field(default_factory=dict, description="Test data")