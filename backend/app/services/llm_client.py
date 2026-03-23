"""Dual-provider LLM client supporting AWS Bedrock (Claude) and Google Vertex AI (Gemini)."""
import json
import logging
import re
import time

from app.config import settings

_MAX_RETRIES = 3
_RETRY_DELAYS = [5, 15, 30]  # seconds

logger = logging.getLogger(__name__)


class LLMClient:
    def __init__(self, provider: str | None = None, model_id: str | None = None):
        self.provider = provider or settings.LLM_PROVIDER
        self._model_id_override = model_id
        if self.provider == "bedrock":
            self._init_bedrock()
        elif self.provider == "vertex":
            self._init_vertex()
        else:
            raise ValueError(f"Unsupported LLM provider: {self.provider}")

    def _init_bedrock(self):
        import boto3
        from botocore.config import Config

        boto_config = Config(read_timeout=600, connect_timeout=10, retries={"max_attempts": 2})
        kwargs = {"region_name": settings.AWS_REGION, "config": boto_config}
        if settings.AWS_ACCESS_KEY_ID and settings.AWS_SECRET_ACCESS_KEY:
            kwargs["aws_access_key_id"] = settings.AWS_ACCESS_KEY_ID
            kwargs["aws_secret_access_key"] = settings.AWS_SECRET_ACCESS_KEY
        self._bedrock = boto3.client("bedrock-runtime", **kwargs)
        self._model_id = self._model_id_override or settings.BEDROCK_MODEL_ID

    def _init_vertex(self):
        from google.cloud import aiplatform
        from vertexai.generative_models import GenerativeModel

        aiplatform.init(
            project=settings.GCP_PROJECT_ID,
            location=settings.GCP_LOCATION,
        )
        self._vertex_model = GenerativeModel(self._model_id_override or settings.VERTEX_MODEL_ID)

    def generate(self, system_prompt: str, user_prompt: str, max_tokens: int | None = None) -> str:
        max_tokens = max_tokens or settings.LLM_MAX_TOKENS
        last_exc = None
        for attempt in range(_MAX_RETRIES):
            try:
                if self.provider == "bedrock":
                    return self._generate_bedrock(system_prompt, user_prompt, max_tokens)
                else:
                    return self._generate_vertex(system_prompt, user_prompt, max_tokens)
            except Exception as e:
                last_exc = e
                is_rate_limit = "429" in str(e) or "ResourceExhausted" in type(e).__name__ or "throttl" in str(e).lower()
                if is_rate_limit and attempt < _MAX_RETRIES - 1:
                    delay = _RETRY_DELAYS[attempt]
                    logger.warning("Rate limit hit (attempt %d/%d), retrying in %ds: %s", attempt + 1, _MAX_RETRIES, delay, e)
                    time.sleep(delay)
                else:
                    raise
        raise last_exc  # unreachable, but satisfies type checker

    def generate_json(self, system_prompt: str, user_prompt: str, max_tokens: int | None = None) -> dict:
        raw = self.generate(system_prompt, user_prompt, max_tokens)
        try:
            return self._parse_json(raw)
        except (json.JSONDecodeError, ValueError) as first_err:
            logger.warning("JSON parse failed (%s), attempting auto-repair", first_err)
            # Try auto-repair first (no LLM call needed)
            try:
                return self._repair_json(raw)
            except (json.JSONDecodeError, ValueError):
                pass
            # Fall back to LLM repair
            logger.warning("Auto-repair failed, retrying with LLM repair prompt")
            repair_prompt = (
                "The following text was supposed to be valid JSON but failed to parse. "
                "Please fix it and return ONLY valid JSON, no other text:\n\n" + raw
            )
            raw2 = self.generate("Return only valid JSON.", repair_prompt, max_tokens)
            try:
                return self._parse_json(raw2)
            except (json.JSONDecodeError, ValueError):
                return self._repair_json(raw2)

    def _parse_json(self, text: str) -> dict:
        text = self._strip_fences(text)
        return json.loads(text)

    def _repair_json(self, text: str) -> dict:
        """Try common fixes for malformed JSON from LLMs."""
        text = self._strip_fences(text)

        # Fix trailing commas before } or ]
        text = re.sub(r',\s*([}\]])', r'\1', text)

        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # If JSON is truncated, close open brackets/braces in correct order
        # Track what was opened using a stack
        stack = []
        in_string = False
        escape = False
        for ch in text:
            if escape:
                escape = False
                continue
            if ch == '\\' and in_string:
                escape = True
                continue
            if ch == '"':
                in_string = not in_string
                continue
            if in_string:
                continue
            if ch in ('{', '['):
                stack.append('}' if ch == '{' else ']')
            elif ch in ('}', ']') and stack:
                stack.pop()

        if stack or in_string:
            # Close unterminated string
            if in_string:
                text += '"'
            # Remove trailing incomplete key-value pair
            text = re.sub(r',\s*"[^"]*"\s*:\s*"[^"]*"?\s*$', '', text)
            text = re.sub(r',\s*"[^"]*"\s*:?\s*$', '', text)
            text = text.rstrip().rstrip(',')
            text += ''.join(reversed(stack))

        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # Last resort: extract the first complete top-level JSON object
        match = re.search(r'\{', text)
        if match:
            depth = 0
            start = match.start()
            for i in range(start, len(text)):
                if text[i] == '{':
                    depth += 1
                elif text[i] == '}':
                    depth -= 1
                    if depth == 0:
                        candidate = text[start:i + 1]
                        candidate = re.sub(r',\s*([}\]])', r'\1', candidate)
                        return json.loads(candidate)

        raise json.JSONDecodeError("Could not repair JSON", text, 0)

    @staticmethod
    def _strip_fences(text: str) -> str:
        """Strip markdown code fences if present."""
        text = text.strip()
        if text.startswith("```"):
            lines = text.split("\n")
            lines = [l for l in lines if not l.strip().startswith("```")]
            text = "\n".join(lines).strip()
        return text

    def _generate_bedrock(self, system_prompt: str, user_prompt: str, max_tokens: int) -> str:
        body = json.dumps({
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": max_tokens,
            "temperature": settings.LLM_TEMPERATURE,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        })
        response = self._bedrock.invoke_model(
            modelId=self._model_id,
            body=body,
            contentType="application/json",
            accept="application/json",
        )
        result = json.loads(response["body"].read())
        return result["content"][0]["text"]

    def _generate_vertex(self, system_prompt: str, user_prompt: str, max_tokens: int) -> str:
        from vertexai.generative_models import GenerationConfig

        config = GenerationConfig(
            max_output_tokens=max_tokens,
            temperature=settings.LLM_TEMPERATURE,
        )
        full_prompt = f"{system_prompt}\n\n{user_prompt}"
        response = self._vertex_model.generate_content(full_prompt, generation_config=config)
        return response.text
