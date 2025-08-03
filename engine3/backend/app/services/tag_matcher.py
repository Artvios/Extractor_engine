"""Tag matching service for multi-level tagging"""

import re
import csv
from typing import List, Dict, Any, Optional, Set
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from ..models.phase3_config import TagScope, TagGroupConfig
from ..utils.logging import broadcast_log


@dataclass
class TagRule:
    """Single tag matching rule"""
    tag: str
    synonyms: List[str]
    regex_pattern: Optional[str]
    scope: TagScope
    

@dataclass
class TagMatch:
    """Result of tag matching"""
    tag: str
    scope: TagScope
    confidence: float = 1.0
    source: str = ""  # What triggered the match


class TagMatcher:
    """Multi-level tag matching service"""
    
    def __init__(self, tag_groups: List[TagGroupConfig]):
        self.tag_groups = {tg.name: tg for tg in tag_groups}
        self.rules_by_group: Dict[str, List[TagRule]] = {}
        self._load_all_rules()
    
    def _load_all_rules(self):
        """Load tag rules from all configured CSV files"""
        for group_name, config in self.tag_groups.items():
            if config.enabled:
                rules = self._load_tag_rules(config.file_path, config.case_sensitive)
                self.rules_by_group[group_name] = rules
    
    def _load_tag_rules(self, csv_path: str, case_sensitive: bool) -> List[TagRule]:
        """Load tag rules from a CSV file"""
        rules = []
        path = Path(csv_path)
        
        if not path.exists():
            return rules
        
        try:
            with open(path, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                
                for row in reader:
                    # Parse tag definition
                    tag = row.get('tag', '').strip()
                    if not tag:
                        continue
                    
                    # Parse synonyms
                    synonyms = [
                        s.strip() 
                        for s in row.get('synonyms', '').split(',') 
                        if s.strip()
                    ]
                    
                    # Parse regex pattern
                    regex_pattern = row.get('regex', '').strip() or None
                    
                    # Parse scope
                    scope_str = row.get('scope', 'all').lower()
                    if scope_str == 'url':
                        scope = TagScope.URL
                    elif scope_str == 'page':
                        scope = TagScope.PAGE
                    elif scope_str == 'record':
                        scope = TagScope.RECORD
                    else:
                        scope = TagScope.ALL
                    
                    # Adjust for case sensitivity
                    if not case_sensitive:
                        tag = tag.lower()
                        synonyms = [s.lower() for s in synonyms]
                    
                    rules.append(TagRule(
                        tag=tag,
                        synonyms=synonyms,
                        regex_pattern=regex_pattern,
                        scope=scope
                    ))
                    
        except Exception as e:
            # Log error but don't fail
            pass
        
        return rules
    
    async def match_url_tags(
        self,
        run_id: str,
        url: str,
        tag_groups: Optional[List[str]] = None
    ) -> Dict[str, List[str]]:
        """
        Match tags against URL
        
        Args:
            run_id: Run identifier
            url: URL to match against
            tag_groups: Specific groups to check (None = all)
            
        Returns:
            Dict of group_name -> list of matched tags
        """
        matches = {}
        groups_to_check = tag_groups or list(self.rules_by_group.keys())
        
        # Parse URL components
        parsed = urlparse(url)
        url_text = url.lower()
        domain = parsed.netloc.lower()
        path = parsed.path.lower()
        
        for group_name in groups_to_check:
            if group_name not in self.rules_by_group:
                continue
                
            group_matches = set()
            
            for rule in self.rules_by_group[group_name]:
                # Skip if not URL scope
                if rule.scope not in [TagScope.URL, TagScope.ALL]:
                    continue
                
                # Check direct tag match in URL
                if rule.tag.lower() in url_text:
                    group_matches.add(rule.tag)
                    continue
                
                # Check synonyms
                for synonym in rule.synonyms:
                    if synonym.lower() in url_text:
                        group_matches.add(rule.tag)
                        break
                
                # Check regex pattern
                if rule.regex_pattern:
                    try:
                        flags = 0 if self.tag_groups[group_name].case_sensitive else re.IGNORECASE
                        if re.search(rule.regex_pattern, url, flags):
                            group_matches.add(rule.tag)
                    except:
                        pass
            
            if group_matches:
                matches[group_name] = sorted(list(group_matches))
        
        total_tags = sum(len(tags) for tags in matches.values())
        if total_tags > 0:
            await broadcast_log(
                run_id,
                f"Found {total_tags} URL tags for {url[:50]}...",
                "INFO"
            )
        
        return matches
    
    async def match_content_tags(
        self,
        run_id: str,
        content: str,
        scope: TagScope,
        tag_groups: Optional[List[str]] = None
    ) -> Dict[str, List[str]]:
        """
        Match tags against content
        
        Args:
            run_id: Run identifier
            content: Text content to match against
            scope: Tag scope (PAGE or RECORD)
            tag_groups: Specific groups to check (None = all)
            
        Returns:
            Dict of group_name -> list of matched tags
        """
        matches = {}
        groups_to_check = tag_groups or list(self.rules_by_group.keys())
        
        # Prepare content for matching
        content_lower = content.lower() if content else ""
        
        for group_name in groups_to_check:
            if group_name not in self.rules_by_group:
                continue
            
            group_matches = set()
            case_sensitive = self.tag_groups[group_name].case_sensitive
            
            for rule in self.rules_by_group[group_name]:
                # Skip if wrong scope
                if rule.scope not in [scope, TagScope.ALL]:
                    continue
                
                # Prepare search text
                search_text = content if case_sensitive else content_lower
                tag_to_find = rule.tag if case_sensitive else rule.tag.lower()
                
                # Check direct tag match
                if self._word_match(tag_to_find, search_text):
                    group_matches.add(rule.tag)
                    continue
                
                # Check synonyms
                for synonym in rule.synonyms:
                    synonym_to_find = synonym if case_sensitive else synonym.lower()
                    if self._word_match(synonym_to_find, search_text):
                        group_matches.add(rule.tag)
                        break
                
                # Check regex pattern
                if rule.regex_pattern:
                    try:
                        flags = 0 if case_sensitive else re.IGNORECASE
                        if re.search(rule.regex_pattern, content, flags):
                            group_matches.add(rule.tag)
                    except:
                        pass
            
            if group_matches:
                matches[group_name] = sorted(list(group_matches))
        
        return matches
    
    def _word_match(self, word: str, text: str) -> bool:
        """Check if word appears as a whole word in text"""
        # Use word boundaries for more accurate matching
        pattern = r'\b' + re.escape(word) + r'\b'
        return bool(re.search(pattern, text, re.IGNORECASE))
    
    async def match_all_scopes(
        self,
        run_id: str,
        url: str,
        page_content: str,
        record_content: Optional[str] = None,
        tag_groups: Optional[List[str]] = None
    ) -> Dict[str, Dict[str, List[str]]]:
        """
        Match tags at all scopes
        
        Args:
            run_id: Run identifier
            url: URL to match
            page_content: Full page content
            record_content: Specific record content (if applicable)
            tag_groups: Groups to check
            
        Returns:
            Nested dict: scope -> group -> tags
        """
        results = {}
        
        # URL-level tags
        url_tags = await self.match_url_tags(run_id, url, tag_groups)
        if url_tags:
            results['url'] = url_tags
        
        # Page-level tags
        if page_content:
            page_tags = await self.match_content_tags(
                run_id, 
                page_content, 
                TagScope.PAGE, 
                tag_groups
            )
            if page_tags:
                results['page'] = page_tags
        
        # Record-level tags
        if record_content:
            record_tags = await self.match_content_tags(
                run_id,
                record_content,
                TagScope.RECORD,
                tag_groups
            )
            if record_tags:
                results['record'] = record_tags
        
        return results
    
    def merge_tags(
        self,
        tag_results: Dict[str, Dict[str, List[str]]]
    ) -> Dict[str, List[str]]:
        """
        Merge tags from all scopes into a single dict
        
        Args:
            tag_results: Nested dict from match_all_scopes
            
        Returns:
            Flat dict: group -> unique tags
        """
        merged = {}
        
        # Collect all groups
        all_groups = set()
        for scope_tags in tag_results.values():
            all_groups.update(scope_tags.keys())
        
        # Merge tags for each group
        for group in all_groups:
            group_tags = set()
            
            for scope_tags in tag_results.values():
                if group in scope_tags:
                    group_tags.update(scope_tags[group])
            
            if group_tags:
                merged[group] = sorted(list(group_tags))
        
        return merged
    
    async def reload_rules(self, run_id: str):
        """Reload tag rules from CSV files"""
        await broadcast_log(run_id, "Reloading tag rules", "INFO")
        
        self.rules_by_group.clear()
        self._load_all_rules()
        
        total_rules = sum(len(rules) for rules in self.rules_by_group.values())
        await broadcast_log(
            run_id,
            f"Loaded {total_rules} tag rules from {len(self.rules_by_group)} groups",
            "INFO"
        )
    
    def get_all_tags(self, group_name: Optional[str] = None) -> List[str]:
        """Get all available tags, optionally filtered by group"""
        tags = set()
        
        if group_name:
            if group_name in self.rules_by_group:
                for rule in self.rules_by_group[group_name]:
                    tags.add(rule.tag)
        else:
            for rules in self.rules_by_group.values():
                for rule in rules:
                    tags.add(rule.tag)
        
        return sorted(list(tags))