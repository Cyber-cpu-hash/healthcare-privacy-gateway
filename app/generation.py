"""Server-selected provider; never fall back to another cloud automatically."""
import os
from app import bedrock, openai_provider
from app.bedrock import GenerationError


def settings_from_environment():
    provider = os.environ.get("GENERATION_PROVIDER", "bedrock")
    if provider == "bedrock":
        return bedrock.BedrockSettings.from_environment()
    if provider == "openai":
        return openai_provider.OpenAISettings.from_environment()
    raise GenerationError("GENERATION_CONFIGURATION_ERROR")


def validate_payload(text, settings):
    if isinstance(settings, openai_provider.OpenAISettings):
        return openai_provider.responses_payload(text, settings.model_id)
    return bedrock.converse_payload(text, settings.model_id)


def generate(text, settings):
    if isinstance(settings, openai_provider.OpenAISettings):
        return openai_provider.generate(text, settings)
    return bedrock.generate(text, settings)
