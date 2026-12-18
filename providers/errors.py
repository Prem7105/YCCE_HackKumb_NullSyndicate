class ProviderError(RuntimeError):
    """An error safe to report without exposing request details or keys."""

    def __init__(self, provider, code, status=None):
        super().__init__(f"{provider}: {code}")
        self.provider = provider
        self.code = code
        self.status = status


def status_error(provider, status):
    return ProviderError(provider, "quota" if status in (402, 429) else "rejected", status)
