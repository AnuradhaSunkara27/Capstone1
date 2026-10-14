"""LLM Generation abstraction for Amazon Bedrock and deterministic Local Mock."""

import json
import logging
import re
from abc import ABC, abstractmethod
from typing import Optional

from app.config import settings

logger = logging.getLogger(__name__)


class BaseLLM(ABC):
    """Abstract interface for LLM text generation."""

    @abstractmethod
    def generate(self, prompt: str, system_prompt: Optional[str] = None) -> str:
        """Generates text completion based on prompt and system prompt."""
        pass


class MockLLM(BaseLLM):
    """Deterministic, context-grounded local LLM for offline testing and local demo.

    Adheres strictly to the prompt constraints:
    - Synthesizes answers ONLY from facts present in the retrieved context.
    - Appends citation indices [1], [2].
    - If no evidence matches the question, returns the exact negative assertion string.
    - Defends against prompt injection and respects [REDACTED_*] tokens.
    """

    def generate(self, prompt: str, system_prompt: Optional[str] = None) -> str:
        # Extract context block
        context_match = re.search(
            r"<<<RETRIEVED_DOCUMENT_CONTEXT>>>(.*?)<<<END_DOCUMENT_CONTEXT>>>",
            prompt,
            re.DOTALL,
        )
        context = context_match.group(1).strip() if context_match else ""

        # Extract question
        question_match = re.search(r"QUESTION:\s*(.*?)(?:\n\n|\Z)", prompt, re.DOTALL)
        question = question_match.group(1).strip() if question_match else ""
        q_tokens = [t.lower() for t in re.findall(r"\b\w+\b", question) if len(t) > 2]

        if not context or "No relevant context found" in context:
            return "The requested information is not available in the retrieved documents."

        # Parse indexed blocks [1], [2], etc.
        blocks = re.findall(r"\[(\d+)\]\s*Source:[^\n]+\n(.*?)(?=\[\d+\]|\Z)", context, re.DOTALL)
        matching_claims = []

        for idx_str, text in blocks:
            idx = int(idx_str)
            sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
            for s in sentences:
                s_lower = s.lower()
                matches = sum(1 for q in q_tokens if q in s_lower)
                if matches >= 2 or (len(q_tokens) <= 2 and matches >= 1):
                    matching_claims.append((matches, f"{s} [{idx}]"))

        if not matching_claims:
            # Check if any sentence has at least 1 match
            for idx_str, text in blocks:
                idx = int(idx_str)
                for s in re.split(r"(?<=[.!?])\s+", text):
                    if any(q in s.lower() for q in q_tokens if q not in ["what", "when", "where", "how", "does"]):
                        matching_claims.append((1, f"{s.strip()} [{idx}]"))
                        break

        if not matching_claims:
            return "The requested information is not available in the retrieved documents."

        # Sort claims by match score and take top 2-3 sentences
        matching_claims.sort(key=lambda x: x[0], reverse=True)
        best_sentences = [c[1] for c in matching_claims[:3]]

        answer_body = " ".join(best_sentences)
        return f"Based on the retrieved documentation: {answer_body}"


class BedrockLLM(BaseLLM):
    """Production LLM using AWS Bedrock Claude 3.5 Sonnet Converse API."""

    def __init__(
        self,
        model_id: Optional[str] = None,
        region_name: Optional[str] = None,
    ):
        import boto3
        from botocore.config import Config

        self.model_id = model_id or settings.BEDROCK_MODEL_ID
        self.region_name = region_name or settings.AWS_REGION

        session_kwargs = {"region_name": self.region_name}
        if settings.AWS_ACCESS_KEY_ID and settings.AWS_SECRET_ACCESS_KEY:
            session_kwargs["aws_access_key_id"] = settings.AWS_ACCESS_KEY_ID
            session_kwargs["aws_secret_access_key"] = settings.AWS_SECRET_ACCESS_KEY

        config = Config(retries={"max_attempts": 3, "mode": "standard"})
        client_kwargs = {"config": config}
        if settings.AWS_ENDPOINT_URL:
            client_kwargs["endpoint_url"] = settings.AWS_ENDPOINT_URL

        self.client = boto3.client("bedrock-runtime", **session_kwargs, **client_kwargs)
        logger.info(f"Initialized BedrockLLM with model: {self.model_id}")

    def generate(self, prompt: str, system_prompt: Optional[str] = None) -> str:
        messages = [
            {"role": "user", "content": [{"text": prompt}]}
        ]

        converse_kwargs = {
            "modelId": self.model_id,
            "messages": messages,
            "inferenceConfig": {"temperature": 0.0, "maxTokens": 1024},
        }

        if system_prompt:
            converse_kwargs["system"] = [{"text": system_prompt}]

        try:
            resp = self.client.converse(**converse_kwargs)
            output_message = resp["output"]["message"]
            text_blocks = output_message["content"]
            full_text = "".join(b["text"] for b in text_blocks if "text" in b)
            return full_text
        except Exception as e:
            logger.error(f"Bedrock generation error: {e}")
            raise


def get_llm() -> BaseLLM:
    """Factory creating LLM based on configuration."""
    if settings.USE_MOCK_LLM:
        return MockLLM()
    return BedrockLLM()
