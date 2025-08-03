#!/usr/bin/env python3
"""
Phase 3 Validation Script
Comprehensive validation of Phase 3 extraction outputs
"""

import json
import sys
from pathlib import Path
from typing import Dict, List, Any
import pandas as pd
from collections import Counter
import hashlib
import re


class Phase3Validator:
    """Validate Phase 3 extraction results"""
    
    def __init__(self, run_id: str):
        self.run_id = run_id
        self.run_dir = Path(f"runs/{run_id}")
        self.results = {
            "run_id": run_id,
            "tests_passed": 0,
            "tests_failed": 0,
            "issues": []
        }
    
    def validate_all(self):
        """Run all validation tests"""
        print(f"Validating Phase 3 run: {self.run_id}\n")
        
        # Check run directory exists
        if not self.run_dir.exists():
            print(f"Error: Run directory not found: {self.run_dir}")
            sys.exit(1)
        
        # Run validation tests
        self.validate_output_files()
        self.validate_extraction_quality()
        self.validate_deduplication()
        self.validate_tag_coverage()
        self.validate_metadata()
        self.validate_cost_tracking()
        self.validate_performance_metrics()
        
        # Print summary
        self.print_summary()
    
    def validate_output_files(self):
        """Validate presence and format of output files"""
        print("1. Validating output files...")
        
        # Check for extraction job outputs
        jsonl_files = list(self.run_dir.glob("*.jsonl"))
        csv_files = list(self.run_dir.glob("*.csv"))
        
        if not jsonl_files:
            self._fail("No JSONL output files found")
        else:
            self._pass(f"Found {len(jsonl_files)} JSONL files")
            
            # Validate JSONL format
            for jsonl_file in jsonl_files:
                try:
                    with open(jsonl_file) as f:
                        for i, line in enumerate(f):
                            json.loads(line)
                    self._pass(f"{jsonl_file.name} has valid JSONL format")
                except json.JSONDecodeError as e:
                    self._fail(f"{jsonl_file.name} has invalid JSON at line {i+1}: {e}")
        
        # Check pivot tables
        pivot_files = [f for f in csv_files if "_pivot.csv" in f.name]
        if pivot_files:
            self._pass(f"Found {len(pivot_files)} pivot tables")
        else:
            self._warn("No pivot tables found")
    
    def validate_extraction_quality(self):
        """Validate quality of extracted records"""
        print("\n2. Validating extraction quality...")
        
        # Load interview questions if available
        questions_file = self.run_dir / "interview_questions.jsonl"
        if not questions_file.exists():
            self._warn("interview_questions.jsonl not found, skipping quality checks")
            return
        
        records = []
        with open(questions_file) as f:
            for line in f:
                records.append(json.loads(line))
        
        if not records:
            self._fail("No records extracted")
            return
        
        self._pass(f"Loaded {len(records)} records")
        
        # Check required fields
        missing_fields = []
        for i, record in enumerate(records):
            if "question" not in record:
                missing_fields.append(f"Record {i}: missing 'question'")
            if "__metadata" not in record:
                missing_fields.append(f"Record {i}: missing '__metadata'")
        
        if missing_fields:
            self._fail(f"{len(missing_fields)} records with missing required fields")
            for issue in missing_fields[:5]:  # Show first 5
                print(f"  - {issue}")
        else:
            self._pass("All records have required fields")
        
        # Check question quality
        short_questions = [r for r in records if len(r.get("question", "")) < 20]
        if short_questions:
            self._warn(f"{len(short_questions)} questions are shorter than 20 characters")
        
        # Check confidence scores
        low_confidence = [r for r in records 
                         if r.get("__metadata", {}).get("confidence", 1.0) < 0.7]
        if low_confidence:
            self._warn(f"{len(low_confidence)} records have low confidence scores")
    
    def validate_deduplication(self):
        """Validate deduplication effectiveness"""
        print("\n3. Validating deduplication...")
        
        questions_file = self.run_dir / "interview_questions.jsonl"
        if not questions_file.exists():
            return
        
        records = []
        with open(questions_file) as f:
            for line in f:
                records.append(json.loads(line))
        
        # Check for exact duplicates
        questions = [r.get("question", "") for r in records]
        unique_questions = set(questions)
        
        duplication_rate = 1 - (len(unique_questions) / len(questions))
        
        if duplication_rate > 0.1:  # More than 10% duplicates
            self._warn(f"High duplication rate: {duplication_rate:.1%}")
        else:
            self._pass(f"Low duplication rate: {duplication_rate:.1%}")
        
        # Check SimHash deduplication
        simhashes = []
        for record in records:
            if "__metadata" in record and "simhash" in record["__metadata"]:
                simhashes.append(record["__metadata"]["simhash"])
        
        if simhashes:
            unique_hashes = set(simhashes)
            self._pass(f"SimHash deduplication active: {len(unique_hashes)} unique hashes")
        else:
            self._warn("No SimHash values found in metadata")
    
    def validate_tag_coverage(self):
        """Validate tag application and coverage"""
        print("\n4. Validating tag coverage...")
        
        # Collect all tags from records
        all_company_tags = set()
        all_topic_tags = set()
        records_with_tags = 0
        
        for jsonl_file in self.run_dir.glob("*.jsonl"):
            with open(jsonl_file) as f:
                for line in f:
                    record = json.loads(line)
                    tags = record.get("__metadata", {}).get("tags", {})
                    
                    if tags:
                        records_with_tags += 1
                        all_company_tags.update(tags.get("company", []))
                        all_topic_tags.update(tags.get("topic", []))
        
        if records_with_tags == 0:
            self._fail("No records have tags")
        else:
            self._pass(f"{records_with_tags} records have tags")
            print(f"  - Company tags: {len(all_company_tags)}")
            print(f"  - Topic tags: {len(all_topic_tags)}")
        
        # Check pivot tables match tags
        company_pivot = self.run_dir / "company_pivot.csv"
        if company_pivot.exists():
            df = pd.read_csv(company_pivot)
            pivot_companies = set(df.columns[1:])  # Exclude first column
            if pivot_companies == all_company_tags:
                self._pass("Pivot table companies match extracted tags")
            else:
                self._warn("Pivot table companies don't match extracted tags")
    
    def validate_metadata(self):
        """Validate metadata completeness"""
        print("\n5. Validating metadata...")
        
        required_metadata = [
            "source_url", "extraction_timestamp", "confidence",
            "chunk_index", "job_name", "cost"
        ]
        
        metadata_issues = Counter()
        
        for jsonl_file in self.run_dir.glob("*.jsonl"):
            with open(jsonl_file) as f:
                for line in f:
                    record = json.loads(line)
                    metadata = record.get("__metadata", {})
                    
                    for field in required_metadata:
                        if field not in metadata:
                            metadata_issues[f"Missing {field}"] += 1
        
        if metadata_issues:
            self._warn(f"Metadata issues found:")
            for issue, count in metadata_issues.most_common(5):
                print(f"  - {issue}: {count} occurrences")
        else:
            self._pass("All metadata fields present")
    
    def validate_cost_tracking(self):
        """Validate cost tracking and calculations"""
        print("\n6. Validating cost tracking...")
        
        # Load metrics file
        metrics_file = self.run_dir / "extraction_metrics.json"
        if not metrics_file.exists():
            self._fail("extraction_metrics.json not found")
            return
        
        metrics = json.loads(metrics_file.read_text())
        
        # Check cost fields
        if "total_cost" in metrics:
            total_cost = metrics["total_cost"]
            self._pass(f"Total cost tracked: ${total_cost:.4f}")
            
            if "total_extracted" in metrics and metrics["total_extracted"] > 0:
                avg_cost = total_cost / metrics["total_extracted"]
                self._pass(f"Average cost per record: ${avg_cost:.6f}")
        else:
            self._fail("Cost tracking not found in metrics")
        
        # Verify cost breakdown by provider
        if "cost_by_provider" in metrics:
            print("  Cost breakdown by provider:")
            for provider, cost in metrics["cost_by_provider"].items():
                print(f"    - {provider}: ${cost:.4f}")
    
    def validate_performance_metrics(self):
        """Validate performance metrics"""
        print("\n7. Validating performance metrics...")
        
        metrics_file = self.run_dir / "extraction_metrics.json"
        if not metrics_file.exists():
            return
        
        metrics = json.loads(metrics_file.read_text())
        
        # Check timing
        if "start_time" in metrics and "end_time" in metrics:
            duration = metrics.get("duration_seconds", 0)
            self._pass(f"Extraction completed in {duration:.1f} seconds")
            
            if "total_extracted" in metrics and duration > 0:
                throughput = metrics["total_extracted"] / duration
                self._pass(f"Throughput: {throughput:.2f} records/second")
        
        # Check bundle processing
        if "total_bundles" in metrics:
            self._pass(f"Processed {metrics['total_bundles']} bundles")
        
        # Check chunk statistics
        if "total_chunks" in metrics:
            self._pass(f"Processed {metrics['total_chunks']} text chunks")
    
    def _pass(self, message: str):
        """Record a passed test"""
        print(f"  ✅ {message}")
        self.results["tests_passed"] += 1
    
    def _fail(self, message: str):
        """Record a failed test"""
        print(f"  ❌ {message}")
        self.results["tests_failed"] += 1
        self.results["issues"].append(message)
    
    def _warn(self, message: str):
        """Record a warning"""
        print(f"  ⚠️  {message}")
        self.results["issues"].append(f"Warning: {message}")
    
    def print_summary(self):
        """Print validation summary"""
        print("\n" + "="*50)
        print("VALIDATION SUMMARY")
        print("="*50)
        print(f"Run ID: {self.run_id}")
        print(f"Tests Passed: {self.results['tests_passed']}")
        print(f"Tests Failed: {self.results['tests_failed']}")
        
        if self.results['tests_failed'] == 0:
            print("\n✅ All validation tests passed!")
        else:
            print(f"\n❌ {self.results['tests_failed']} tests failed")
            print("\nIssues found:")
            for issue in self.results["issues"][:10]:  # Show first 10
                print(f"  - {issue}")
        
        # Save results
        results_file = self.run_dir / "validation_results.json"
        results_file.write_text(json.dumps(self.results, indent=2))
        print(f"\nValidation results saved to: {results_file}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python test_phase3_validation.py <run_id>")
        print("Example: python test_phase3_validation.py phase3-20250729-abc123")
        sys.exit(1)
    
    validator = Phase3Validator(sys.argv[1])
    validator.validate_all()