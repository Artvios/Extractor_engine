"""Bundle manager for organizing and storing crawled content"""

import json
import zipfile
import hashlib
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass, asdict
from urllib.parse import urlparse
import aiofiles
import asyncio

from ..utils.files import content_hash, bundle_id_from_url, save_json
from ..utils.logging import broadcast_log
from ..utils.metrics import record_metric


@dataclass
class ContentBundle:
    """Represents a content bundle for a URL"""
    bundle_id: str
    url: str
    timestamp: str
    source: str  # 'firecrawl' or 'playwright'
    content_hash: str
    has_html: bool
    has_markdown: bool
    metadata: Dict[str, Any]
    file_paths: Dict[str, str]  # Relative paths within bundle


class BundleManager:
    """Manages content bundle storage and organization"""
    
    def __init__(self, base_path: Path):
        self.base_path = Path(base_path)
        self.bundles_dir = self.base_path / "bundles"
        self.bundles_dir.mkdir(parents=True, exist_ok=True)
        
        # Track bundles in memory for quick access
        self.bundle_index: Dict[str, ContentBundle] = {}
    
    async def create_bundle(
        self,
        run_id: str,
        url: str,
        html: Optional[str],
        markdown: Optional[str],
        metadata: Dict[str, Any],
        source: str = "firecrawl"
    ) -> ContentBundle:
        """
        Create a new content bundle
        
        Args:
            run_id: Run identifier
            url: Source URL
            html: Raw HTML content
            markdown: Markdown content
            metadata: Additional metadata
            source: Content source (firecrawl/playwright)
            
        Returns:
            ContentBundle object
        """
        # Generate bundle ID
        bundle_id = bundle_id_from_url(url)
        bundle_dir = self.bundles_dir / bundle_id
        bundle_dir.mkdir(exist_ok=True)
        
        # Prepare bundle metadata
        timestamp = datetime.utcnow().isoformat() + "Z"
        
        # Calculate content hash for deduplication
        combined_content = (html or '') + (markdown or '')
        content_hash_value = content_hash(combined_content)
        
        file_paths = {}
        
        # Save HTML if provided
        if html:
            html_path = bundle_dir / "raw.html"
            async with aiofiles.open(html_path, 'w', encoding='utf-8') as f:
                await f.write(html)
            file_paths['html'] = f"bundles/{bundle_id}/raw.html"
        
        # Save Markdown if provided
        if markdown:
            md_path = bundle_dir / "raw.md"
            async with aiofiles.open(md_path, 'w', encoding='utf-8') as f:
                await f.write(markdown)
            file_paths['markdown'] = f"bundles/{bundle_id}/raw.md"
        
        # Create bundle metadata
        bundle = ContentBundle(
            bundle_id=bundle_id,
            url=url,
            timestamp=timestamp,
            source=source,
            content_hash=content_hash_value,
            has_html=bool(html),
            has_markdown=bool(markdown),
            metadata=metadata,
            file_paths=file_paths
        )
        
        # Save metadata
        meta_path = bundle_dir / "meta.json"
        save_json(meta_path, asdict(bundle))
        
        # Update index
        self.bundle_index[bundle_id] = bundle
        
        # Record metrics
        await record_metric(
            run_id,
            'bundle_created',
            'size_bytes',
            len(combined_content),
            {'source': source, 'has_html': bool(html), 'has_markdown': bool(markdown)}
        )
        
        await broadcast_log(
            run_id,
            f"Created bundle {bundle_id} for {url}",
            "INFO"
        )
        
        return bundle
    
    def get_bundle(self, bundle_id: str) -> Optional[ContentBundle]:
        """Get bundle by ID"""
        # Check memory index first
        if bundle_id in self.bundle_index:
            return self.bundle_index[bundle_id]
        
        # Try loading from disk
        meta_path = self.bundles_dir / bundle_id / "meta.json"
        if meta_path.exists():
            try:
                data = json.loads(meta_path.read_text())
                bundle = ContentBundle(**data)
                self.bundle_index[bundle_id] = bundle
                return bundle
            except:
                return None
        
        return None
    
    def get_bundle_by_url(self, url: str) -> Optional[ContentBundle]:
        """Get bundle by URL"""
        bundle_id = bundle_id_from_url(url)
        return self.get_bundle(bundle_id)
    
    async def list_bundles(self, run_id: str) -> List[ContentBundle]:
        """List all bundles in the current run"""
        bundles = []
        
        for bundle_dir in self.bundles_dir.iterdir():
            if bundle_dir.is_dir():
                meta_path = bundle_dir / "meta.json"
                if meta_path.exists():
                    try:
                        data = json.loads(meta_path.read_text())
                        bundle = ContentBundle(**data)
                        bundles.append(bundle)
                    except Exception as e:
                        await broadcast_log(
                            run_id,
                            f"Failed to load bundle {bundle_dir.name}: {str(e)}",
                            "WARNING"
                        )
        
        return bundles
    
    async def create_archives(self, run_id: str) -> Tuple[Path, Path]:
        """
        Create zip archives of all HTML and Markdown files
        
        Returns:
            Tuple of (html_zip_path, markdown_zip_path)
        """
        await broadcast_log(run_id, "Creating content archives", "INFO")
        
        html_zip_path = self.base_path / "html.zip"
        markdown_zip_path = self.base_path / "markdown.zip"
        
        # Create HTML archive
        html_count = 0
        with zipfile.ZipFile(html_zip_path, 'w', zipfile.ZIP_DEFLATED) as html_zip:
            for bundle_dir in self.bundles_dir.iterdir():
                if bundle_dir.is_dir():
                    html_file = bundle_dir / "raw.html"
                    if html_file.exists():
                        # Use URL-based filename in zip
                        meta_path = bundle_dir / "meta.json"
                        if meta_path.exists():
                            meta = json.loads(meta_path.read_text())
                            url = meta.get('url', '')
                            # Clean URL for filename
                            clean_name = url.replace('https://', '').replace('http://', '')
                            clean_name = clean_name.replace('/', '_').replace('?', '_')
                            clean_name = f"{clean_name[:100]}.html"  # Limit length
                            
                            html_zip.write(html_file, clean_name)
                            html_count += 1
        
        # Create Markdown archive
        md_count = 0
        with zipfile.ZipFile(markdown_zip_path, 'w', zipfile.ZIP_DEFLATED) as md_zip:
            for bundle_dir in self.bundles_dir.iterdir():
                if bundle_dir.is_dir():
                    md_file = bundle_dir / "raw.md"
                    if md_file.exists():
                        # Use URL-based filename in zip
                        meta_path = bundle_dir / "meta.json"
                        if meta_path.exists():
                            meta = json.loads(meta_path.read_text())
                            url = meta.get('url', '')
                            # Clean URL for filename
                            clean_name = url.replace('https://', '').replace('http://', '')
                            clean_name = clean_name.replace('/', '_').replace('?', '_')
                            clean_name = f"{clean_name[:100]}.md"  # Limit length
                            
                            md_zip.write(md_file, clean_name)
                            md_count += 1
        
        await broadcast_log(
            run_id,
            f"Created archives: {html_count} HTML files, {md_count} Markdown files",
            "INFO"
        )
        
        return html_zip_path, markdown_zip_path
    
    async def generate_report(self, run_id: str) -> Path:
        """Generate CSV report of all bundles"""
        import csv
        
        report_path = self.base_path / "crawl_report.csv"
        bundles = await self.list_bundles(run_id)
        
        with open(report_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            
            # Header
            writer.writerow([
                'bundle_id',
                'url',
                'timestamp',
                'source',
                'has_html',
                'has_markdown',
                'content_hash',
                'title',
                'description'
            ])
            
            # Data rows
            for bundle in bundles:
                writer.writerow([
                    bundle.bundle_id,
                    bundle.url,
                    bundle.timestamp,
                    bundle.source,
                    'Yes' if bundle.has_html else 'No',
                    'Yes' if bundle.has_markdown else 'No',
                    bundle.content_hash[:16],  # First 16 chars of hash
                    bundle.metadata.get('title', ''),
                    bundle.metadata.get('description', '')[:100]  # Limit length
                ])
        
        await broadcast_log(
            run_id,
            f"Generated crawl report with {len(bundles)} entries",
            "INFO"
        )
        
        return report_path
    
    def check_duplicate(self, url: str) -> bool:
        """Check if URL has already been processed"""
        bundle_id = bundle_id_from_url(url)
        return (self.bundles_dir / bundle_id).exists()
    
    async def get_bundle_stats(self, run_id: str) -> Dict[str, Any]:
        """Get statistics about bundles"""
        bundles = await self.list_bundles(run_id)
        
        total_size = 0
        sources = {}
        
        for bundle in bundles:
            # Calculate sizes
            bundle_dir = self.bundles_dir / bundle.bundle_id
            if bundle_dir.exists():
                for file in bundle_dir.iterdir():
                    if file.is_file():
                        total_size += file.stat().st_size
            
            # Count by source
            sources[bundle.source] = sources.get(bundle.source, 0) + 1
        
        return {
            'total_bundles': len(bundles),
            'total_size_mb': round(total_size / (1024 * 1024), 2),
            'sources': sources,
            'has_html': sum(1 for b in bundles if b.has_html),
            'has_markdown': sum(1 for b in bundles if b.has_markdown),
            'unique_domains': len(set(
                urlparse(b.url).netloc for b in bundles
            ))
        }
    
    async def cleanup_empty_bundles(self, run_id: str) -> int:
        """Remove bundles with no content"""
        removed = 0
        
        for bundle_dir in self.bundles_dir.iterdir():
            if bundle_dir.is_dir():
                # Check if bundle has any content
                has_content = False
                for file in ['raw.html', 'raw.md']:
                    if (bundle_dir / file).exists():
                        has_content = True
                        break
                
                if not has_content:
                    # Remove empty bundle
                    try:
                        import shutil
                        shutil.rmtree(bundle_dir)
                        removed += 1
                        
                        # Remove from index
                        bundle_id = bundle_dir.name
                        if bundle_id in self.bundle_index:
                            del self.bundle_index[bundle_id]
                    except:
                        pass
        
        if removed > 0:
            await broadcast_log(
                run_id,
                f"Cleaned up {removed} empty bundles",
                "INFO"
            )
        
        return removed