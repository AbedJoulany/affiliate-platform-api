class AliExpressAPIError(Exception):
    def __init__(
        self,
        message: str,
        *,
        code: str | int | None = None,
        http_status: int | None = None,
    ) -> None:
        self.message = message
        self.code = code
        self.http_status = http_status
        super().__init__(message)


class AliExpressRateLimitError(AliExpressAPIError):
    pass


class AliExpressCredentialsError(AliExpressAPIError):
    pass


class AliExpressImageSearchNotSupportedError(AliExpressAPIError):
    pass
