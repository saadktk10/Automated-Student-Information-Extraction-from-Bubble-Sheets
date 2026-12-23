"""Errors a stage raises when a sheet cannot go on. Each message tells a person what to do next.

Messages never contain names or ID numbers (rule 12).
"""


class PipelineError(Exception):
    """A sheet cannot be processed. `str(error)` is safe to show to a user."""


class UnsupportedFile(PipelineError):
    """Wrong type, corrupt, or too large."""


class PageNotFound(PipelineError):
    """No usable page in the image."""


class EngineError(PipelineError):
    """An OCR engine crashed. The caller tries something else or flags the sheet."""
