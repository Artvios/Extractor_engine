"""Configuration models for Phase 3 (Universal Extract)"""

from pydantic import BaseModel, Field, validator
from typing import Dict, Any, Optional, List, Literal
from enum import Enum


class LLMProvider(str, Enum):
    """Supported LLM providers"""
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    GOOGLE = "google"


class ExtractionScope(str, Enum):
    """Extraction scope levels"""
    PAGE = "page"       # Extract from entire page
    RECORD = "record"   # Extract individual records


class TagScope(str, Enum):
    """Tag matching scope"""
    URL = "url"         # Match against URL
    PAGE = "page"       # Match in page content
    RECORD = "record"   # Match in record content
    ALL = "all"         # Match in all scopes


class LLMConfig(BaseModel):
    """LLM provider configuration"""
    provider: LLMProvider = Field(default=LLMProvider.OPENAI)
    api_key: str = Field(..., description="API key for the provider")
    model: str = Field(
        default="gpt-4o-mini",
        description="Model to use (e.g., gpt-4o-mini, claude-3-sonnet)"
    )
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    max_tokens: int = Field(default=4000, ge=100, le=8000)
    timeout: int = Field(default=60, ge=10, le=300)
    max_retries: int = Field(default=3, ge=1, le=5)
    
    # Provider-specific settings
    api_url: Optional[str] = Field(default=None, description="Custom API endpoint")
    
    @validator('model')
    def validate_model(cls, v, values):
        """Validate model name based on provider"""
        provider = values.get('provider')
        if provider == LLMProvider.OPENAI and not v.startswith(('gpt-', 'o1-')):
            raise ValueError(f"Invalid OpenAI model: {v}")
        elif provider == LLMProvider.ANTHROPIC and not v.startswith('claude-'):
            raise ValueError(f"Invalid Anthropic model: {v}")
        elif provider == LLMProvider.GOOGLE and not v.startswith(('gemini-', 'palm-')):
            raise ValueError(f"Invalid Google model: {v}")
        return v


class ChunkingConfig(BaseModel):
    """Text chunking configuration"""
    chunk_size: int = Field(default=600, ge=100, le=2000, description="Target chunk size in tokens")
    overlap: int = Field(default=50, ge=0, le=200, description="Token overlap between chunks")
    
    # Hierarchical separators (in priority order)
    separators: List[str] = Field(
        default=[
            "\n### ",    # Markdown h3
            "\n## ",     # Markdown h2
            "\n# ",      # Markdown h1
            "\n\n",      # Paragraphs
            "\n",        # Lines
            ". ",        # Sentences
            " "          # Words
        ],
        description="Text separators in priority order"
    )
    
    preserve_patterns: List[str] = Field(
        default=[
            r"Question:.*?Answer:",
            r"Q:.*?A:",
            r"\d+\.\s.*?(?=\d+\.\s|\Z)"
        ],
        description="Regex patterns to keep together"
    )


class ExtractionJobConfig(BaseModel):
    """Individual extraction job configuration"""
    name: str = Field(..., description="Job identifier")
    enabled: bool = Field(default=True)
    scope: ExtractionScope = Field(default=ExtractionScope.RECORD)
    
    # Content selection
    selector: Optional[str] = Field(
        default=None,
        description="Regex or CSS selector to find content"
    )
    selector_type: Literal["regex", "css", "none"] = Field(default="regex")
    
    # Extraction settings
    prompt: str = Field(..., description="Prompt template name")
    schema: Dict[str, Any] = Field(
        ...,
        description="JSON schema for extraction output"
    )
    
    # Tagging
    tag_groups: List[str] = Field(
        default_factory=list,
        description="Tag groups to apply (e.g., ['company', 'topic'])"
    )
    
    # Post-processing
    deduplicate: bool = Field(default=True)
    min_confidence: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Minimum confidence score to keep result"
    )
    
    @validator('schema')
    def validate_schema(cls, v):
        """Ensure schema has required fields"""
        if 'properties' not in v:
            raise ValueError("Schema must have 'properties'")
        return v


class TagGroupConfig(BaseModel):
    """Tag group configuration"""
    name: str = Field(..., description="Tag group name (e.g., 'company')")
    file_path: str = Field(..., description="Path to CSV file")
    case_sensitive: bool = Field(default=False)
    enabled: bool = Field(default=True)


class DeduplicationConfig(BaseModel):
    """Deduplication settings"""
    enabled: bool = Field(default=True)
    simhash_threshold: int = Field(
        default=3,
        ge=0,
        le=10,
        description="Maximum Hamming distance for similarity"
    )
    fields_to_compare: List[str] = Field(
        default=["question", "content", "text"],
        description="Fields to use for similarity comparison"
    )


class OutputConfig(BaseModel):
    """Output format configuration"""
    formats: List[Literal["jsonl", "csv", "json"]] = Field(
        default=["jsonl", "csv"],
        description="Output formats to generate"
    )
    
    # Pivot table generation
    generate_pivots: bool = Field(default=True)
    pivot_tag_groups: List[str] = Field(
        default_factory=list,
        description="Tag groups for pivot tables"
    )
    
    # File organization
    group_by_job: bool = Field(default=True, description="Separate files by job")
    include_metadata: bool = Field(default=True)
    compress: bool = Field(default=False, description="Compress output files")


class Phase3Config(BaseModel):
    """Complete Phase 3 configuration"""
    # LLM settings
    llm: LLMConfig
    
    # Alternative LLM providers (for fallback/load balancing)
    alternative_llms: List[LLMConfig] = Field(default_factory=list)
    
    # Processing settings
    chunking: ChunkingConfig = Field(default_factory=ChunkingConfig)
    concurrency: int = Field(default=20, ge=1, le=100, description="Max parallel bundles")
    batch_size: int = Field(default=10, ge=1, le=50, description="Bundles per batch")
    
    # Extraction jobs
    jobs: List[ExtractionJobConfig] = Field(
        default_factory=list,
        description="Extraction job definitions"
    )
    jobs_dir: str = Field(default="jobs", description="Directory containing job YAML files")
    
    # Tag configuration
    tag_groups: List[TagGroupConfig] = Field(
        default_factory=list,
        description="Tag group definitions"
    )
    tag_groups_dir: str = Field(default="tag_groups", description="Directory containing tag CSVs")
    
    # Deduplication
    deduplication: DeduplicationConfig = Field(default_factory=DeduplicationConfig)
    
    # Output settings
    output: OutputConfig = Field(default_factory=OutputConfig)
    
    # Cost controls
    cost_limits: Dict[str, float] = Field(
        default={
            "max_total_cost": 100.0,
            "max_per_provider": {
                "openai": 50.0,
                "anthropic": 30.0,
                "google": 20.0
            }
        },
        description="Cost limits in USD"
    )
    
    # Advanced settings
    skip_processed: bool = Field(
        default=True,
        description="Skip bundles already processed in previous runs"
    )
    
    continue_on_error: bool = Field(
        default=True,
        description="Continue processing if individual extractions fail"
    )
    
    log_prompts: bool = Field(
        default=False,
        description="Log full prompts for debugging"
    )


class ExtractionResult(BaseModel):
    """Result of a single extraction"""
    bundle_id: str
    job_name: str
    success: bool
    
    # Extracted data
    records: List[Dict[str, Any]] = Field(default_factory=list)
    
    # Metadata
    url: str
    extraction_method: str
    model_used: str
    
    # Metrics
    tokens_used: int = 0
    cost: float = 0.0
    duration_ms: int = 0
    
    # Tags
    url_tags: List[str] = Field(default_factory=list)
    page_tags: List[str] = Field(default_factory=list)
    
    # Error info
    error: Optional[str] = None
    
    @property
    def record_count(self) -> int:
        """Number of records extracted"""
        return len(self.records)