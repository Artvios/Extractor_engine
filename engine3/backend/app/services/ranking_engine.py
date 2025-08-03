"""URL ranking and filtering engine based on relevance signals"""

import re
import csv
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from .search_service import SearchResult
from ..utils.logging import broadcast_log
from ..utils.metrics import record_metric


@dataclass
class RankedURL:
    """URL with ranking score and metadata"""
    url: str
    title: str
    snippet: str
    score: float
    signals: Dict[str, float] = field(default_factory=dict)
    tags: List[str] = field(default_factory=list)
    

@dataclass
class TagRule:
    """Company/topic tag detection rule"""
    tag: str
    synonyms: List[str]
    regex_pattern: Optional[str]
    scope: str  # 'url', 'title', 'snippet', 'all'
    

class RankingEngine:
    """Ranks and filters URLs based on relevance signals"""
    
    def __init__(self, tag_groups_path: str = None, ranking_config: Dict[str, Any] = None):
        self.ranking_config = ranking_config or {}
        
        # Load tag rules
        self.tag_rules = self._load_tag_rules(tag_groups_path)
        
        # Ranking weights
        self.weights = self.ranking_config.get('weights', {
            'keyword_match': 0.3,
            'company_tag': 0.25,
            'domain_authority': 0.2,
            'position_boost': 0.15,
            'url_pattern': 0.1
        })
        
        # Filtering thresholds
        self.min_score = self.ranking_config.get('min_score', 0.3)
        self.max_results = self.ranking_config.get('max_results', 100)
        
        # Domain patterns for authority scoring
        self.authority_domains = {
            'high': ['glassdoor.com', 'leetcode.com', 'github.com', 'stackoverflow.com'],
            'medium': ['reddit.com', 'quora.com', 'medium.com'],
            'low': ['blogspot.com', 'wordpress.com']
        }
        
        # URL patterns that indicate relevant content
        self.relevant_patterns = [
            r'interview',
            r'quant',
            r'quantitative',
            r'trading',
            r'finance',
            r'algorithm',
            r'面试',
            r'量化'
        ]
        
    def _load_tag_rules(self, tag_groups_path: str) -> List[TagRule]:
        """Load tag detection rules from CSV"""
        rules = []
        
        if tag_groups_path and Path(tag_groups_path).exists():
            with open(tag_groups_path, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    if row.get('tag'):
                        rule = TagRule(
                            tag=row['tag'],
                            synonyms=[s.strip() for s in row.get('synonyms', '').split(',') if s.strip()],
                            regex_pattern=row.get('regex'),
                            scope=row.get('scope', 'all')
                        )
                        rules.append(rule)
        
        return rules
    
    def _calculate_keyword_match(self, result: SearchResult, keywords: List[str]) -> float:
        """Calculate keyword matching score"""
        text = f"{result.title} {result.snippet}".lower()
        matches = 0
        
        for keyword in keywords:
            if keyword.lower() in text:
                matches += 1
        
        return matches / len(keywords) if keywords else 0.5
    
    def _detect_tags(self, result: SearchResult) -> List[str]:
        """Detect company/topic tags in the result"""
        detected_tags = []
        
        for rule in self.tag_rules:
            # Determine text to search based on scope
            if rule.scope == 'url':
                text = result.url
            elif rule.scope == 'title':
                text = result.title
            elif rule.scope == 'snippet':
                text = result.snippet
            else:  # 'all'
                text = f"{result.url} {result.title} {result.snippet}"
            
            text = text.lower()
            
            # Check direct tag match
            if rule.tag.lower() in text:
                detected_tags.append(rule.tag)
                continue
            
            # Check synonyms
            for synonym in rule.synonyms:
                if synonym.lower() in text:
                    detected_tags.append(rule.tag)
                    break
            
            # Check regex pattern
            if rule.regex_pattern:
                try:
                    if re.search(rule.regex_pattern, text, re.IGNORECASE):
                        detected_tags.append(rule.tag)
                except re.error:
                    pass
        
        return list(set(detected_tags))
    
    def _calculate_domain_authority(self, url: str) -> float:
        """Calculate domain authority score"""
        domain = urlparse(url).netloc.lower()
        
        for level, domains in self.authority_domains.items():
            for auth_domain in domains:
                if auth_domain in domain:
                    if level == 'high':
                        return 1.0
                    elif level == 'medium':
                        return 0.7
                    else:
                        return 0.4
        
        return 0.5  # Default for unknown domains
    
    def _calculate_url_pattern_score(self, url: str) -> float:
        """Calculate score based on URL patterns"""
        url_lower = url.lower()
        
        for pattern in self.relevant_patterns:
            if re.search(pattern, url_lower):
                return 1.0
        
        return 0.0
    
    def _calculate_position_boost(self, position: int) -> float:
        """Calculate boost based on search result position"""
        if position <= 3:
            return 1.0
        elif position <= 10:
            return 0.8
        elif position <= 20:
            return 0.6
        else:
            return 0.4
    
    def rank_single_result(self, result: SearchResult, keywords: List[str] = None) -> RankedURL:
        """Calculate ranking score for a single result"""
        keywords = keywords or ['quant', 'interview', 'quantitative', '量化', '面试']
        
        # Calculate individual signals
        signals = {
            'keyword_match': self._calculate_keyword_match(result, keywords),
            'company_tag': 1.0 if self._detect_tags(result) else 0.0,
            'domain_authority': self._calculate_domain_authority(result.url),
            'position_boost': self._calculate_position_boost(result.position),
            'url_pattern': self._calculate_url_pattern_score(result.url)
        }
        
        # Calculate weighted score
        total_score = sum(
            signals[signal] * self.weights.get(signal, 0)
            for signal in signals
        )
        
        # Detect tags
        tags = self._detect_tags(result)
        
        return RankedURL(
            url=result.url,
            title=result.title,
            snippet=result.snippet,
            score=total_score,
            signals=signals,
            tags=tags
        )
    
    async def rank_urls(self, run_id: str, results: List[SearchResult], keywords: List[str] = None) -> List[RankedURL]:
        """Rank and filter a list of search results"""
        await broadcast_log(
            run_id,
            f"Starting ranking of {len(results)} URLs",
            "INFO"
        )
        
        # Rank all results
        ranked_urls = [
            self.rank_single_result(result, keywords)
            for result in results
        ]
        
        # Sort by score
        ranked_urls.sort(key=lambda x: x.score, reverse=True)
        
        # Filter by minimum score
        filtered_urls = [
            url for url in ranked_urls
            if url.score >= self.min_score
        ]
        
        # Limit results
        final_urls = filtered_urls[:self.max_results]
        
        # Record metrics
        await record_metric(
            run_id,
            'url_ranking',
            'filtered_count',
            len(final_urls),
            {
                'total_input': len(results),
                'above_threshold': len(filtered_urls),
                'avg_score': sum(u.score for u in final_urls) / len(final_urls) if final_urls else 0
            }
        )
        
        # Log score distribution
        score_ranges = {
            'high': sum(1 for u in final_urls if u.score >= 0.7),
            'medium': sum(1 for u in final_urls if 0.4 <= u.score < 0.7),
            'low': sum(1 for u in final_urls if u.score < 0.4)
        }
        
        await broadcast_log(
            run_id,
            f"Ranking complete: {len(final_urls)} URLs selected. Score distribution: {score_ranges}",
            "INFO"
        )
        
        return final_urls