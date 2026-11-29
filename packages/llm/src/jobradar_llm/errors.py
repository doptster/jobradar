class LLMError(RuntimeError):
    """Provider failed (network, auth, malformed output)."""


class LLMRefusal(LLMError):
    """The model declined the request."""


class LLMNotConfigured(LLMError):
    """No API key / endpoint configured — features degrade gracefully."""
