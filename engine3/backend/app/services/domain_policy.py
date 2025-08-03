"""Domain policy manager for routing URLs to appropriate fetchers"""

import re
import sqlite3
import json
from typing import Dict, Any, List, Optional
from dataclasses import dataclass
from urllib.parse import urlparse
from pathlib import Path
import fnmatch

from ..models.phase2_config import DomainPolicy, FetcherType
from ..utils.logging import broadcast_log


@dataclass
class PolicyMatch:
    """Result of policy lookup"""
    fetcher: FetcherType
    strategy_params: Dict[str, Any]
    pattern: str
    priority: int


class DomainPolicyManager:
    """Manages per-domain routing policies"""
    
    def __init__(self, db_path: str = "domain_policies.db", default_policies: List[DomainPolicy] = None):
        self.db_path = db_path
        self.default_policies = default_policies or []
        self._init_db()
        self._load_default_policies()
    
    def _init_db(self):
        """Initialize SQLite database for policies"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS domain_policies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pattern TEXT NOT NULL,
                fetcher TEXT NOT NULL,
                strategy_params TEXT NOT NULL,
                priority INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(pattern)
            )
        """)
        
        # Create index on pattern for faster lookups
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_pattern ON domain_policies(pattern)
        """)
        
        conn.commit()
        conn.close()
    
    def _load_default_policies(self):
        """Load default policies into database if not present"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        for policy in self.default_policies:
            cursor.execute("""
                INSERT OR IGNORE INTO domain_policies 
                (pattern, fetcher, strategy_params, priority)
                VALUES (?, ?, ?, ?)
            """, (
                policy.pattern,
                policy.fetcher.value,
                json.dumps(policy.strategy_params),
                policy.priority
            ))
        
        conn.commit()
        conn.close()
    
    def add_policy(self, policy: DomainPolicy) -> bool:
        """Add or update a domain policy"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        try:
            cursor.execute("""
                INSERT OR REPLACE INTO domain_policies 
                (pattern, fetcher, strategy_params, priority, updated_at)
                VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
            """, (
                policy.pattern,
                policy.fetcher.value,
                json.dumps(policy.strategy_params),
                policy.priority
            ))
            
            conn.commit()
            return True
        except Exception as e:
            conn.rollback()
            return False
        finally:
            conn.close()
    
    def remove_policy(self, pattern: str) -> bool:
        """Remove a policy by pattern"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute("DELETE FROM domain_policies WHERE pattern = ?", (pattern,))
        affected = cursor.rowcount
        
        conn.commit()
        conn.close()
        
        return affected > 0
    
    def get_all_policies(self) -> List[DomainPolicy]:
        """Get all configured policies"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT pattern, fetcher, strategy_params, priority
            FROM domain_policies
            ORDER BY priority ASC, pattern ASC
        """)
        
        policies = []
        for row in cursor.fetchall():
            policies.append(DomainPolicy(
                pattern=row[0],
                fetcher=FetcherType(row[1]),
                strategy_params=json.loads(row[2]),
                priority=row[3]
            ))
        
        conn.close()
        return policies
    
    def lookup_policy(self, url: str) -> PolicyMatch:
        """
        Find the best matching policy for a URL
        
        Args:
            url: URL to check
            
        Returns:
            PolicyMatch with fetcher and parameters
        """
        # Parse URL to get domain
        parsed = urlparse(url)
        domain = parsed.netloc.lower()
        
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Get all policies ordered by priority
        cursor.execute("""
            SELECT pattern, fetcher, strategy_params, priority
            FROM domain_policies
            ORDER BY priority ASC
        """)
        
        best_match = None
        
        for row in cursor.fetchall():
            pattern, fetcher, params_json, priority = row
            
            # Check if pattern matches
            if self._matches_pattern(url, domain, pattern):
                best_match = PolicyMatch(
                    fetcher=FetcherType(fetcher),
                    strategy_params=json.loads(params_json),
                    pattern=pattern,
                    priority=priority
                )
                break  # First match wins (sorted by priority)
        
        conn.close()
        
        # Default if no match
        if not best_match:
            best_match = PolicyMatch(
                fetcher=FetcherType.FIRECRAWL,
                strategy_params={"strategy": "scrape"},
                pattern="*",
                priority=999
            )
        
        return best_match
    
    def _matches_pattern(self, url: str, domain: str, pattern: str) -> bool:
        """
        Check if URL/domain matches pattern
        
        Patterns can be:
        - Exact domain: example.com
        - Wildcard domain: *.example.com
        - URL prefix: https://example.com/path/*
        - Domain prefix: domain:example.com
        - Regex: regex:^https://.*\\.gov/.*
        """
        # Handle different pattern types
        if pattern.startswith('regex:'):
            # Regex pattern
            regex = pattern[6:]  # Remove 'regex:' prefix
            try:
                return bool(re.match(regex, url, re.IGNORECASE))
            except:
                return False
        
        elif pattern.startswith('domain:'):
            # Domain-only pattern
            domain_pattern = pattern[7:]  # Remove 'domain:' prefix
            return fnmatch.fnmatch(domain, domain_pattern)
        
        elif pattern.startswith('http://') or pattern.startswith('https://'):
            # URL pattern
            return fnmatch.fnmatch(url.lower(), pattern.lower())
        
        else:
            # Simple domain pattern
            return fnmatch.fnmatch(domain, pattern)
    
    async def get_policy_stats(self, run_id: str) -> Dict[str, Any]:
        """Get statistics about policy usage"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT 
                COUNT(*) as total_policies,
                COUNT(DISTINCT fetcher) as unique_fetchers
            FROM domain_policies
        """)
        
        stats = cursor.fetchone()
        
        # Get policy distribution
        cursor.execute("""
            SELECT fetcher, COUNT(*) as count
            FROM domain_policies
            GROUP BY fetcher
        """)
        
        distribution = {row[0]: row[1] for row in cursor.fetchall()}
        
        conn.close()
        
        return {
            'total_policies': stats[0],
            'unique_fetchers': stats[1],
            'fetcher_distribution': distribution
        }
    
    def export_policies(self, path: Path) -> bool:
        """Export all policies to JSON file"""
        policies = self.get_all_policies()
        
        export_data = [
            {
                'pattern': p.pattern,
                'fetcher': p.fetcher.value,
                'strategy_params': p.strategy_params,
                'priority': p.priority
            }
            for p in policies
        ]
        
        try:
            path.write_text(json.dumps(export_data, indent=2))
            return True
        except:
            return False
    
    def import_policies(self, path: Path, replace: bool = False) -> int:
        """Import policies from JSON file"""
        try:
            data = json.loads(path.read_text())
            
            if replace:
                # Clear existing policies
                conn = sqlite3.connect(self.db_path)
                cursor = conn.cursor()
                cursor.execute("DELETE FROM domain_policies")
                conn.commit()
                conn.close()
            
            imported = 0
            for item in data:
                policy = DomainPolicy(
                    pattern=item['pattern'],
                    fetcher=FetcherType(item['fetcher']),
                    strategy_params=item.get('strategy_params', {}),
                    priority=item.get('priority', 0)
                )
                
                if self.add_policy(policy):
                    imported += 1
            
            return imported
        except:
            return 0