"""Job manager service for extraction job orchestration"""

import yaml
from pathlib import Path
from typing import List, Dict, Any, Optional
from dataclasses import dataclass

from ..models.phase3_config import ExtractionJobConfig, ExtractionScope
from ..utils.logging import broadcast_log
from ..utils.files import load_yaml, save_yaml


@dataclass
class JobExecutionResult:
    """Result of executing a job on content"""
    job_name: str
    success: bool
    records: List[Dict[str, Any]]
    error: Optional[str] = None
    metadata: Dict[str, Any] = None


class JobManager:
    """Manages extraction job definitions and execution"""
    
    def __init__(self, jobs_dir: str = "jobs"):
        self.jobs_dir = Path(jobs_dir)
        self.jobs: Dict[str, ExtractionJobConfig] = {}
        
    async def load_jobs(
        self,
        run_id: str,
        job_configs: Optional[List[ExtractionJobConfig]] = None
    ) -> int:
        """
        Load job definitions from files and/or config
        
        Args:
            run_id: Run identifier
            job_configs: Jobs from configuration (takes precedence)
            
        Returns:
            Number of jobs loaded
        """
        self.jobs.clear()
        
        # Load from configuration first
        if job_configs:
            for job_config in job_configs:
                if job_config.enabled:
                    self.jobs[job_config.name] = job_config
                    
            await broadcast_log(
                run_id,
                f"Loaded {len(self.jobs)} jobs from configuration",
                "INFO"
            )
        
        # Load from files (can override config)
        if self.jobs_dir.exists():
            for yaml_file in self.jobs_dir.glob("*.yaml"):
                try:
                    job_data = load_yaml(yaml_file)
                    
                    # Parse to config object
                    job_config = ExtractionJobConfig(**job_data)
                    
                    if job_config.enabled:
                        self.jobs[job_config.name] = job_config
                        
                        await broadcast_log(
                            run_id,
                            f"Loaded job '{job_config.name}' from {yaml_file.name}",
                            "INFO"
                        )
                        
                except Exception as e:
                    await broadcast_log(
                        run_id,
                        f"Failed to load job from {yaml_file.name}: {str(e)}",
                        "ERROR"
                    )
        
        await broadcast_log(
            run_id,
            f"Total {len(self.jobs)} active jobs loaded",
            "INFO"
        )
        
        return len(self.jobs)
    
    def get_job(self, job_name: str) -> Optional[ExtractionJobConfig]:
        """Get job configuration by name"""
        return self.jobs.get(job_name)
    
    def list_jobs(self, scope: Optional[ExtractionScope] = None) -> List[str]:
        """List all job names, optionally filtered by scope"""
        if scope:
            return [
                name for name, job in self.jobs.items()
                if job.scope == scope
            ]
        return list(self.jobs.keys())
    
    def validate_job_schema(self, job: ExtractionJobConfig) -> bool:
        """Validate job schema definition"""
        schema = job.schema
        
        # Basic JSON Schema validation
        if not isinstance(schema, dict):
            return False
            
        if 'properties' not in schema:
            return False
            
        if not isinstance(schema['properties'], dict):
            return False
            
        # Check required fields if specified
        if 'required' in schema:
            if not isinstance(schema['required'], list):
                return False
                
            # All required fields must be in properties
            for field in schema['required']:
                if field not in schema['properties']:
                    return False
        
        return True
    
    async def save_job(
        self,
        run_id: str,
        job_config: ExtractionJobConfig,
        overwrite: bool = False
    ) -> bool:
        """
        Save job configuration to file
        
        Args:
            run_id: Run identifier
            job_config: Job configuration to save
            overwrite: Whether to overwrite existing file
            
        Returns:
            Success status
        """
        # Ensure jobs directory exists
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        
        job_file = self.jobs_dir / f"{job_config.name}.yaml"
        
        if job_file.exists() and not overwrite:
            await broadcast_log(
                run_id,
                f"Job file {job_file} already exists, skipping",
                "WARNING"
            )
            return False
        
        try:
            # Convert to dict for saving
            job_data = job_config.dict()
            
            # Save to YAML
            save_yaml(job_file, job_data)
            
            # Update in-memory jobs
            self.jobs[job_config.name] = job_config
            
            await broadcast_log(
                run_id,
                f"Saved job '{job_config.name}' to {job_file}",
                "INFO"
            )
            
            return True
            
        except Exception as e:
            await broadcast_log(
                run_id,
                f"Failed to save job: {str(e)}",
                "ERROR"
            )
            return False
    
    async def delete_job(self, run_id: str, job_name: str) -> bool:
        """Delete job configuration"""
        job_file = self.jobs_dir / f"{job_name}.yaml"
        
        try:
            if job_file.exists():
                job_file.unlink()
                
            if job_name in self.jobs:
                del self.jobs[job_name]
                
            await broadcast_log(
                run_id,
                f"Deleted job '{job_name}'",
                "INFO"
            )
            
            return True
            
        except Exception as e:
            await broadcast_log(
                run_id,
                f"Failed to delete job: {str(e)}",
                "ERROR"
            )
            return False
    
    def filter_content_for_job(
        self,
        job: ExtractionJobConfig,
        content: str,
        chunker
    ) -> List[str]:
        """
        Filter content based on job selector
        
        Args:
            job: Job configuration
            content: Full content
            chunker: Text chunker service instance
            
        Returns:
            List of content segments to process
        """
        if not job.selector or job.selector_type == "none":
            # No selector, use entire content
            return [content]
        
        # Use chunker's extraction method (synchronous wrapper)
        import asyncio
        loop = asyncio.new_event_loop()
        segments = loop.run_until_complete(
            chunker.extract_by_selector(
                "filter",  # Dummy run_id for sync call
                content,
                job.selector,
                job.selector_type
            )
        )
        loop.close()
        
        return segments if segments else [content]
    
    def apply_schema_defaults(
        self,
        records: List[Dict[str, Any]],
        schema: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """Apply schema defaults and ensure all fields exist"""
        properties = schema.get('properties', {})
        
        for record in records:
            # Add missing fields with defaults
            for field, field_schema in properties.items():
                if field not in record:
                    if 'default' in field_schema:
                        record[field] = field_schema['default']
                    else:
                        # Set appropriate default by type
                        field_type = field_schema.get('type', 'string')
                        if field_type == 'string':
                            record[field] = ""
                        elif field_type == 'number':
                            record[field] = 0
                        elif field_type == 'boolean':
                            record[field] = False
                        elif field_type == 'array':
                            record[field] = []
                        elif field_type == 'object':
                            record[field] = {}
                        else:
                            record[field] = None
        
        return records
    
    def filter_by_confidence(
        self,
        records: List[Dict[str, Any]],
        min_confidence: float
    ) -> List[Dict[str, Any]]:
        """Filter records by confidence score if present"""
        if min_confidence <= 0:
            return records
        
        filtered = []
        for record in records:
            confidence = record.get('confidence', 1.0)
            if confidence >= min_confidence:
                filtered.append(record)
        
        return filtered
    
    def create_example_job(self) -> ExtractionJobConfig:
        """Create an example job configuration"""
        return ExtractionJobConfig(
            name="interview_questions",
            enabled=True,
            scope=ExtractionScope.RECORD,
            selector=r"^###?\s*Question",
            selector_type="regex",
            prompt="qa_default",
            schema={
                "type": "object",
                "properties": {
                    "question": {
                        "type": "string",
                        "description": "The interview question"
                    },
                    "answer": {
                        "type": "string",
                        "description": "The answer or solution"
                    },
                    "difficulty": {
                        "type": "string",
                        "enum": ["easy", "medium", "hard"],
                        "default": "medium"
                    },
                    "explanation": {
                        "type": "string",
                        "description": "Additional explanation",
                        "default": ""
                    }
                },
                "required": ["question"]
            },
            tag_groups=["company", "topic"],
            deduplicate=True,
            min_confidence=0.7
        )