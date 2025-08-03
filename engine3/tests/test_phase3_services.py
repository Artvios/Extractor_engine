#!/usr/bin/env python3
"""
Phase 3 Services Unit Tests
Test individual Phase 3 service components
"""

import pytest
import asyncio
from pathlib import Path
import json
import tempfile
from unittest.mock import Mock, patch, AsyncMock
import sys
sys.path.append(str(Path(__file__).parent.parent))

from backend.app.services.text_chunker import TextChunker
from backend.app.services.tag_matcher import TagMatcher
from backend.app.services.llm_extractor import LLMExtractor
from backend.app.services.job_manager import JobManager
from backend.app.services.deduplicator import Deduplicator
from backend.app.models.phase3_config import (
    ChunkingConfig, TagGroupConfig, LLMConfig,
    ExtractionJobConfig, JobScope, LLMProvider
)


class TestTextChunker:
    """Test text chunking service"""
    
    def test_basic_chunking(self):
        """Test basic text chunking"""
        config = ChunkingConfig(
            chunk_size=100,
            chunk_overlap=20,
            separators=["\n\n", "\n", ". ", " "]
        )
        chunker = TextChunker(config)
        
        text = "This is sentence one. This is sentence two.\n\nThis is paragraph two."
        chunks = chunker.chunk_text(text)
        
        assert len(chunks) > 0
        assert all(isinstance(chunk, dict) for chunk in chunks)
        assert all("text" in chunk for chunk in chunks)
        assert all("start_pos" in chunk for chunk in chunks)
        assert all("end_pos" in chunk for chunk in chunks)
    
    def test_overlap(self):
        """Test chunk overlap"""
        config = ChunkingConfig(
            chunk_size=50,
            chunk_overlap=10,
            separators=[" "]
        )
        chunker = TextChunker(config)
        
        text = " ".join([f"word{i}" for i in range(50)])
        chunks = chunker.chunk_text(text)
        
        # Check that chunks overlap
        for i in range(len(chunks) - 1):
            chunk1_end = chunks[i]["text"].split()[-5:]
            chunk2_start = chunks[i+1]["text"].split()[:5]
            
            # There should be some overlap
            overlap = set(chunk1_end) & set(chunk2_start)
            assert len(overlap) > 0
    
    def test_protected_regions(self):
        """Test protected regions (code blocks)"""
        config = ChunkingConfig(
            chunk_size=50,
            protected_patterns=[r"```[\s\S]*?```"]
        )
        chunker = TextChunker(config)
        
        text = "Some text before.\n```python\ndef long_function():\n    pass\n```\nSome text after."
        chunks = chunker.chunk_text(text)
        
        # Code block should not be split
        code_block = "```python\ndef long_function():\n    pass\n```"
        assert any(code_block in chunk["text"] for chunk in chunks)
    
    def test_empty_text(self):
        """Test handling of empty text"""
        config = ChunkingConfig()
        chunker = TextChunker(config)
        
        chunks = chunker.chunk_text("")
        assert len(chunks) == 0
        
        chunks = chunker.chunk_text("   \n\n   ")
        assert len(chunks) == 0 or all(chunk["text"].strip() == "" for chunk in chunks)


class TestTagMatcher:
    """Test tag matching service"""
    
    def setup_method(self):
        """Set up test tag groups"""
        self.tag_configs = [
            TagGroupConfig(
                name="test_companies",
                file_path="test_companies.csv",
                case_sensitive=False
            )
        ]
        
        # Create test CSV file
        self.test_csv = tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False)
        self.test_csv.write("tag,synonyms,regex,scope\n")
        self.test_csv.write('TestCorp,"Test Corporation,TC",,url\n')
        self.test_csv.write('DataCo,"Data Company",,page\n')
        self.test_csv.write('Pattern,,"\\btest\\s+pattern\\b",record\n')
        self.test_csv.close()
        
        self.tag_configs[0].file_path = self.test_csv.name
    
    def teardown_method(self):
        """Clean up test files"""
        Path(self.test_csv.name).unlink()
    
    def test_url_matching(self):
        """Test URL-level tag matching"""
        matcher = TagMatcher(self.tag_configs)
        
        # Test direct match
        tags = matcher.match_tags("https://testcorp.com/page", scope="url")
        assert "test_companies" in tags
        assert "TestCorp" in tags["test_companies"]
        
        # Test no match
        tags = matcher.match_tags("https://example.com", scope="url")
        assert "test_companies" not in tags or len(tags["test_companies"]) == 0
    
    def test_content_matching(self):
        """Test content-based tag matching"""
        matcher = TagMatcher(self.tag_configs)
        
        # Test synonym match
        content = "We interviewed at Data Company last week."
        tags = matcher.match_tags(content, scope="page")
        assert "test_companies" in tags
        assert "DataCo" in tags["test_companies"]
        
        # Test regex match
        content = "This is a test pattern for matching."
        tags = matcher.match_tags(content, scope="record")
        assert "test_companies" in tags
        assert "Pattern" in tags["test_companies"]
    
    def test_case_sensitivity(self):
        """Test case sensitivity settings"""
        matcher = TagMatcher(self.tag_configs)
        
        # Default is case insensitive
        tags = matcher.match_tags("TESTCORP", scope="url")
        assert "TestCorp" in tags.get("test_companies", [])
        
        # Test with case sensitive
        self.tag_configs[0].case_sensitive = True
        matcher = TagMatcher(self.tag_configs)
        tags = matcher.match_tags("TESTCORP", scope="url")
        assert "TestCorp" not in tags.get("test_companies", [])
    
    def test_all_scopes(self):
        """Test matching across all scopes"""
        matcher = TagMatcher(self.tag_configs)
        
        all_tags = matcher.match_all_scopes(
            url="https://testcorp.com",
            page_content="Working at Data Company is great",
            record_content="This is a test pattern"
        )
        
        assert "url" in all_tags
        assert "TestCorp" in all_tags["url"].get("test_companies", [])
        assert "page" in all_tags
        assert "DataCo" in all_tags["page"].get("test_companies", [])
        assert "record" in all_tags
        assert "Pattern" in all_tags["record"].get("test_companies", [])


class TestLLMExtractor:
    """Test LLM extraction service"""
    
    @pytest.mark.asyncio
    async def test_openai_extraction(self):
        """Test OpenAI extraction"""
        config = LLMConfig(
            provider=LLMProvider.OPENAI,
            api_key="test-key",
            model="gpt-4o-mini",
            temperature=0.2
        )
        
        extractor = LLMExtractor(config)
        
        # Mock the OpenAI client
        with patch('openai.AsyncOpenAI') as mock_client:
            mock_response = Mock()
            mock_response.choices = [Mock(message=Mock(content='{"question": "Test?", "answer": "Yes"}'))]
            mock_response.usage = Mock(prompt_tokens=10, completion_tokens=20)
            
            mock_client.return_value.chat.completions.create = AsyncMock(return_value=mock_response)
            
            result = await extractor.extract(
                content="Q: Test? A: Yes",
                prompt="Extract Q&A",
                schema={"type": "object", "properties": {"question": {"type": "string"}}}
            )
            
            assert result["success"] is True
            assert "data" in result
            assert result["data"]["question"] == "Test?"
            assert result["tokens"]["prompt"] == 10
            assert result["tokens"]["completion"] == 20
            assert result["cost"] > 0
    
    @pytest.mark.asyncio
    async def test_retry_logic(self):
        """Test retry logic on failure"""
        config = LLMConfig(
            provider=LLMProvider.OPENAI,
            api_key="test-key",
            model="gpt-4o-mini",
            max_retries=3,
            retry_delay=0.1
        )
        
        extractor = LLMExtractor(config)
        
        with patch('openai.AsyncOpenAI') as mock_client:
            # First two calls fail, third succeeds
            mock_client.return_value.chat.completions.create = AsyncMock(
                side_effect=[
                    Exception("API Error"),
                    Exception("API Error"),
                    Mock(
                        choices=[Mock(message=Mock(content='{"result": "success"}'))],
                        usage=Mock(prompt_tokens=10, completion_tokens=10)
                    )
                ]
            )
            
            result = await extractor.extract(
                content="Test",
                prompt="Test",
                schema={"type": "object"}
            )
            
            assert result["success"] is True
            assert mock_client.return_value.chat.completions.create.call_count == 3
    
    @pytest.mark.asyncio
    async def test_cost_calculation(self):
        """Test cost calculation for different models"""
        config = LLMConfig(
            provider=LLMProvider.OPENAI,
            api_key="test-key",
            model="gpt-4o",
            temperature=0.2
        )
        
        extractor = LLMExtractor(config)
        
        # Check cost calculation
        cost = extractor._calculate_cost("gpt-4o", 1000, 500)
        expected_cost = (1000 * 0.005 + 500 * 0.015) / 1000  # $0.005 per 1K input, $0.015 per 1K output
        assert cost == expected_cost


class TestJobManager:
    """Test job management service"""
    
    @pytest.mark.asyncio
    async def test_load_jobs(self):
        """Test loading job configurations"""
        # Create test job file
        test_job = {
            "name": "test_job",
            "enabled": True,
            "scope": "record",
            "prompt": "test_prompt",
            "schema": {"type": "object"},
            "tag_groups": ["test_group"]
        }
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
            import yaml
            yaml.dump(test_job, f)
            job_file = f.name
        
        try:
            # Mock job directory
            with patch('pathlib.Path.glob') as mock_glob:
                mock_glob.return_value = [Path(job_file)]
                
                manager = JobManager()
                await manager.load_jobs("test_run", broadcast_log=None)
                
                jobs = manager.list_jobs()
                assert "test_job" in jobs
                
                job = manager.get_job("test_job")
                assert job is not None
                assert job.name == "test_job"
                assert job.enabled is True
        finally:
            Path(job_file).unlink()
    
    @pytest.mark.asyncio
    async def test_filter_content(self):
        """Test content filtering for jobs"""
        job_config = ExtractionJobConfig(
            name="test_filter",
            enabled=True,
            scope=JobScope.PAGE,
            prompt="test",
            schema={"type": "object"},
            tag_groups=["companies"],
            selector=r"Question:\s*(.+?)Answer:",
            selector_type="regex"
        )
        
        manager = JobManager()
        manager._jobs = {"test_filter": job_config}
        
        content = """
        Question: What is 2+2?
        Answer: 4
        
        Question: What is the capital?
        Answer: Paris
        
        Some other text here.
        """
        
        filtered = await manager.filter_content_for_job("test_filter", content)
        
        assert len(filtered) == 2
        assert "What is 2+2?" in filtered[0]
        assert "What is the capital?" in filtered[1]
    
    def test_schema_validation(self):
        """Test job schema validation"""
        manager = JobManager()
        
        # Valid schema
        valid_job = ExtractionJobConfig(
            name="valid",
            enabled=True,
            scope=JobScope.RECORD,
            prompt="test",
            schema={
                "type": "object",
                "properties": {
                    "field1": {"type": "string"}
                }
            },
            tag_groups=[]
        )
        
        assert manager.validate_job_schema(valid_job) is True
        
        # Invalid schema (missing type)
        invalid_job = ExtractionJobConfig(
            name="invalid",
            enabled=True,
            scope=JobScope.RECORD,
            prompt="test",
            schema={"properties": {"field1": {}}},
            tag_groups=[]
        )
        
        assert manager.validate_job_schema(invalid_job) is False


class TestDeduplicator:
    """Test deduplication service"""
    
    def test_simhash_generation(self):
        """Test SimHash generation"""
        dedup = Deduplicator(threshold=3)
        
        text1 = "This is a test document with some content."
        text2 = "This is a test document with some content."
        text3 = "This is a completely different document."
        
        hash1 = dedup.calculate_simhash(text1)
        hash2 = dedup.calculate_simhash(text2)
        hash3 = dedup.calculate_simhash(text3)
        
        # Identical texts should have same hash
        assert hash1 == hash2
        
        # Different texts should have different hashes
        assert hash1 != hash3
    
    def test_similarity_detection(self):
        """Test similarity detection"""
        dedup = Deduplicator(threshold=3)
        
        # Very similar texts
        text1 = "The quick brown fox jumps over the lazy dog."
        text2 = "The quick brown fox jumped over the lazy dog."
        
        hash1 = dedup.calculate_simhash(text1)
        hash2 = dedup.calculate_simhash(text2)
        
        assert dedup.is_duplicate(hash1, hash2) is True
        
        # Very different texts
        text3 = "Python is a programming language."
        hash3 = dedup.calculate_simhash(text3)
        
        assert dedup.is_duplicate(hash1, hash3) is False
    
    def test_add_and_check(self):
        """Test adding and checking for duplicates"""
        dedup = Deduplicator(threshold=3)
        
        # Add first document
        text1 = "This is the first document."
        hash1 = dedup.calculate_simhash(text1)
        is_dup1 = dedup.add_if_unique(hash1, "doc1")
        assert is_dup1 is False  # Not a duplicate
        
        # Add similar document
        text2 = "This is the first document!"  # Very similar
        hash2 = dedup.calculate_simhash(text2)
        is_dup2 = dedup.add_if_unique(hash2, "doc2")
        assert is_dup2 is True  # Should be detected as duplicate
        
        # Add different document
        text3 = "Completely different content here."
        hash3 = dedup.calculate_simhash(text3)
        is_dup3 = dedup.add_if_unique(hash3, "doc3")
        assert is_dup3 is False  # Not a duplicate
    
    def test_threshold_adjustment(self):
        """Test different threshold values"""
        # Strict threshold (1)
        strict_dedup = Deduplicator(threshold=1)
        
        text1 = "The quick brown fox"
        text2 = "The quick brown foxes"  # One character difference
        
        hash1 = strict_dedup.calculate_simhash(text1)
        hash2 = strict_dedup.calculate_simhash(text2)
        
        # With strict threshold, might not be considered duplicate
        is_dup_strict = strict_dedup.is_duplicate(hash1, hash2)
        
        # Loose threshold (10)
        loose_dedup = Deduplicator(threshold=10)
        is_dup_loose = loose_dedup.is_duplicate(hash1, hash2)
        
        # Loose threshold should be more likely to consider as duplicate
        assert is_dup_loose is True


def run_all_tests():
    """Run all unit tests"""
    pytest.main([__file__, "-v"])


if __name__ == "__main__":
    run_all_tests()