#!/usr/bin/env python3
"""
Phase 3 Performance Benchmark
Measure and analyze Phase 3 extraction performance
"""

import time
import asyncio
import requests
import json
import statistics
from pathlib import Path
from typing import Dict, List, Any, Tuple
import matplotlib.pyplot as plt
import pandas as pd
from datetime import datetime
import os


class Phase3Benchmark:
    """Benchmark Phase 3 extraction performance"""
    
    def __init__(self, api_url: str = "http://localhost:8100"):
        self.api_url = api_url
        self.results = {
            "timestamp": datetime.now().isoformat(),
            "benchmarks": [],
            "summary": {}
        }
    
    async def run_benchmarks(self):
        """Run all benchmark tests"""
        print("Phase 3 Performance Benchmark")
        print("=" * 50)
        
        benchmarks = [
            ("Baseline", self.benchmark_baseline),
            ("Concurrency Scaling", self.benchmark_concurrency),
            ("Chunk Size Impact", self.benchmark_chunk_size),
            ("Provider Comparison", self.benchmark_providers),
            ("Deduplication Overhead", self.benchmark_deduplication),
        ]
        
        for name, benchmark_func in benchmarks:
            print(f"\nRunning benchmark: {name}")
            try:
                result = await benchmark_func()
                self.results["benchmarks"].append({
                    "name": name,
                    "result": result
                })
            except Exception as e:
                print(f"❌ Benchmark failed: {e}")
                self.results["benchmarks"].append({
                    "name": name,
                    "error": str(e)
                })
        
        # Generate summary and visualizations
        self.generate_summary()
        self.generate_visualizations()
        
        # Save results
        self.save_results()
    
    async def benchmark_baseline(self) -> Dict[str, Any]:
        """Establish baseline performance metrics"""
        config = {
            "llm": {
                "provider": "openai",
                "api_key": os.getenv("OPENAI_API_KEY", "sk-test"),
                "model": "gpt-4o-mini",
                "temperature": 0.2
            },
            "chunking": {
                "chunk_size": 600,
                "chunk_overlap": 100
            },
            "concurrency": 20,
            "deduplication": {
                "enabled": True,
                "simhash_threshold": 3
            },
            "output": {
                "formats": ["jsonl"],
                "generate_pivots": False
            }
        }
        
        metrics = await self._run_extraction(config, "baseline")
        
        return {
            "duration": metrics["duration"],
            "records_extracted": metrics["records"],
            "throughput": metrics["throughput"],
            "cost": metrics["cost"],
            "cost_per_record": metrics["cost_per_record"]
        }
    
    async def benchmark_concurrency(self) -> Dict[str, Any]:
        """Test performance at different concurrency levels"""
        concurrency_levels = [1, 5, 10, 20, 50]
        results = []
        
        for concurrency in concurrency_levels:
            print(f"  Testing concurrency: {concurrency}")
            
            config = {
                "llm": {
                    "provider": "openai",
                    "api_key": os.getenv("OPENAI_API_KEY", "sk-test"),
                    "model": "gpt-4o-mini",
                    "temperature": 0.2
                },
                "chunking": {"chunk_size": 600},
                "concurrency": concurrency,
                "deduplication": {"enabled": True, "simhash_threshold": 3},
                "output": {"formats": ["jsonl"], "generate_pivots": False}
            }
            
            metrics = await self._run_extraction(config, f"concurrency_{concurrency}")
            
            results.append({
                "concurrency": concurrency,
                "throughput": metrics["throughput"],
                "duration": metrics["duration"],
                "errors": metrics.get("errors", 0)
            })
        
        return {"concurrency_results": results}
    
    async def benchmark_chunk_size(self) -> Dict[str, Any]:
        """Test impact of different chunk sizes"""
        chunk_sizes = [200, 400, 600, 800, 1000]
        results = []
        
        for chunk_size in chunk_sizes:
            print(f"  Testing chunk size: {chunk_size}")
            
            config = {
                "llm": {
                    "provider": "openai",
                    "api_key": os.getenv("OPENAI_API_KEY", "sk-test"),
                    "model": "gpt-4o-mini",
                    "temperature": 0.2
                },
                "chunking": {"chunk_size": chunk_size},
                "concurrency": 20,
                "deduplication": {"enabled": True, "simhash_threshold": 3},
                "output": {"formats": ["jsonl"], "generate_pivots": False}
            }
            
            metrics = await self._run_extraction(config, f"chunk_{chunk_size}")
            
            results.append({
                "chunk_size": chunk_size,
                "chunks_processed": metrics.get("chunks", 0),
                "cost": metrics["cost"],
                "throughput": metrics["throughput"]
            })
        
        return {"chunk_size_results": results}
    
    async def benchmark_providers(self) -> Dict[str, Any]:
        """Compare performance across LLM providers"""
        providers = [
            {
                "name": "OpenAI GPT-4o-mini",
                "config": {
                    "provider": "openai",
                    "api_key": os.getenv("OPENAI_API_KEY", "sk-test"),
                    "model": "gpt-4o-mini"
                }
            },
            {
                "name": "Anthropic Claude-3-Haiku",
                "config": {
                    "provider": "anthropic",
                    "api_key": os.getenv("ANTHROPIC_API_KEY", "test"),
                    "model": "claude-3-haiku-20240307"
                }
            },
            {
                "name": "Google Gemini-1.5-Flash",
                "config": {
                    "provider": "google",
                    "api_key": os.getenv("GOOGLE_API_KEY", "test"),
                    "model": "gemini-1.5-flash"
                }
            }
        ]
        
        results = []
        
        for provider_info in providers:
            if provider_info["config"]["api_key"] not in ["sk-test", "test"]:
                print(f"  Testing provider: {provider_info['name']}")
                
                config = {
                    "llm": {
                        **provider_info["config"],
                        "temperature": 0.2
                    },
                    "chunking": {"chunk_size": 600},
                    "concurrency": 10,
                    "deduplication": {"enabled": True, "simhash_threshold": 3},
                    "output": {"formats": ["jsonl"], "generate_pivots": False}
                }
                
                metrics = await self._run_extraction(
                    config, 
                    f"provider_{provider_info['config']['provider']}"
                )
                
                results.append({
                    "provider": provider_info["name"],
                    "throughput": metrics["throughput"],
                    "cost": metrics["cost"],
                    "accuracy": metrics.get("accuracy", "N/A")
                })
            else:
                print(f"  Skipping {provider_info['name']} (no API key)")
        
        return {"provider_results": results}
    
    async def benchmark_deduplication(self) -> Dict[str, Any]:
        """Measure deduplication overhead"""
        results = []
        
        # Test with deduplication enabled
        config_with_dedup = {
            "llm": {
                "provider": "openai",
                "api_key": os.getenv("OPENAI_API_KEY", "sk-test"),
                "model": "gpt-4o-mini",
                "temperature": 0.2
            },
            "chunking": {"chunk_size": 600},
            "concurrency": 20,
            "deduplication": {"enabled": True, "simhash_threshold": 3},
            "output": {"formats": ["jsonl"], "generate_pivots": False}
        }
        
        print("  Testing with deduplication...")
        metrics_with = await self._run_extraction(config_with_dedup, "dedup_enabled")
        
        # Test with deduplication disabled
        config_without_dedup = {**config_with_dedup}
        config_without_dedup["deduplication"]["enabled"] = False
        
        print("  Testing without deduplication...")
        metrics_without = await self._run_extraction(config_without_dedup, "dedup_disabled")
        
        return {
            "with_deduplication": {
                "duration": metrics_with["duration"],
                "records": metrics_with["records"],
                "unique_records": metrics_with.get("unique_records", metrics_with["records"])
            },
            "without_deduplication": {
                "duration": metrics_without["duration"],
                "records": metrics_without["records"]
            },
            "overhead_seconds": metrics_with["duration"] - metrics_without["duration"],
            "duplicates_removed": metrics_without["records"] - metrics_with.get("unique_records", metrics_with["records"])
        }
    
    async def _run_extraction(self, config: Dict[str, Any], label: str) -> Dict[str, Any]:
        """Run a single extraction and collect metrics"""
        # Skip if no valid API key
        if config["llm"]["api_key"] in ["sk-test", "test"]:
            return {
                "duration": 0,
                "records": 0,
                "throughput": 0,
                "cost": 0,
                "cost_per_record": 0,
                "status": "skipped"
            }
        
        # Start extraction
        start_time = time.time()
        
        resp = requests.post(f"{self.api_url}/api/runs/phase3", json=config)
        if resp.status_code != 200:
            return {
                "duration": 0,
                "records": 0,
                "throughput": 0,
                "cost": 0,
                "cost_per_record": 0,
                "error": resp.text
            }
        
        run_id = resp.json()["run_id"]
        
        # Wait for completion (with timeout)
        timeout = 300  # 5 minutes
        elapsed = 0
        
        while elapsed < timeout:
            await asyncio.sleep(5)
            elapsed += 5
            
            resp = requests.get(f"{self.api_url}/api/runs/{run_id}/phase3/results")
            result = resp.json()
            
            if result.get("status") == "completed":
                end_time = time.time()
                duration = end_time - start_time
                
                metrics = result.get("metrics", {})
                records = metrics.get("total_extracted", 0)
                
                return {
                    "duration": duration,
                    "records": records,
                    "throughput": records / duration if duration > 0 else 0,
                    "cost": metrics.get("total_cost", 0),
                    "cost_per_record": metrics.get("avg_cost_per_record", 0),
                    "chunks": metrics.get("total_chunks", 0),
                    "unique_records": metrics.get("unique_records", records),
                    "errors": metrics.get("errors", 0)
                }
            elif result.get("status") == "failed":
                return {
                    "duration": 0,
                    "records": 0,
                    "throughput": 0,
                    "cost": 0,
                    "cost_per_record": 0,
                    "error": result.get("error", "Unknown error")
                }
        
        return {
            "duration": timeout,
            "records": 0,
            "throughput": 0,
            "cost": 0,
            "cost_per_record": 0,
            "error": "Timeout"
        }
    
    def generate_summary(self):
        """Generate summary statistics"""
        summary = {}
        
        # Find baseline metrics
        baseline = next(
            (b["result"] for b in self.results["benchmarks"] 
             if b["name"] == "Baseline" and "result" in b),
            None
        )
        
        if baseline:
            summary["baseline_throughput"] = baseline["throughput"]
            summary["baseline_cost_per_record"] = baseline["cost_per_record"]
        
        # Find optimal concurrency
        concurrency_results = next(
            (b["result"]["concurrency_results"] for b in self.results["benchmarks"]
             if b["name"] == "Concurrency Scaling" and "result" in b),
            []
        )
        
        if concurrency_results:
            optimal = max(concurrency_results, key=lambda x: x["throughput"])
            summary["optimal_concurrency"] = optimal["concurrency"]
            summary["max_throughput"] = optimal["throughput"]
        
        self.results["summary"] = summary
    
    def generate_visualizations(self):
        """Generate performance visualization charts"""
        # Create output directory
        output_dir = Path("benchmark_results")
        output_dir.mkdir(exist_ok=True)
        
        # 1. Concurrency vs Throughput
        concurrency_data = next(
            (b["result"]["concurrency_results"] for b in self.results["benchmarks"]
             if b["name"] == "Concurrency Scaling" and "result" in b),
            []
        )
        
        if concurrency_data:
            plt.figure(figsize=(10, 6))
            concurrencies = [d["concurrency"] for d in concurrency_data]
            throughputs = [d["throughput"] for d in concurrency_data]
            
            plt.plot(concurrencies, throughputs, 'b-o', linewidth=2, markersize=8)
            plt.xlabel("Concurrency Level")
            plt.ylabel("Throughput (records/second)")
            plt.title("Phase 3: Concurrency vs Throughput")
            plt.grid(True, alpha=0.3)
            plt.savefig(output_dir / "concurrency_throughput.png", dpi=300, bbox_inches='tight')
            plt.close()
        
        # 2. Chunk Size vs Cost
        chunk_data = next(
            (b["result"]["chunk_size_results"] for b in self.results["benchmarks"]
             if b["name"] == "Chunk Size Impact" and "result" in b),
            []
        )
        
        if chunk_data:
            plt.figure(figsize=(10, 6))
            chunk_sizes = [d["chunk_size"] for d in chunk_data]
            costs = [d["cost"] for d in chunk_data]
            
            plt.bar(chunk_sizes, costs, color='green', alpha=0.7)
            plt.xlabel("Chunk Size (tokens)")
            plt.ylabel("Total Cost ($)")
            plt.title("Phase 3: Chunk Size vs Processing Cost")
            plt.grid(True, alpha=0.3, axis='y')
            plt.savefig(output_dir / "chunk_size_cost.png", dpi=300, bbox_inches='tight')
            plt.close()
        
        # 3. Provider Comparison
        provider_data = next(
            (b["result"]["provider_results"] for b in self.results["benchmarks"]
             if b["name"] == "Provider Comparison" and "result" in b),
            []
        )
        
        if provider_data:
            df = pd.DataFrame(provider_data)
            
            fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 6))
            
            # Throughput comparison
            providers = df["provider"]
            throughputs = df["throughput"]
            ax1.bar(providers, throughputs, color=['blue', 'red', 'green'])
            ax1.set_ylabel("Throughput (records/second)")
            ax1.set_title("Provider Throughput Comparison")
            ax1.tick_params(axis='x', rotation=45)
            
            # Cost comparison
            costs = df["cost"]
            ax2.bar(providers, costs, color=['blue', 'red', 'green'])
            ax2.set_ylabel("Total Cost ($)")
            ax2.set_title("Provider Cost Comparison")
            ax2.tick_params(axis='x', rotation=45)
            
            plt.tight_layout()
            plt.savefig(output_dir / "provider_comparison.png", dpi=300, bbox_inches='tight')
            plt.close()
        
        print(f"\nVisualizations saved to: {output_dir}/")
    
    def save_results(self):
        """Save benchmark results to file"""
        output_file = Path(f"benchmark_results/phase3_benchmark_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
        output_file.parent.mkdir(exist_ok=True)
        
        with open(output_file, 'w') as f:
            json.dump(self.results, f, indent=2)
        
        print(f"\nBenchmark results saved to: {output_file}")
        
        # Print summary
        print("\nBenchmark Summary:")
        print("-" * 50)
        for key, value in self.results["summary"].items():
            print(f"{key}: {value}")


async def main():
    """Run benchmarks"""
    benchmark = Phase3Benchmark()
    await benchmark.run_benchmarks()


if __name__ == "__main__":
    asyncio.run(main())