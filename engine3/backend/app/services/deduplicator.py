"""Deduplication service using SimHash for near-duplicate detection"""

import hashlib
from typing import List, Dict, Any, Set, Tuple, Optional
from dataclasses import dataclass
from collections import defaultdict

from ..models.phase3_config import DeduplicationConfig
from ..utils.logging import broadcast_log


@dataclass
class DuplicateGroup:
    """Group of duplicate/near-duplicate records"""
    representative: Dict[str, Any]
    duplicates: List[Dict[str, Any]]
    simhash: int


class Deduplicator:
    """SimHash-based deduplication service"""
    
    def __init__(self, config: DeduplicationConfig):
        self.config = config
        self.hash_bits = 64  # 64-bit SimHash
        
    def _tokenize(self, text: str) -> List[str]:
        """Simple tokenization for SimHash"""
        # Convert to lowercase and split on non-alphanumeric
        import re
        text = text.lower()
        tokens = re.findall(r'\w+', text)
        
        # Generate shingles (n-grams) for better similarity detection
        shingles = []
        n = 3  # 3-gram shingles
        
        for i in range(len(tokens) - n + 1):
            shingle = ' '.join(tokens[i:i + n])
            shingles.append(shingle)
        
        # Also include individual tokens
        shingles.extend(tokens)
        
        return shingles
    
    def _hash_token(self, token: str) -> int:
        """Generate hash for a token"""
        return int(hashlib.md5(token.encode()).hexdigest(), 16)
    
    def compute_simhash(self, text: str) -> int:
        """
        Compute SimHash for text
        
        SimHash algorithm:
        1. Tokenize text
        2. Hash each token
        3. For each bit position in hash:
           - If bit is 1, add weight
           - If bit is 0, subtract weight
        4. If final weight > 0, set bit to 1, else 0
        """
        if not text:
            return 0
        
        tokens = self._tokenize(text)
        if not tokens:
            return 0
        
        # Initialize bit weights
        bit_weights = [0] * self.hash_bits
        
        for token in tokens:
            token_hash = self._hash_token(token)
            
            # Update bit weights based on token hash
            for i in range(self.hash_bits):
                if token_hash & (1 << i):
                    bit_weights[i] += 1
                else:
                    bit_weights[i] -= 1
        
        # Construct final SimHash
        simhash = 0
        for i in range(self.hash_bits):
            if bit_weights[i] > 0:
                simhash |= (1 << i)
        
        return simhash
    
    def hamming_distance(self, hash1: int, hash2: int) -> int:
        """Calculate Hamming distance between two hashes"""
        # XOR to find differing bits, then count them
        diff = hash1 ^ hash2
        
        # Count set bits (Brian Kernighan's algorithm)
        count = 0
        while diff:
            diff &= diff - 1
            count += 1
        
        return count
    
    def _extract_text_for_comparison(
        self,
        record: Dict[str, Any],
        fields: List[str]
    ) -> str:
        """Extract text from record fields for comparison"""
        text_parts = []
        
        for field in fields:
            if field in record:
                value = record[field]
                if isinstance(value, str):
                    text_parts.append(value)
                elif isinstance(value, list):
                    # Join list items
                    text_parts.extend(str(item) for item in value)
                else:
                    text_parts.append(str(value))
        
        return ' '.join(text_parts)
    
    async def deduplicate_records(
        self,
        run_id: str,
        records: List[Dict[str, Any]],
        group_by: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Deduplicate records using SimHash
        
        Args:
            run_id: Run identifier
            records: Records to deduplicate
            group_by: Optional field to group by before deduplication
            
        Returns:
            Deduplicated records
        """
        if not self.config.enabled or not records:
            return records
        
        await broadcast_log(
            run_id,
            f"Starting deduplication of {len(records)} records",
            "INFO"
        )
        
        # Group records if specified
        groups = defaultdict(list)
        if group_by:
            for record in records:
                key = record.get(group_by, "default")
                groups[key].append(record)
        else:
            groups["all"] = records
        
        # Deduplicate within each group
        deduplicated = []
        total_duplicates = 0
        
        for group_key, group_records in groups.items():
            # Compute SimHash for each record
            hashed_records = []
            for record in group_records:
                text = self._extract_text_for_comparison(
                    record,
                    self.config.fields_to_compare
                )
                simhash = self.compute_simhash(text)
                hashed_records.append((record, simhash))
            
            # Find near-duplicates
            unique_records = []
            seen_hashes = {}  # simhash -> record index
            
            for record, simhash in hashed_records:
                is_duplicate = False
                
                # Check against seen hashes
                for seen_hash, seen_idx in seen_hashes.items():
                    distance = self.hamming_distance(simhash, seen_hash)
                    
                    if distance <= self.config.simhash_threshold:
                        # Near-duplicate found
                        is_duplicate = True
                        
                        # Keep the better quality record (e.g., longer text)
                        existing_record = unique_records[seen_idx]
                        existing_text = self._extract_text_for_comparison(
                            existing_record,
                            self.config.fields_to_compare
                        )
                        new_text = self._extract_text_for_comparison(
                            record,
                            self.config.fields_to_compare
                        )
                        
                        if len(new_text) > len(existing_text):
                            # Replace with better quality record
                            unique_records[seen_idx] = record
                            
                        break
                
                if not is_duplicate:
                    # Add as unique
                    seen_hashes[simhash] = len(unique_records)
                    unique_records.append(record)
                else:
                    total_duplicates += 1
            
            deduplicated.extend(unique_records)
        
        await broadcast_log(
            run_id,
            f"Deduplication complete: {len(records)} → {len(deduplicated)} "
            f"({total_duplicates} duplicates removed)",
            "INFO"
        )
        
        return deduplicated
    
    async def find_duplicate_groups(
        self,
        run_id: str,
        records: List[Dict[str, Any]]
    ) -> List[DuplicateGroup]:
        """
        Find groups of duplicate/near-duplicate records
        
        Args:
            run_id: Run identifier
            records: Records to analyze
            
        Returns:
            List of duplicate groups
        """
        if not records:
            return []
        
        # Compute SimHash for each record
        hashed_records = []
        for record in records:
            text = self._extract_text_for_comparison(
                record,
                self.config.fields_to_compare
            )
            simhash = self.compute_simhash(text)
            hashed_records.append((record, simhash))
        
        # Build duplicate groups
        groups = []
        processed = set()
        
        for i, (record1, hash1) in enumerate(hashed_records):
            if i in processed:
                continue
                
            # Find all near-duplicates
            group_records = [record1]
            group_indices = {i}
            
            for j, (record2, hash2) in enumerate(hashed_records):
                if j <= i or j in processed:
                    continue
                    
                distance = self.hamming_distance(hash1, hash2)
                if distance <= self.config.simhash_threshold:
                    group_records.append(record2)
                    group_indices.add(j)
            
            if len(group_records) > 1:
                # Create duplicate group
                groups.append(DuplicateGroup(
                    representative=record1,
                    duplicates=group_records[1:],
                    simhash=hash1
                ))
                
                processed.update(group_indices)
        
        await broadcast_log(
            run_id,
            f"Found {len(groups)} duplicate groups",
            "INFO"
        )
        
        return groups
    
    def merge_duplicate_records(
        self,
        records: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Merge multiple duplicate records into one
        
        Strategy: Take non-empty values, preferring longer text
        """
        if not records:
            return {}
        
        if len(records) == 1:
            return records[0].copy()
        
        # Start with first record
        merged = records[0].copy()
        
        # Merge fields from other records
        for record in records[1:]:
            for field, value in record.items():
                if field not in merged or not merged[field]:
                    # Field missing or empty in merged
                    merged[field] = value
                elif isinstance(value, str) and isinstance(merged[field], str):
                    # Both are strings, keep longer one
                    if len(value) > len(merged[field]):
                        merged[field] = value
                elif isinstance(value, list) and isinstance(merged[field], list):
                    # Both are lists, merge unique items
                    merged[field] = list(set(merged[field] + value))
        
        return merged