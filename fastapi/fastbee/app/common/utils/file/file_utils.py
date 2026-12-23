"""com.fastbee.common.utils.file.FileUtils (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/file/FileUtils.java):
the members the download endpoints call, the ones the upload endpoints call, and FileTypeUtils.getFileType(String).

The exception the download handlers catch is Java's own: the messages are read by the log, not
sent to the client, which only sees what had been written to the response before it."""

from __future__ import annotations

import os
from urllib.parse import quote

from fastbee.app.common.utils.file import mime_type_utils
from fastbee.web.errors import JavaError

APPLICATION_OCTET_STREAM_VALUE = "application/octet-stream"


def getFileType(fileName: str) -> str:  # noqa: N802
    """FileTypeUtils.getFileType: the text after the last dot, lower-cased; "" without a dot."""
    index = fileName.rfind(".")
    return "" if index < 0 else fileName[index + 1 :].lower()


def checkAllowDownload(resource: str | None) -> bool:  # noqa: N802
    """No parent directory in the name, and an extension among the default allowed ones."""
    if resource is None:  # getFileType(null) reads through null
        raise JavaError(None, "java.lang.NullPointerException")
    if ".." in resource:  # 禁止目录上跳级别
        return False
    return getFileType(resource) in mime_type_utils.DEFAULT_ALLOWED_EXTENSION  # 检查允许下载的文件规则


def setAttachmentResponseHeader(response, realFileName: str) -> None:  # noqa: N802
    """The three headers a download answers with: the exposed header names, the attachment itself
    under the percent-encoded name, and the same name on its own."""
    percentEncodedFileName = percentEncode(realFileName)
    contentDispositionValue = (
        f"attachment; filename={percentEncodedFileName};filename*=utf-8''{percentEncodedFileName}"
    )
    response.addHeader("Access-Control-Expose-Headers", "Content-Disposition,download-filename")
    response.setHeader("Content-disposition", contentDispositionValue)
    response.setHeader("download-filename", percentEncodedFileName)


def percentEncode(text: str) -> str:  # noqa: N802
    """URLEncoder.encode(s, "UTF-8") with the spaces written %20 instead of +."""
    return quote(text, safe=".-*_").replace("~", "%7E").replace("+", "%20")


def writeBytes(filePath: str, output) -> None:  # noqa: N802
    """The file's bytes to the stream in 1024-byte pieces, then the stream closed (a missing
    file is the FileNotFoundException the caller catches)."""
    source = open(filePath, "rb")  # noqa: SIM115  (a missing file raises FileNotFoundError)
    try:
        while chunk := source.read(1024):
            output.write(chunk)
    finally:
        source.close()
        close = getattr(output, "close", None)  # IOUtils.close(os)
        if close is not None:
            close()


def deleteFile(filePath: str) -> bool:  # noqa: N802
    """A file that exists is deleted; anything else answers false."""
    # 路径为文件且不为空则进行删除
    return os.path.isfile(filePath) and os.remove(filePath) is None


def getName(fileName: str | None) -> str | None:  # noqa: N802
    """The name after the last separator, of either kind."""
    if fileName is None:
        return None
    return fileName[max(fileName.rfind("/"), fileName.rfind("\\")) + 1 :]
