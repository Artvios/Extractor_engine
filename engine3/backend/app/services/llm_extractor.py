"""LLM extraction service with multi-provider support"""

import json
import asyncio
from typing import List, Dict, Any, Optional
from datetime import datetime
from dataclasses import dataclass
import httpx
from pathlib import Path

from ..models.phase3_config import LLMConfig, LLMProvider
from ..utils.logging import broadcast_log
from ..utils.metrics import record_metric


@dataclass
class ExtractionResponse:
    """Response from LLM extraction"""
    success: bool
    data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    model_used: str = ""
    tokens_used: int = 0
    cost: float = 0.0
    duration_ms: int = 0
    

class LLMExtractor:
    """Multi-provider LLM extraction service"""
    
    # Approximate costs per 1K tokens (in USD)
    COST_PER_1K_TOKENS = {
        # OpenAI
        "gpt-4o": {"input": 0.005, "output": 0.015},
        "gpt-4o-mini": {"input": 0.00015, "output": 0.0006},
        "gpt-4-turbo": {"input": 0.01, "output": 0.03},
        "gpt-3.5-turbo": {"input": 0.0005, "output": 0.0015},
        
        # Anthropic
        "claude-3-opus": {"input": 0.015, "output": 0.075},
        "claude-3-sonnet": {"input": 0.003, "output": 0.015},
        "claude-3-haiku": {"input": 0.00025, "output": 0.00125},
        
        # Google
        "gemini-pro": {"input": 0.0005, "output": 0.0015},
        "gemini-pro-vision": {"input": 0.0005, "output": 0.0015},
    }
    
    def __init__(self, config: LLMConfig, prompt_dir: str = "prompts/phase3"):
        self.config = config
        self.prompt_dir = Path(prompt_dir)
        
        # Initialize HTTP client with auth
        self.headers = self._get_headers()
        
        # Semaphore for rate limiting
        self.semaphore = asyncio.Semaphore(5)  # Max 5 concurrent requests
    
    def _get_headers(self) -> Dict[str, str]:
        """Get provider-specific headers"""
        if self.config.provider == LLMProvider.OPENAI:
            return {
                "Authorization": f"Bearer {self.config.api_key}",
                "Content-Type": "application/json"
            }
        elif self.config.provider == LLMProvider.ANTHROPIC:
            return {
                "x-api-key": self.config.api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json"
            }
        elif self.config.provider == LLMProvider.GOOGLE:
            # Google uses API key in URL params
            return {"Content-Type": "application/json"}
        else:
            return {}
    
    def _get_api_url(self) -> str:
        """Get provider API URL"""
        if self.config.api_url:
            return self.config.api_url
        
        if self.config.provider == LLMProvider.OPENAI:
            return "https://api.openai.com/v1/chat/completions"
        elif self.config.provider == LLMProvider.ANTHROPIC:
            return "https://api.anthropic.com/v1/messages"
        elif self.config.provider == LLMProvider.GOOGLE:
            return f"https://generativelanguage.googleapis.com/v1beta/models/{self.config.model}:generateContent"
        else:
            raise ValueError(f"Unknown provider: {self.config.provider}")
    
    async def load_prompt_template(self, prompt_name: str) -> str:
        """Load prompt template from file"""
        prompt_path = self.prompt_dir / f"{prompt_name}.txt"
        
        if prompt_path.exists():
            return prompt_path.read_text(encoding='utf-8')
        else:
            # Default prompt template
            return """Extract structured information from the following text.
            
Output the data as valid JSON matching the provided schema.

Text:
{{content}}

Schema:
{{schema}}

Output:"""
    
    def render_prompt(
        self,
        template: str,
        content: str,
        schema: Dict[str, Any],
        additional_context: Dict[str, Any] = None
    ) -> str:
        """Render prompt template with variables"""
        # Simple template rendering (could use Jinja2 for more complex templates)
        prompt = template
        
        # Replace placeholders
        prompt = prompt.replace("{{content}}", content)
        prompt = prompt.replace("{{schema}}", json.dumps(schema, indent=2))
        
        # Replace additional context variables
        if additional_context:
            for key, value in additional_context.items():
                prompt = prompt.replace(f"{{{{{key}}}}}", str(value))
        
        return prompt
    
    def _build_request_payload(
        self,
        prompt: str,
        schema: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Build provider-specific request payload"""
        if self.config.provider == LLMProvider.OPENAI:
            payload = {
                "model": self.config.model,
                "messages": [
                    {
                        "role": "system",
                        "content": "You are a data extraction assistant. Extract information according to the schema and output valid JSON only."
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                "temperature": self.config.temperature,
                "max_tokens": self.config.max_tokens,
                "response_format": {"type": "json_object"}  # Force JSON output
            }
            
            # Add JSON schema if model supports it
            if self.config.model.startswith("gpt-4"):
                payload["functions"] = [{
                    "name": "extract_data",
                    "parameters": schema
                }]
                payload["function_call"] = {"name": "extract_data"}
                
        elif self.config.provider == LLMProvider.ANTHROPIC:
            payload = {
                "model": self.config.model,
                "messages": [
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                "max_tokens": self.config.max_tokens,
                "temperature": self.config.temperature,
                "system": "You are a data extraction assistant. Extract information according to the schema and output valid JSON only."
            }
            
        elif self.config.provider == LLMProvider.GOOGLE:
            payload = {
                "contents": [{
                    "parts": [{
                        "text": f"Extract information according to this schema and output valid JSON only:\n{prompt}"
                    }]
                }],
                "generationConfig": {
                    "temperature": self.config.temperature,
                    "maxOutputTokens": self.config.max_tokens,
                }
            }
        
        return payload
    
    def _parse_response(
        self,
        response: Dict[str, Any],
        schema: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """Parse provider-specific response to extract JSON data"""
        try:
            if self.config.provider == LLMProvider.OPENAI:
                # Check for function call response
                if "choices" in response and response["choices"]:
                    choice = response["choices"][0]
                    
                    if "function_call" in choice.get("message", {}):
                        # Function call response
                        args_str = choice["message"]["function_call"]["arguments"]
                        return json.loads(args_str)
                    else:
                        # Regular response
                        content = choice["message"]["content"]
                        # Try to extract JSON from content
                        return self._extract_json_from_text(content)
                        
            elif self.config.provider == LLMProvider.ANTHROPIC:
                if "content" in response and response["content"]:
                    content = response["content"][0]["text"]
                    return self._extract_json_from_text(content)
                    
            elif self.config.provider == LLMProvider.GOOGLE:
                if "candidates" in response and response["candidates"]:
                    content = response["candidates"][0]["content"]["parts"][0]["text"]
                    return self._extract_json_from_text(content)
                    
        except Exception as e:
            # Log parsing error but don't fail
            pass
        
        return None
    
    def _extract_json_from_text(self, text: str) -> Optional[Dict[str, Any]]:
        """Extract JSON object from text response"""
        # Try to find JSON in the text
        text = text.strip()
        
        # Look for JSON markers
        json_start = text.find('{')
        json_end = text.rfind('}')
        
        if json_start >= 0 and json_end > json_start:
            json_str = text[json_start:json_end + 1]
            try:
                return json.loads(json_str)
            except:
                pass
        
        # Try parsing the whole text as JSON
        try:
            return json.loads(text)
        except:
            pass
        
        return None
    
    def _calculate_cost(self, model: str, input_tokens: int, output_tokens: int) -> float:
        """Calculate extraction cost based on token usage"""
        if model not in self.COST_PER_1K_TOKENS:
            # Default cost if model not found
            return (input_tokens + output_tokens) * 0.001 / 1000
        
        costs = self.COST_PER_1K_TOKENS[model]
        input_cost = (input_tokens / 1000) * costs["input"]
        output_cost = (output_tokens / 1000) * costs["output"]
        
        return input_cost + output_cost
    
    async def extract(
        self,
        run_id: str,
        content: str,
        prompt_name: str,
        schema: Dict[str, Any],
        additional_context: Dict[str, Any] = None
    ) -> ExtractionResponse:
        """
        Extract structured data from content using LLM
        
        Args:
            run_id: Run identifier
            content: Text content to extract from
            prompt_name: Name of prompt template to use
            schema: JSON schema for extraction
            additional_context: Additional variables for prompt
            
        Returns:
            ExtractionResponse with extracted data or error
        """
        async with self.semaphore:
            start_time = datetime.utcnow()
            
            try:
                # Load and render prompt
                template = await self.load_prompt_template(prompt_name)
                prompt = self.render_prompt(template, content, schema, additional_context)
                
                # Log if configured
                if self.config.log_prompts:
                    await broadcast_log(
                        run_id,
                        f"Prompt ({len(prompt)} chars): {prompt[:200]}...",
                        "DEBUG"
                    )
                
                # Build request
                payload = self._build_request_payload(prompt, schema)
                url = self._get_api_url()
                
                # Add API key for Google
                if self.config.provider == LLMProvider.GOOGLE:
                    url += f"?key={self.config.api_key}"
                
                # Make API request with retries
                for attempt in range(self.config.max_retries):
                    try:
                        async with httpx.AsyncClient(timeout=self.config.timeout) as client:
                            response = await client.post(
                                url,
                                headers=self.headers,
                                json=payload
                            )
                            
                            if response.status_code == 200:
                                response_data = response.json()
                                
                                # Parse extracted data
                                extracted_data = self._parse_response(response_data, schema)
                                
                                if extracted_data:
                                    # Calculate metrics
                                    duration_ms = int((datetime.utcnow() - start_time).total_seconds() * 1000)
                                    
                                    # Estimate tokens (actual usage in response for some providers)
                                    input_tokens = len(prompt) // 4  # Rough estimate
                                    output_tokens = len(json.dumps(extracted_data)) // 4
                                    
                                    if self.config.provider == LLMProvider.OPENAI and "usage" in response_data:
                                        input_tokens = response_data["usage"]["prompt_tokens"]
                                        output_tokens = response_data["usage"]["completion_tokens"]
                                    
                                    cost = self._calculate_cost(
                                        self.config.model,
                                        input_tokens,
                                        output_tokens
                                    )
                                    
                                    # Record metrics
                                    await record_metric(
                                        run_id,
                                        'llm_extraction',
                                        'duration_ms',
                                        duration_ms,
                                        {
                                            'provider': self.config.provider.value,
                                            'model': self.config.model,
                                            'success': True
                                        }
                                    )
                                    
                                    await record_metric(
                                        run_id,
                                        'llm_cost',
                                        'usd',
                                        cost,
                                        {'provider': self.config.provider.value}
                                    )
                                    
                                    return ExtractionResponse(
                                        success=True,
                                        data=extracted_data,
                                        model_used=self.config.model,
                                        tokens_used=input_tokens + output_tokens,
                                        cost=cost,
                                        duration_ms=duration_ms
                                    )
                                else:
                                    error_msg = "Failed to parse extraction response"
                                    
                            else:
                                error_msg = f"API error: {response.status_code} - {response.text[:200]}"
                                
                                # Check for rate limit
                                if response.status_code == 429 and attempt < self.config.max_retries - 1:
                                    await asyncio.sleep(2 ** attempt)  # Exponential backoff
                                    continue
                                    
                    except asyncio.TimeoutError:
                        error_msg = f"Timeout after {self.config.timeout}s"
                    except Exception as e:
                        error_msg = f"Request error: {str(e)}"
                    
                    # Retry with backoff
                    if attempt < self.config.max_retries - 1:
                        await asyncio.sleep(1 * (attempt + 1))
                
                # All attempts failed
                await broadcast_log(
                    run_id,
                    f"LLM extraction failed: {error_msg}",
                    "ERROR"
                )
                
                return ExtractionResponse(
                    success=False,
                    error=error_msg,
                    model_used=self.config.model,
                    duration_ms=int((datetime.utcnow() - start_time).total_seconds() * 1000)
                )
                
            except Exception as e:
                error_msg = f"Extraction error: {str(e)}"
                await broadcast_log(run_id, error_msg, "ERROR")
                
                return ExtractionResponse(
                    success=False,
                    error=error_msg,
                    model_used=self.config.model,
                    duration_ms=int((datetime.utcnow() - start_time).total_seconds() * 1000)
                )