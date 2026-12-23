"""com.fastbee.common.utils.file.MimeTypeUtils (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/file/MimeTypeUtils.java)."""

from __future__ import annotations

from fastbee.web.errors import NullPointerException

IMAGE_PNG = "image/png"
IMAGE_JPG = "image/jpg"
IMAGE_JPEG = "image/jpeg"
IMAGE_BMP = "image/bmp"
IMAGE_GIF = "image/gif"

IMAGE_EXTENSION = ("bmp", "gif", "jpg", "jpeg", "png")
FLASH_EXTENSION = ("swf", "flv")
MEDIA_EXTENSION = ("swf", "flv", "mp3", "wav", "wma", "wmv", "mid", "avi", "mpg", "asf", "rm", "rmvb")
VIDEO_EXTENSION = ("mp4", "avi", "rmvb")
DEFAULT_ALLOWED_EXTENSION = (
    # 图片
    "bmp",
    "gif",
    "jpg",
    "jpeg",
    "png",
    # word excel powerpoint
    "doc",
    "docx",
    "xls",
    "xlsx",
    "ppt",
    "pptx",
    "html",
    "htm",
    "txt",
    # 压缩文件
    "rar",
    "zip",
    "gz",
    "bz2",
    # 视频格式
    "mp4",
    "avi",
    "rmvb",
    # pdf
    "pdf",
)

_BY_CONTENT_TYPE = {
    IMAGE_PNG: "png",
    IMAGE_JPG: "jpg",
    IMAGE_JPEG: "jpeg",
    IMAGE_BMP: "bmp",
    IMAGE_GIF: "gif",
}


def getExtension(prefix: str | None) -> str:  # noqa: N802
    """The extension of an image content type; anything else answers the empty string."""
    if prefix is None:  # the switch on a null string
        raise NullPointerException(None)
    return _BY_CONTENT_TYPE.get(prefix, "")
