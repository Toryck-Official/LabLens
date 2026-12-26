"""Keep usage metadata separate from the message sent back to the model."""
from dataclasses import dataclass

from openai.types.chat import ChatCompletion, ChatCompletionMessage


@dataclass(frozen=True)
class LLMResult:
    message: ChatCompletionMessage
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None

    @classmethod
    def from_response(cls, response: ChatCompletion) -> "LLMResult":
        message = response.choices[0].message
        usage = response.usage
        if usage is None:
            return cls(message)
        return cls(message, usage.prompt_tokens, usage.completion_tokens, usage.total_tokens)
