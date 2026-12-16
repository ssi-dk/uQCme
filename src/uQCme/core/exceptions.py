"""
Custom exceptions for uQCme.
"""


# Base exception for all uQCme errors.
class UQCMeError(Exception):
    pass


# Raised when there is an issue with the configuration.
class ConfigError(UQCMeError):
    pass


# Raised when there is an issue loading data or files.
class DataLoadError(UQCMeError):
    def __init__(
        self,
        message: str,
        error_type: str | None = None,
        status_code: int | None = None,
        debug_info=None,
    ):
        super().__init__(message)
        self.error_type = error_type  # 'timeout', '502', 'http_error', etc.
        self.status_code = status_code
        self.debug_info = debug_info


# Raised when data validation fails.
class ValidationError(UQCMeError):
    pass


# Raised when an error occurs during QC processing.
class ProcessingError(UQCMeError):
    pass
