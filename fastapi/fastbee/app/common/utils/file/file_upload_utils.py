"""com.fastbee.common.utils.file.FileUploadUtils (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/file/FileUploadUtils.java):
an uploaded part is checked for its name, its size and its extension, stored under a dated
directory with a generated name, and answered by its URL under /profile."""

from __future__ import annotations

import os
from typing import Any

from fastbee.app.common.config import ruo_yi_config
from fastbee.app.common.constant import constants
from fastbee.app.common.utils import date_utils, string_utils
from fastbee.app.common.utils.file import filename_utils, mime_type_utils
from fastbee.app.common.utils.uuid import seq
from fastbee.web.errors import JavaBaseException, NullPointerException
from fastbee.web.text import java_str

DEFAULT_MAX_SIZE = 50 * 1024 * 1024  # 默认大小 50M
DEFAULT_FILE_NAME_LENGTH = 100  # 默认的文件名最大长度 100

IMAGE = "com.fastbee.common.exception.file.InvalidExtensionException$InvalidImageExtensionException"
FLASH = "com.fastbee.common.exception.file.InvalidExtensionException$InvalidFlashExtensionException"
MEDIA = "com.fastbee.common.exception.file.InvalidExtensionException$InvalidMediaExtensionException"
VIDEO = "com.fastbee.common.exception.file.InvalidExtensionException$InvalidVideoExtensionException"
INVALID = "com.fastbee.common.exception.file.InvalidExtensionException"


class FileException(JavaBaseException):
    """The file module's BaseException: an i18n code with its arguments and no default message."""

    def __init__(self, code: str, args: tuple):
        super().__init__("file", code, args)


def getDefaultBaseDir() -> str | None:  # noqa: N802
    """默认上传的地址: the static defaultBaseDir field, RuoYiConfig.getProfile()."""
    return ruo_yi_config.RuoYiConfig.getProfile()


class FileSizeLimitExceededException(FileException):
    def __init__(self, defaultMaxSize: int):
        super().__init__("upload.exceed.maxSize", (defaultMaxSize,))


class FileNameLengthLimitExceededException(FileException):
    def __init__(self, defaultFileNameLength: int):
        super().__init__("upload.filename.exceed.length", (defaultFileNameLength,))


class InvalidExtensionException(JavaBaseException):
    """InvalidExtensionException and its four nested subclasses: the message names the file, its
    extension and the allowed ones."""

    def __init__(
        self, allowedExtension: Any, extension: str | None, filename: str | None, java_class: str = INVALID
    ):
        super().__init__(
            None,
            None,
            (),
            f"文件[{java_str(filename)}]后缀[{java_str(extension)}]不正确，请上传"
            f"[{', '.join(java_str(item) for item in allowedExtension)}]格式",
        )
        self.java_class = java_class  # the nested class is named in the stack trace only


def _java_length(text: str) -> int:
    """String.length(): UTF-16 code units."""
    return len(text.encode("utf-16-le")) // 2


def upload(baseDir: str | None, file: Any, allowedExtension: Any = None) -> str:
    """upload(baseDir, file, allowedExtension), the overload the controllers call; without the
    extensions, every default one is allowed."""
    if allowedExtension is None:
        allowedExtension = mime_type_utils.DEFAULT_ALLOWED_EXTENSION
    if file is None:  # file.getOriginalFilename() through null, before anything is checked
        raise NullPointerException(None)
    fileNamelength = _java_length(file.getOriginalFilename())  # requireNonNull: never null
    if fileNamelength > DEFAULT_FILE_NAME_LENGTH:
        raise FileNameLengthLimitExceededException(DEFAULT_FILE_NAME_LENGTH)
    assertAllowed(file, allowedExtension)
    fileName = extractFilename(file)
    absPath = getAbsoluteFile(baseDir, fileName)
    file.transferTo(absPath)
    return getPathFileName(baseDir, fileName)


def extractFilename(file: Any) -> str:  # noqa: N802
    """The stored name: the day's path, the base name, an underscore and the upload sequence."""
    return string_utils.format(
        "{}/{}_{}.{}",
        date_utils.datePath(),
        filename_utils.getBaseName(file.getOriginalFilename()),
        seq.getId(seq.uploadSeqType),
        getExtension(file),
    )


def getAbsoluteFile(uploadDir: str | None, fileName: str) -> Any:  # noqa: N802
    """The target file, its directory made when the file is not there yet."""
    desc = os.path.join(java_str(uploadDir), fileName)
    parent = os.path.dirname(desc)
    if not os.path.exists(desc) and not os.path.exists(parent):
        os.makedirs(parent)
    return desc


def getPathFileName(uploadDir: str | None, fileName: str) -> str:  # noqa: N802
    """The URL of the stored file: /profile, the directory below the profile root, the name."""
    dirLastIndex = len(java_str(ruo_yi_config.RuoYiConfig.getProfile())) + 1
    currentDir = string_utils.substring(uploadDir, dirLastIndex, 2**31 - 1)
    return constants.RESOURCE_PREFIX + "/" + currentDir + "/" + fileName


def assertAllowed(file: Any, allowedExtension: Any) -> None:  # noqa: N802
    size = file.getSize()
    if size > DEFAULT_MAX_SIZE:
        raise FileSizeLimitExceededException(DEFAULT_MAX_SIZE // 1024 // 1024)
    fileName = file.getOriginalFilename()
    extension = getExtension(file)
    if allowedExtension is not None and not isAllowedExtension(extension, allowedExtension):
        if allowedExtension is mime_type_utils.IMAGE_EXTENSION:
            raise InvalidExtensionException(allowedExtension, extension, fileName, IMAGE)
        elif allowedExtension is mime_type_utils.FLASH_EXTENSION:
            raise InvalidExtensionException(allowedExtension, extension, fileName, FLASH)
        elif allowedExtension is mime_type_utils.MEDIA_EXTENSION:
            raise InvalidExtensionException(allowedExtension, extension, fileName, MEDIA)
        elif allowedExtension is mime_type_utils.VIDEO_EXTENSION:
            raise InvalidExtensionException(allowedExtension, extension, fileName, VIDEO)
        raise InvalidExtensionException(allowedExtension, extension, fileName)


def isAllowedExtension(extension: str | None, allowedExtension: Any) -> bool:  # noqa: N802
    for str_ in allowedExtension:
        if str_.lower() == extension.lower():  # equalsIgnoreCase
            return True
    return False


def getExtension(file: Any) -> str | None:  # noqa: N802
    """The extension of the original name; when it has none, the one of the image content type."""
    extension = filename_utils.getExtension(file.getOriginalFilename())
    if string_utils.isEmpty(extension):
        contentType = file.getContentType()
        if contentType is None:  # Objects.requireNonNull
            raise NullPointerException(None)
        extension = mime_type_utils.getExtension(contentType)
    return extension
