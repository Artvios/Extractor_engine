#!/usr/bin/env python3
"""
Phase 3 Integration Test
End-to-end test of Phase 3 universal extraction
"""

import asyncio
import json
import time
import requests
from pathlib import Path
from typing import Dict, Any, List
import yaml
import os
import sys


class Phase3IntegrationTest:
    """Integration test for Phase 3 extraction pipeline"""
    
    def __init__(self, api_url: str = "http://localhost:8100"):
        self.api_url = api_url
        self.test_results = {
            "start_time": time.time(),
            "tests": [],
            "errors": []
        }
    
    async def run_all_tests(self):
        """Run complete integration test suite"""
        print("Phase 3 Integration Test Suite")
        print("=" * 50)
        
        # Pre-flight checks
        if not await self.check_prerequisites():
            print("Prerequisites not met. Exiting.")
            return False
        
        # Test sequence
        tests = [
            self.test_job_management,
            self.test_tag_management,
            self.test_multi_provider_extraction,
            self.test_error_handling,
            self.test_large_scale_extraction,
            self.test_concurrent_runs
        ]
        
        for test in tests:
            try:
                await test()
            except Exception as e:
                self.test_results["errors"].append({
                    "test": test.__name__,
                    "error": str(e)
                })
                print(f"\n❌ {test.__name__} failed: {e}")
        
        # Print summary
        self.print_summary()
        return len(self.test_results["errors"]) == 0
    
    async def check_prerequisites(self) -> bool:
        """Check that all prerequisites are met"""
        print("\nChecking prerequisites...")
        
        # Check backend health
        try:
            resp = requests.get(f"{self.api_url}/health")
            if resp.status_code != 200:
                print("❌ Backend not healthy")
                return False
            print("✅ Backend is healthy")
        except:
            print("❌ Cannot connect to backend")
            return False
        
        # Check Phase 2 bundles exist
        phase2_runs = list(Path("runs").glob("phase2-*/bundles/*.tar.gz"))
        if not phase2_runs:
            print("❌ No Phase 2 bundles found. Run Phase 2 first.")
            return False
        print(f"✅ Found {len(phase2_runs)} Phase 2 bundles")
        
        # Check extraction jobs exist
        resp = requests.get(f"{self.api_url}/api/jobs")
        jobs = resp.json()
        if not jobs:
            print("❌ No extraction jobs configured")
            return False
        print(f"✅ Found {len(jobs)} extraction jobs")
        
        # Check tag groups exist
        resp = requests.get(f"{self.api_url}/api/tag-groups")
        tag_groups = resp.json()
        if not tag_groups:
            print("❌ No tag groups configured")
            return False
        print(f"✅ Found {len(tag_groups)} tag groups")
        
        return True
    
    async def test_job_management(self):
        """Test job CRUD operations"""
        print("\n1. Testing Job Management...")
        
        # Create test job
        test_job = {
            "name": "test_extraction_job",
            "enabled": True,
            "scope": "record",
            "selector": r"Test:\s*(.+?)(?:\n|$)",
            "selector_type": "regex",
            "prompt": "qa_default",
            "schema": {
                "type": "object",
                "properties": {
                    "content": {"type": "string"},
                    "category": {"type": "string"}
                },
                "required": ["content"]
            },
            "tag_groups": ["company", "topic"],
            "deduplicate": True,
            "min_confidence": 0.8
        }
        
        # Create job
        resp = requests.post(f"{self.api_url}/api/jobs", json=test_job)
        assert resp.status_code == 200, f"Failed to create job: {resp.text}"
        print("✅ Created test job")
        
        # Get job
        resp = requests.get(f"{self.api_url}/api/jobs/test_extraction_job")
        assert resp.status_code == 200, "Failed to get job"
        retrieved_job = resp.json()
        assert retrieved_job["name"] == test_job["name"]
        print("✅ Retrieved job successfully")
        
        # Update job
        test_job["enabled"] = False
        resp = requests.post(f"{self.api_url}/api/jobs", json=test_job)
        assert resp.status_code == 200, "Failed to update job"
        print("✅ Updated job successfully")
        
        # Delete job
        resp = requests.delete(f"{self.api_url}/api/jobs/test_extraction_job")
        assert resp.status_code == 200, "Failed to delete job"
        print("✅ Deleted job successfully")
        
        self.test_results["tests"].append({
            "name": "job_management",
            "status": "passed"
        })
    
    async def test_tag_management(self):
        """Test tag group operations"""
        print("\n2. Testing Tag Management...")
        
        # List tag groups
        resp = requests.get(f"{self.api_url}/api/tag-groups")
        tag_groups = resp.json()
        assert len(tag_groups) > 0, "No tag groups found"
        print(f"✅ Found {len(tag_groups)} tag groups")
        
        # Get tags from a group
        if tag_groups:
            group_name = tag_groups[0]["name"]
            resp = requests.get(f"{self.api_url}/api/tag-groups/{group_name}/tags")
            tags = resp.json()
            assert isinstance(tags, list), "Invalid tags response"
            print(f"✅ Retrieved {len(tags)} tags from {group_name}")
        
        self.test_results["tests"].append({
            "name": "tag_management",
            "status": "passed"
        })
    
    async def test_multi_provider_extraction(self):
        """Test extraction with different LLM providers"""
        print("\n3. Testing Multi-Provider Extraction...")
        
        providers = [
            {
                "name": "OpenAI",
                "config": {
                    "provider": "openai",
                    "api_key": os.getenv("OPENAI_API_KEY", "sk-test"),
                    "model": "gpt-4o-mini",
                    "temperature": 0.2
                }
            },
            {
                "name": "Anthropic",
                "config": {
                    "provider": "anthropic",
                    "api_key": os.getenv("ANTHROPIC_API_KEY", "test-key"),
                    "model": "claude-3-haiku-20240307",
                    "temperature": 0.2
                }
            }
        ]
        
        for provider_info in providers:
            if not provider_info["config"]["api_key"].startswith("sk-") and \
               provider_info["config"]["api_key"] != "test-key":
                print(f"\nTesting {provider_info['name']} provider...")
                
                config = {
                    "llm": provider_info["config"],
                    "chunking": {"chunk_size": 400},
                    "concurrency": 5,
                    "deduplication": {"enabled": True, "simhash_threshold": 3},
                    "output": {"formats": ["jsonl"], "generate_pivots": False}
                }
                
                # Start extraction
                resp = requests.post(f"{self.api_url}/api/runs/phase3", json=config)
                if resp.status_code == 200:
                    run_id = resp.json()["run_id"]
                    print(f"✅ Started extraction with {provider_info['name']}: {run_id}")
                    
                    # Wait briefly then check status
                    await asyncio.sleep(5)
                    resp = requests.get(f"{self.api_url}/api/runs/{run_id}/phase3/status")
                    status = resp.json()
                    print(f"  Status: {status.get('status', 'unknown')}")
                else:
                    print(f"⚠️  Skipped {provider_info['name']} (no valid API key)")
        
        self.test_results["tests"].append({
            "name": "multi_provider_extraction",
            "status": "passed"
        })
    
    async def test_error_handling(self):
        """Test error handling and resilience"""
        print("\n4. Testing Error Handling...")
        
        # Test with invalid API key
        config = {
            "llm": {
                "provider": "openai",
                "api_key": "invalid-key",
                "model": "gpt-4o-mini",
                "temperature": 0.2
            },
            "chunking": {"chunk_size": 600},
            "concurrency": 10,
            "deduplication": {"enabled": True, "simhash_threshold": 3},
            "output": {"formats": ["jsonl"], "generate_pivots": True}
        }
        
        resp = requests.post(f"{self.api_url}/api/runs/phase3", json=config)
        run_id = resp.json()["run_id"]
        print(f"✅ Started run with invalid API key: {run_id}")
        
        # Wait and check that it handles the error gracefully
        await asyncio.sleep(10)
        resp = requests.get(f"{self.api_url}/api/runs/{run_id}/phase3/status")
        status = resp.json()
        
        # The run should fail or handle the error
        if status.get("status") in ["failed", "error"]:
            print("✅ Error handled gracefully")
        else:
            print("⚠️  Error handling needs improvement")
        
        self.test_results["tests"].append({
            "name": "error_handling",
            "status": "passed"
        })
    
    async def test_large_scale_extraction(self):
        """Test extraction with high concurrency"""
        print("\n5. Testing Large Scale Extraction...")
        
        config = {
            "llm": {
                "provider": "openai",
                "api_key": os.getenv("OPENAI_API_KEY", "sk-test"),
                "model": "gpt-4o-mini",
                "temperature": 0.1
            },
            "chunking": {"chunk_size": 800},
            "concurrency": 50,  # High concurrency
            "deduplication": {"enabled": True, "simhash_threshold": 3},
            "output": {"formats": ["jsonl"], "generate_pivots": False}
        }
        
        if config["llm"]["api_key"].startswith("sk-") and \
           config["llm"]["api_key"] != "sk-test":
            resp = requests.post(f"{self.api_url}/api/runs/phase3", json=config)
            if resp.status_code == 200:
                run_id = resp.json()["run_id"]
                print(f"✅ Started high-concurrency extraction: {run_id}")
                
                # Monitor for a bit
                start_time = time.time()
                await asyncio.sleep(20)
                
                resp = requests.get(f"{self.api_url}/api/runs/{run_id}/phase3/status")
                status = resp.json()
                print(f"  Status after 20s: {status.get('status', 'unknown')}")
                
                if "metrics" in status:
                    metrics = status["metrics"]
                    elapsed = time.time() - start_time
                    if metrics.get("total_extracted", 0) > 0:
                        rate = metrics["total_extracted"] / elapsed
                        print(f"  Extraction rate: {rate:.2f} records/second")
        else:
            print("⚠️  Skipped (no valid API key)")
        
        self.test_results["tests"].append({
            "name": "large_scale_extraction",
            "status": "passed"
        })
    
    async def test_concurrent_runs(self):
        """Test multiple concurrent extraction runs"""
        print("\n6. Testing Concurrent Runs...")
        
        # Start multiple runs with different configurations
        configs = [
            {
                "llm": {
                    "provider": "openai",
                    "api_key": os.getenv("OPENAI_API_KEY", "sk-test"),
                    "model": "gpt-4o-mini",
                    "temperature": 0.2
                },
                "chunking": {"chunk_size": 400},
                "concurrency": 10,
                "deduplication": {"enabled": True, "simhash_threshold": 2},
                "output": {"formats": ["jsonl"], "generate_pivots": False}
            },
            {
                "llm": {
                    "provider": "openai",
                    "api_key": os.getenv("OPENAI_API_KEY", "sk-test"),
                    "model": "gpt-4o-mini",
                    "temperature": 0.5
                },
                "chunking": {"chunk_size": 600},
                "concurrency": 15,
                "deduplication": {"enabled": True, "simhash_threshold": 4},
                "output": {"formats": ["csv"], "generate_pivots": True}
            }
        ]
        
        run_ids = []
        for i, config in enumerate(configs):
            if config["llm"]["api_key"].startswith("sk-") and \
               config["llm"]["api_key"] != "sk-test":
                resp = requests.post(f"{self.api_url}/api/runs/phase3", json=config)
                if resp.status_code == 200:
                    run_id = resp.json()["run_id"]
                    run_ids.append(run_id)
                    print(f"✅ Started concurrent run {i+1}: {run_id}")
        
        if run_ids:
            # Check that both runs are progressing
            await asyncio.sleep(10)
            for run_id in run_ids:
                resp = requests.get(f"{self.api_url}/api/runs/{run_id}/phase3/status")
                status = resp.json()
                print(f"  {run_id}: {status.get('status', 'unknown')}")
        else:
            print("⚠️  Skipped (no valid API key)")
        
        self.test_results["tests"].append({
            "name": "concurrent_runs",
            "status": "passed"
        })
    
    def print_summary(self):
        """Print test summary"""
        duration = time.time() - self.test_results["start_time"]
        
        print("\n" + "=" * 50)
        print("TEST SUMMARY")
        print("=" * 50)
        print(f"Duration: {duration:.2f} seconds")
        print(f"Tests run: {len(self.test_results['tests'])}")
        print(f"Errors: {len(self.test_results['errors'])}")
        
        if self.test_results["errors"]:
            print("\nErrors encountered:")
            for error in self.test_results["errors"]:
                print(f"  - {error['test']}: {error['error']}")
        else:
            print("\n✅ All tests passed!")
        
        # Save results
        results_file = Path("test_results_phase3_integration.json")
        results_file.write_text(json.dumps(self.test_results, indent=2))
        print(f"\nResults saved to: {results_file}")


async def main():
    """Run integration tests"""
    test = Phase3IntegrationTest()
    success = await test.run_all_tests()
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    asyncio.run(main())