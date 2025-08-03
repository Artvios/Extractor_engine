"""Text chunking service for intelligent content splitting"""

import re
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass
import tiktoken

from ..models.phase3_config import ChunkingConfig
from ..utils.logging import broadcast_log


@dataclass
class TextChunk:
    """A chunk of text with metadata"""
    text: str
    start_index: int
    end_index: int
    tokens: int
    metadata: Dict[str, Any] = None


class TextChunker:
    """Intelligent text chunking service"""
    
    def __init__(self, config: ChunkingConfig):
        self.config = config
        
        # Initialize tokenizer (using tiktoken for OpenAI compatibility)
        try:
            self.tokenizer = tiktoken.get_encoding("cl100k_base")
        except:
            # Fallback to approximate token counting
            self.tokenizer = None
    
    def count_tokens(self, text: str) -> int:
        """Count tokens in text"""
        if self.tokenizer:
            return len(self.tokenizer.encode(text))
        else:
            # Approximate: 1 token ≈ 4 characters
            return len(text) // 4
    
    async def chunk_text(
        self,
        run_id: str,
        text: str,
        preserve_patterns: Optional[List[str]] = None
    ) -> List[TextChunk]:
        """
        Split text into chunks while preserving semantic units
        
        Args:
            run_id: Run identifier
            text: Text to chunk
            preserve_patterns: Additional patterns to keep together
            
        Returns:
            List of text chunks
        """
        if not text:
            return []
        
        # Combine default and custom preserve patterns
        patterns = self.config.preserve_patterns + (preserve_patterns or [])
        
        # Find regions that must be kept together
        protected_regions = self._find_protected_regions(text, patterns)
        
        # Split text using hierarchical separators
        chunks = await self._hierarchical_split(
            run_id,
            text,
            protected_regions
        )
        
        await broadcast_log(
            run_id,
            f"Split text into {len(chunks)} chunks",
            "INFO"
        )
        
        return chunks
    
    def _find_protected_regions(
        self,
        text: str,
        patterns: List[str]
    ) -> List[Tuple[int, int]]:
        """Find text regions that should not be split"""
        regions = []
        
        for pattern in patterns:
            try:
                for match in re.finditer(pattern, text, re.DOTALL | re.IGNORECASE):
                    regions.append((match.start(), match.end()))
            except re.error:
                # Skip invalid patterns
                continue
        
        # Merge overlapping regions
        if regions:
            regions.sort()
            merged = [regions[0]]
            
            for start, end in regions[1:]:
                last_start, last_end = merged[-1]
                if start <= last_end:
                    # Overlapping, merge
                    merged[-1] = (last_start, max(end, last_end))
                else:
                    # Non-overlapping, add new
                    merged.append((start, end))
            
            regions = merged
        
        return regions
    
    async def _hierarchical_split(
        self,
        run_id: str,
        text: str,
        protected_regions: List[Tuple[int, int]]
    ) -> List[TextChunk]:
        """Split text using hierarchical separators"""
        chunks = []
        
        # Start with the whole text
        segments = [(text, 0)]
        
        # Apply separators in order
        for separator in self.config.separators:
            new_segments = []
            
            for segment_text, offset in segments:
                # Check if segment is small enough
                if self.count_tokens(segment_text) <= self.config.chunk_size:
                    new_segments.append((segment_text, offset))
                    continue
                
                # Try to split by separator
                parts = segment_text.split(separator)
                if len(parts) == 1:
                    # Separator not found, keep segment
                    new_segments.append((segment_text, offset))
                    continue
                
                # Reconstruct segments with separator
                current_offset = offset
                for i, part in enumerate(parts):
                    if i > 0:
                        # Add separator back (except for first part)
                        part = separator + part
                    
                    if part:  # Skip empty parts
                        new_segments.append((part, current_offset))
                        current_offset += len(part)
            
            segments = new_segments
        
        # Convert segments to chunks, respecting size limits
        current_chunk = ""
        current_start = 0
        current_tokens = 0
        
        for segment_text, offset in segments:
            segment_tokens = self.count_tokens(segment_text)
            
            # Check if segment is protected
            is_protected = any(
                offset >= start and offset + len(segment_text) <= end
                for start, end in protected_regions
            )
            
            if is_protected and current_chunk:
                # Save current chunk before protected segment
                chunks.append(TextChunk(
                    text=current_chunk,
                    start_index=current_start,
                    end_index=offset,
                    tokens=current_tokens
                ))
                current_chunk = ""
                current_tokens = 0
                current_start = offset
            
            # Check if adding segment exceeds chunk size
            if current_tokens + segment_tokens > self.config.chunk_size and current_chunk:
                # Save current chunk
                chunks.append(TextChunk(
                    text=current_chunk,
                    start_index=current_start,
                    end_index=offset,
                    tokens=current_tokens
                ))
                
                # Handle overlap
                if self.config.overlap > 0:
                    # Take last N tokens from current chunk
                    overlap_text = self._get_overlap_text(current_chunk)
                    current_chunk = overlap_text + segment_text
                    current_tokens = self.count_tokens(current_chunk)
                else:
                    current_chunk = segment_text
                    current_tokens = segment_tokens
                
                current_start = offset
            else:
                # Add to current chunk
                current_chunk += segment_text
                current_tokens += segment_tokens
        
        # Add final chunk
        if current_chunk:
            chunks.append(TextChunk(
                text=current_chunk,
                start_index=current_start,
                end_index=len(text),
                tokens=current_tokens
            ))
        
        return chunks
    
    def _get_overlap_text(self, text: str) -> str:
        """Get overlap text from end of chunk"""
        if not text or self.config.overlap <= 0:
            return ""
        
        # Find a good break point for overlap
        target_tokens = self.config.overlap
        
        # Try to break at sentence boundary
        sentences = text.split('. ')
        if len(sentences) > 1:
            # Take last complete sentence(s)
            overlap_text = ""
            for sentence in reversed(sentences):
                candidate = sentence + ". " + overlap_text
                if self.count_tokens(candidate) <= target_tokens:
                    overlap_text = candidate
                else:
                    break
            
            if overlap_text:
                return overlap_text.strip()
        
        # Fallback: take last N characters (approximate)
        char_count = target_tokens * 4  # Rough approximation
        return text[-char_count:] if len(text) > char_count else text
    
    async def extract_by_selector(
        self,
        run_id: str,
        text: str,
        selector: str,
        selector_type: str = "regex"
    ) -> List[str]:
        """
        Extract text segments matching selector
        
        Args:
            run_id: Run identifier
            text: Source text
            selector: Regex or CSS selector
            selector_type: Type of selector (regex, css)
            
        Returns:
            List of matching text segments
        """
        segments = []
        
        if selector_type == "regex":
            try:
                pattern = re.compile(selector, re.MULTILINE | re.DOTALL)
                for match in pattern.finditer(text):
                    segments.append(match.group(0))
            except re.error as e:
                await broadcast_log(
                    run_id,
                    f"Invalid regex selector: {selector} - {str(e)}",
                    "ERROR"
                )
        
        elif selector_type == "css":
            # CSS selector would require HTML parsing
            # For markdown, we can simulate with patterns
            await broadcast_log(
                run_id,
                "CSS selectors not fully implemented for markdown",
                "WARNING"
            )
            
            # Simple markdown heading selector simulation
            if selector.startswith("h") and selector[1:].isdigit():
                level = int(selector[1:])
                pattern = f"^{'#' * level} (.+)$"
                try:
                    for match in re.finditer(pattern, text, re.MULTILINE):
                        segments.append(match.group(0))
                except:
                    pass
        
        await broadcast_log(
            run_id,
            f"Extracted {len(segments)} segments using {selector_type} selector",
            "INFO"
        )
        
        return segments
    
    def merge_chunks(self, chunks: List[TextChunk], max_tokens: int) -> List[TextChunk]:
        """
        Merge small chunks together up to max_tokens
        
        Args:
            chunks: List of chunks to merge
            max_tokens: Maximum tokens per merged chunk
            
        Returns:
            List of merged chunks
        """
        if not chunks:
            return []
        
        merged = []
        current_text = ""
        current_tokens = 0
        current_start = chunks[0].start_index
        
        for chunk in chunks:
            if current_tokens + chunk.tokens <= max_tokens:
                # Add to current merged chunk
                current_text += chunk.text
                current_tokens += chunk.tokens
            else:
                # Save current and start new
                if current_text:
                    merged.append(TextChunk(
                        text=current_text,
                        start_index=current_start,
                        end_index=chunk.start_index,
                        tokens=current_tokens
                    ))
                
                current_text = chunk.text
                current_tokens = chunk.tokens
                current_start = chunk.start_index
        
        # Add final merged chunk
        if current_text:
            merged.append(TextChunk(
                text=current_text,
                start_index=current_start,
                end_index=chunks[-1].end_index,
                tokens=current_tokens
            ))
        
        return merged