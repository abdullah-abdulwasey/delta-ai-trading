from .ai_crypto_service import AICryptoService

class OpenAIService:
    """Wrapper matching the tutorial's OpenAIService interface."""
    def __init__(self, api_key: str = None):
        self.ai = AICryptoService(api_key=api_key)

    def get_chat_completion(self, data, instructions: str = None, model="gpt-4o-mini") -> str:
        return self.ai.get_chat_completion(data, instructions=instructions, model=model)
