"""FileUploadUtils, MimeTypeUtils and Seq: the checks on an uploaded part, the name it is stored
under and the URL answered (com.fastbee.common.utils.file.FileUploadUtils, ...uuid.Seq)."""

from __future__ import annotations

import re

import pytest

from fastbee.app.common.config.ruo_yi_config import RuoYiConfig
from fastbee.app.common.utils import date_utils
from fastbee.app.common.utils.file import file_upload_utils, filename_utils, mime_type_utils
from fastbee.app.common.utils.uuid import seq
from fastbee.web.errors import NullPointerException

PROFILE = "/home/east/ws2026/FastBee/uploadPath"


class Part:
    """An uploaded part as the dispatcher wraps it: a name, a content type and the bytes."""

    def __init__(self, filename: str | None, content_type: str | None, data: bytes = b"x"):
        self.filename, self.contentType, self.data = filename, content_type, data
        self.written: str | None = None

    def getOriginalFilename(self) -> str | None:
        return self.filename

    def getContentType(self) -> str | None:
        return self.contentType

    def getSize(self) -> int:
        return len(self.data)

    def transferTo(self, dest) -> None:
        self.written = str(dest)


@pytest.fixture(autouse=True)
def a_day(monkeypatch):
    RuoYiConfig.configure({"profile": PROFILE})
    monkeypatch.setattr(date_utils, "datePath", lambda: "2018/08/08")
    monkeypatch.setattr(date_utils, "dateTimeNow", lambda pattern=date_utils.YYYYMMDDHHMMSS: "20180808101010")
    seq._counters[seq.uploadSeqType] = 1
    seq._counters[seq.commSeqType] = 1


AVATAR = f"{PROFILE}/avatar"


def test_an_image_is_stored_under_the_day_and_answered_by_its_url(tmp_path):
    part = Part("me.png", "image/png")
    url = file_upload_utils.upload(AVATAR, part, mime_type_utils.IMAGE_EXTENSION)
    assert url == "/profile/avatar/2018/08/08/me_20180808101010A001.png"
    assert part.written == f"{AVATAR}/2018/08/08/me_20180808101010A001.png"


def test_the_extension_is_the_names_and_the_content_types_when_the_name_has_none():
    assert file_upload_utils.upload(
        AVATAR, Part("photo.JPG", None), mime_type_utils.IMAGE_EXTENSION
    ).endswith("photo_20180808101010A001.JPG")
    assert file_upload_utils.upload(AVATAR, Part("photo", "image/jpeg"), mime_image()).endswith(
        "photo_20180808101010A002.jpeg"
    )
    with pytest.raises(NullPointerException):  # no extension and no content type: requireNonNull
        file_upload_utils.upload(AVATAR, Part("photo", None), mime_image())


def mime_image():
    return mime_type_utils.IMAGE_EXTENSION


def test_a_disallowed_extension_names_the_allowed_ones():
    with pytest.raises(file_upload_utils.InvalidExtensionException) as refused:
        file_upload_utils.upload(AVATAR, Part("notes.txt", "text/plain"), mime_image())
    assert refused.value.message == "文件[notes.txt]后缀[txt]不正确，请上传[bmp, gif, jpg, jpeg, png]格式"
    assert refused.value.java_class.endswith("$InvalidImageExtensionException")


def test_a_name_of_more_than_a_hundred_characters_is_refused():
    with pytest.raises(file_upload_utils.FileNameLengthLimitExceededException) as refused:
        file_upload_utils.upload(AVATAR, Part("n" * 101 + ".png", None), mime_image())
    assert refused.value.message == "上传的文件名最长100个字符"


def test_the_upload_sequence_is_padded_to_three_and_starts_over_after_999():
    assert seq.getId(seq.uploadSeqType) == "20180808101010A001"
    assert seq.getId() == "20180808101010A001"  # the common counter stays apart
    seq._counters[seq.uploadSeqType] = 999
    assert seq.getId(seq.uploadSeqType) == "20180808101010A999"
    assert seq.getId(seq.uploadSeqType) == "20180808101010A001"
    assert seq._counters[seq.uploadSeqType] == 2


def test_the_url_is_the_profile_root_plus_the_directory_below_it():
    assert re.fullmatch(
        r"/profile/\w+/2018/08/08/\w+_20180808101010A001\.gif",
        file_upload_utils.upload(f"{PROFILE}/upload", Part("a.gif", None), mime_image()),
    )


def test_filename_utils_reads_the_name_without_directories_and_extension():
    assert filename_utils.getBaseName("C:\\dir\\report.tar.gz") == "report.tar"
    assert filename_utils.getExtension("/tmp/a/b.png") == "png"
    assert filename_utils.getExtension("noext") == ""
    assert filename_utils.getExtension(".bashrc") == "bashrc"
