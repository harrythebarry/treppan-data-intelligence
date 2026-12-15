class ServiceError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400):
        self.code, self.message, self.status_code = code, message, status_code
        super().__init__(message)


class ModelUnavailable(ServiceError):
    def __init__(
        self,
        message="Configure the Azure chat endpoint, deployment and API key in .env. Embeddings are optional for approved keyword context lookup.",
    ):
        super().__init__("model_unavailable", message, 503)
