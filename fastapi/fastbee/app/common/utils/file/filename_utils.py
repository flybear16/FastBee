"""org.apache.commons.io.FilenameUtils, the two members FileUploadUtils calls: the name without
its directories, and without its extension."""

from __future__ import annotations


def getName(fileName: str | None) -> str | None:  # noqa: N802
    """The part after the last / or \\, or the whole text."""
    if fileName is None:
        return None
    return fileName[max(fileName.rfind("/"), fileName.rfind("\\")) + 1 :]


def _indexOfExtension(fileName: str | None) -> int:
    if fileName is None:
        return -1
    return fileName.rfind(".")


def getExtension(fileName: str | None) -> str | None:  # noqa: N802
    """The part after the last dot of the name, or the empty string; the empty string is not
    taken from a dot that only belongs to a directory."""
    if fileName is None:
        return None
    index = _indexOfExtension(getName(fileName))
    return "" if index == -1 else getName(fileName)[index + 1 :]


def getBaseName(fileName: str | None) -> str | None:  # noqa: N802
    """The name without its directories and without its extension."""
    if fileName is None:
        return None
    return removeExtension(getName(fileName))


def removeExtension(fileName: str | None) -> str | None:  # noqa: N802
    if fileName is None:
        return None
    index = _indexOfExtension(fileName)
    return fileName if index == -1 else fileName[:index]
