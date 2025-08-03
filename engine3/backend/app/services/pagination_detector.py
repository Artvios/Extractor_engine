"""Pagination detection service with multiple strategies"""

import re
import asyncio
from typing import List, Dict, Any, Optional, Set, Tuple
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse
from dataclasses import dataclass
import httpx
from bs4 import BeautifulSoup
import xml.etree.ElementTree as ET

from ..models.phase2_config import PaginationConfig, PaginationStrategy
from ..utils.logging import broadcast_log
from ..utils.metrics import record_metric


@dataclass
class PaginationResult:
    """Result of pagination detection"""
    strategy: str
    found_urls: List[str]
    needs_javascript: bool = False
    confidence: float = 1.0
    metadata: Dict[str, Any] = None


class PaginationDetector:
    """Detects pagination patterns in web pages"""
    
    def __init__(self, config: PaginationConfig):
        self.config = config
        self.strategies = self._sort_strategies()
        
    def _sort_strategies(self) -> List[Tuple[str, PaginationStrategy]]:
        """Sort strategies by priority (lower number = higher priority)"""
        items = [
            (name, strategy)
            for name, strategy in self.config.strategies.items()
            if strategy.enabled
        ]
        return sorted(items, key=lambda x: x[1].priority)
    
    async def detect_pagination(
        self,
        run_id: str,
        url: str,
        html: Optional[str] = None,
        existing_urls: Set[str] = None
    ) -> PaginationResult:
        """
        Detect pagination using multiple strategies
        
        Args:
            run_id: Run identifier
            url: Base URL to check
            html: HTML content (if already fetched)
            existing_urls: URLs already discovered
            
        Returns:
            PaginationResult with discovered URLs
        """
        existing_urls = existing_urls or set()
        
        await broadcast_log(
            run_id,
            f"Detecting pagination for {url}",
            "INFO"
        )
        
        # Try each strategy in priority order
        for strategy_name, strategy in self.strategies:
            if not strategy.enabled:
                continue
                
            try:
                if strategy_name == "sitemap":
                    result = await self._detect_sitemap(url, strategy)
                elif strategy_name == "json_ld":
                    result = await self._detect_json_ld(url, html, strategy)
                elif strategy_name == "rel_next":
                    result = await self._detect_rel_next(url, html, strategy)
                elif strategy_name == "numeric_anchors":
                    result = await self._detect_numeric_anchors(url, html, strategy)
                elif strategy_name == "url_template":
                    result = await self._detect_url_template(url, strategy)
                elif strategy_name == "dom_load_more":
                    result = await self._detect_dom_load_more(url, html, strategy)
                else:
                    continue
                
                if result and result.found_urls:
                    # Filter out existing URLs
                    new_urls = [u for u in result.found_urls if u not in existing_urls]
                    
                    if new_urls:
                        await broadcast_log(
                            run_id,
                            f"Found {len(new_urls)} new pages using {strategy_name} strategy",
                            "INFO"
                        )
                        
                        await record_metric(
                            run_id,
                            'pagination_detection',
                            'pages_found',
                            len(new_urls),
                            {'strategy': strategy_name, 'base_url': url[:100]}
                        )
                        
                        result.found_urls = new_urls[:strategy.max_pages]
                        return result
                        
            except Exception as e:
                await broadcast_log(
                    run_id,
                    f"Error in {strategy_name} strategy: {str(e)}",
                    "WARNING"
                )
        
        # No pagination found
        return PaginationResult(
            strategy="none",
            found_urls=[],
            confidence=0.0
        )
    
    async def _detect_sitemap(self, url: str, strategy: PaginationStrategy) -> Optional[PaginationResult]:
        """Strategy 1: Check sitemap.xml and RSS feeds"""
        parsed = urlparse(url)
        base_url = f"{parsed.scheme}://{parsed.netloc}"
        
        # Common sitemap locations
        sitemap_urls = [
            f"{base_url}/sitemap.xml",
            f"{base_url}/sitemap_index.xml",
            f"{base_url}/sitemap.xml.gz",
            f"{base_url}/rss.xml",
            f"{base_url}/feed.xml",
            f"{base_url}/atom.xml"
        ]
        
        found_urls = []
        
        async with httpx.AsyncClient(timeout=10) as client:
            for sitemap_url in sitemap_urls:
                try:
                    response = await client.get(sitemap_url)
                    if response.status_code == 200:
                        # Parse XML
                        root = ET.fromstring(response.text)
                        
                        # Extract URLs from sitemap
                        for elem in root.iter():
                            if elem.tag.endswith('loc'):
                                found_url = elem.text
                                if found_url and self._is_related_url(url, found_url):
                                    found_urls.append(found_url)
                        
                        if found_urls:
                            break
                            
                except:
                    continue
        
        if found_urls:
            return PaginationResult(
                strategy="sitemap",
                found_urls=found_urls[:strategy.max_pages],
                confidence=1.0
            )
        
        return None
    
    async def _detect_json_ld(self, url: str, html: str, strategy: PaginationStrategy) -> Optional[PaginationResult]:
        """Strategy 2: Check JSON-LD structured data for nextPage"""
        if not html:
            return None
            
        soup = BeautifulSoup(html, 'html.parser')
        found_urls = []
        
        # Look for JSON-LD scripts
        for script in soup.find_all('script', type='application/ld+json'):
            try:
                import json
                data = json.loads(script.string)
                
                # Check for pagination properties
                if isinstance(data, dict):
                    # Look for next page
                    if 'nextPage' in data:
                        found_urls.append(data['nextPage'])
                    
                    # Check for ItemList with multiple pages
                    if data.get('@type') == 'ItemList':
                        for item in data.get('itemListElement', []):
                            if 'url' in item:
                                found_urls.append(item['url'])
                                
            except:
                continue
        
        if found_urls:
            return PaginationResult(
                strategy="json_ld",
                found_urls=found_urls[:strategy.max_pages],
                confidence=0.9
            )
        
        return None
    
    async def _detect_rel_next(self, url: str, html: str, strategy: PaginationStrategy) -> Optional[PaginationResult]:
        """Strategy 3: Check for rel='next' links"""
        if not html:
            return None
            
        soup = BeautifulSoup(html, 'html.parser')
        found_urls = []
        
        # Check link tags
        for link in soup.find_all('link', rel='next'):
            href = link.get('href')
            if href:
                full_url = self._make_absolute_url(url, href)
                found_urls.append(full_url)
        
        # Check anchor tags with rel='next'
        for a in soup.find_all('a', rel='next'):
            href = a.get('href')
            if href:
                full_url = self._make_absolute_url(url, href)
                found_urls.append(full_url)
        
        # Also check for common "next" patterns
        for a in soup.find_all('a'):
            text = a.get_text().strip().lower()
            if any(pattern in text for pattern in ['next', 'next page', '»', '→', '下一页']):
                href = a.get('href')
                if href and not href.startswith('#'):
                    full_url = self._make_absolute_url(url, href)
                    found_urls.append(full_url)
        
        if found_urls:
            return PaginationResult(
                strategy="rel_next",
                found_urls=list(set(found_urls))[:strategy.max_pages],
                confidence=0.95
            )
        
        return None
    
    async def _detect_numeric_anchors(self, url: str, html: str, strategy: PaginationStrategy) -> Optional[PaginationResult]:
        """Strategy 4: Detect numeric anchor clusters (1,2,3...)"""
        if not html:
            return None
            
        soup = BeautifulSoup(html, 'html.parser')
        found_urls = []
        
        # Find all anchors with numeric text
        numeric_anchors = []
        for a in soup.find_all('a'):
            text = a.get_text().strip()
            if text.isdigit():
                href = a.get('href')
                if href and not href.startswith('#'):
                    try:
                        page_num = int(text)
                        if 1 <= page_num <= 100:  # Reasonable page range
                            numeric_anchors.append((page_num, href, a))
                    except:
                        pass
        
        # Look for clusters of sequential numbers
        if len(numeric_anchors) >= 3:
            # Sort by page number
            numeric_anchors.sort(key=lambda x: x[0])
            
            # Check if they're sequential
            is_sequential = True
            for i in range(1, len(numeric_anchors)):
                if numeric_anchors[i][0] - numeric_anchors[i-1][0] > 2:
                    is_sequential = False
                    break
            
            if is_sequential:
                # Extract URLs
                for page_num, href, anchor in numeric_anchors:
                    full_url = self._make_absolute_url(url, href)
                    found_urls.append(full_url)
                
                # Try to infer pattern and generate more URLs
                if len(numeric_anchors) >= 2:
                    pattern = self._infer_url_pattern(
                        numeric_anchors[0][1],
                        numeric_anchors[1][1],
                        numeric_anchors[0][0],
                        numeric_anchors[1][0]
                    )
                    
                    if pattern:
                        # Generate additional URLs
                        max_page = min(numeric_anchors[-1][0] + 10, strategy.max_pages)
                        for page in range(numeric_anchors[-1][0] + 1, max_page + 1):
                            generated_url = pattern.replace('{PAGE}', str(page))
                            full_url = self._make_absolute_url(url, generated_url)
                            found_urls.append(full_url)
        
        if found_urls:
            return PaginationResult(
                strategy="numeric_anchors",
                found_urls=list(set(found_urls))[:strategy.max_pages],
                confidence=0.85
            )
        
        return None
    
    async def _detect_url_template(self, url: str, strategy: PaginationStrategy) -> Optional[PaginationResult]:
        """Strategy 5: Try common URL template patterns"""
        parsed = urlparse(url)
        found_urls = []
        
        # Common pagination patterns
        patterns = [
            ('page', 'page={PAGE}'),
            ('p', 'p={PAGE}'),
            ('pageNum', 'pageNum={PAGE}'),
            ('pageNumber', 'pageNumber={PAGE}'),
            ('offset', 'offset={OFFSET}'),
            ('start', 'start={OFFSET}'),
            ('from', 'from={OFFSET}'),
        ]
        
        # Check if URL already has pagination parameter
        query_params = parse_qs(parsed.query)
        
        for param_name, template in patterns:
            if param_name in query_params:
                # URL already has pagination, generate sequence
                try:
                    current_value = int(query_params[param_name][0])
                    
                    # Generate URLs
                    for i in range(1, min(11, strategy.max_pages + 1)):
                        new_params = query_params.copy()
                        
                        if 'OFFSET' in template:
                            # Offset-based pagination
                            new_params[param_name] = [str(i * 20)]  # Assume 20 items per page
                        else:
                            # Page-based pagination
                            new_params[param_name] = [str(i)]
                        
                        new_query = urlencode(new_params, doseq=True)
                        new_url = urlunparse(parsed._replace(query=new_query))
                        found_urls.append(new_url)
                        
                except:
                    continue
                    
                break
        
        # If no existing pagination, try adding common patterns
        if not found_urls:
            for param_name, template in patterns[:4]:  # Try only page-based patterns
                new_params = query_params.copy()
                
                for page in range(2, min(6, strategy.max_pages + 1)):
                    new_params[param_name] = [str(page)]
                    new_query = urlencode(new_params, doseq=True)
                    new_url = urlunparse(parsed._replace(query=new_query))
                    found_urls.append(new_url)
                
                if found_urls:
                    break
        
        if found_urls:
            return PaginationResult(
                strategy="url_template",
                found_urls=found_urls[:strategy.max_pages],
                confidence=0.7
            )
        
        return None
    
    async def _detect_dom_load_more(self, url: str, html: str, strategy: PaginationStrategy) -> Optional[PaginationResult]:
        """Strategy 6: Detect 'Load More' buttons (requires JavaScript)"""
        if not html:
            return None
            
        soup = BeautifulSoup(html, 'html.parser')
        
        # Look for load more indicators
        load_more_patterns = [
            'load more', 'show more', 'view more', 'next results',
            '加载更多', '显示更多', '查看更多'
        ]
        
        for element in soup.find_all(['button', 'a', 'div']):
            text = element.get_text().strip().lower()
            if any(pattern in text for pattern in load_more_patterns):
                # Found load more element
                return PaginationResult(
                    strategy="dom_load_more",
                    found_urls=[],  # URLs will be discovered via JavaScript
                    needs_javascript=True,
                    confidence=0.8,
                    metadata={'element_text': text[:50]}
                )
        
        # Check for infinite scroll indicators
        if soup.find_all(attrs={'data-infinite-scroll': True}) or \
           soup.find_all(class_=re.compile(r'infinite-scroll')):
            return PaginationResult(
                strategy="dom_load_more",
                found_urls=[],
                needs_javascript=True,
                confidence=0.75,
                metadata={'type': 'infinite_scroll'}
            )
        
        return None
    
    def _make_absolute_url(self, base_url: str, relative_url: str) -> str:
        """Convert relative URL to absolute"""
        from urllib.parse import urljoin
        return urljoin(base_url, relative_url)
    
    def _is_related_url(self, base_url: str, check_url: str) -> bool:
        """Check if URL is related to base URL"""
        base_parsed = urlparse(base_url)
        check_parsed = urlparse(check_url)
        
        # Same domain
        if base_parsed.netloc != check_parsed.netloc:
            return False
        
        # Similar path structure
        base_path = base_parsed.path.rstrip('/')
        check_path = check_parsed.path.rstrip('/')
        
        # Check if paths are related
        if base_path in check_path or check_path in base_path:
            return True
        
        # Check if same directory
        base_dir = '/'.join(base_path.split('/')[:-1])
        check_dir = '/'.join(check_path.split('/')[:-1])
        
        return base_dir == check_dir
    
    def _infer_url_pattern(self, url1: str, url2: str, page1: int, page2: int) -> Optional[str]:
        """Infer URL pattern from two examples"""
        # Simple pattern detection
        if str(page1) in url1 and str(page2) in url2:
            # Replace page number with placeholder
            pattern = url1.replace(str(page1), '{PAGE}')
            test = pattern.replace('{PAGE}', str(page2))
            
            if test == url2:
                return pattern
        
        return None
    
    async def calculate_marginal_gain(
        self,
        run_id: str,
        new_urls: List[str],
        existing_content_hashes: Set[str]
    ) -> float:
        """
        Calculate marginal gain of new URLs
        
        Returns:
            Percentage of truly new content (0.0 to 1.0)
        """
        # This is a simplified version
        # In production, you'd fetch and hash content to check duplicates
        
        # For now, assume all new URLs have new content
        return 1.0 if new_urls else 0.0