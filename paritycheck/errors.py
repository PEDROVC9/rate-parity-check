"""Errors raised when the file cannot be read at all."""

from __future__ import annotations


class ParityCheckError(Exception):
    """Base class, so a caller can catch everything this package raises."""


class FileFormatError(ParityCheckError):
    """The file is not a format this tool can open."""


class EmptyFileError(ParityCheckError):
    """The file opened but holds no rate observations to check."""


class MissingColumnError(ParityCheckError):
    """A column this tool cannot work without is absent.

    Unlike the other two, this one is about meaning rather than format: a
    rate shop export with no channel column is a readable file that cannot
    answer the only question being asked of it.
    """
