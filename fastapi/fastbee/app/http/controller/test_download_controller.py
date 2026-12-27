"""com.fastbee.http.controller.TestDownloadController (springboot/fastbee-plugs/fastbee-http/src/main/java/com/fastbee/http/controller/TestDownloadController.java):
the download sample: the test image pulled from the development instance on 8080 and written where
Forest's @DownloadFile and the controller's FileUtils put it."""

from __future__ import annotations

from pathlib import Path

from fastbee.app.http import forest
from fastbee.web.jackson import HashMap

IMAGE = f"{forest.DEV_INSTANCE}/images/test-img.jpg"  # DownloadClient's baseURL + url
ARG_DIR = "D:\\TestDownload"  # the downloadFile("${0}") argument as the string arrives
# the @DownloadFile(dir = "D:\\TestDownload") literals: what Forest keeps of the annotation value,
# the escape doubled where the ${0} argument's backslashes stay single
ANNOTATION_DIR = "D:\\\\TestDownload"
BYTE_ARRAY_FILE = "D:\\TestDownload\\test-byte-array.jpg"  # new File("D:\\TestDownload\\test-byte-array.jpg")
STREAM_FILE = "D:\\TestDownload\\test-input-stream.jpg"  # new File("D:\\TestDownload\\test-input-stream.jpg")


def _write(body: bytes, target: str) -> None:
    """The write Forest's download and the controller's FileUtils both make: the parent directory
    created first when the target names one, else the literal (backslash) name of the cwd."""
    path = Path(target)
    if not path.parent.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)


class TestDownloadController:
    def downloadImage(self):  # noqa: N802
        """The controller methods of /download-image and /download-file make the same call,
        downloadClient.downloadFile("D:\\TestDownload", onProgress): Forest's @DownloadFile(dir =
        "${0}", filename = "target.zip") writes dir/target.zip."""
        _write(forest.request("GET", IMAGE).content, f"{ARG_DIR}/target.zip")
        return HashMap(status="ok")

    def downloadFile(self):  # noqa: N802
        _write(forest.request("GET", IMAGE).content, f"{ARG_DIR}/target.zip")
        return HashMap(status="ok")

    def downloadImageToByteArray(self):  # noqa: N802
        """downloadImageToByteArray(): the byte[] return, written by FileUtils.writeByteArrayToFile
        on the literal file name."""
        body = forest.request("GET", IMAGE).content
        _write(body, BYTE_ARRAY_FILE)
        return HashMap(status="ok")

    def downloadImageToByteArrayWithAnnotation(self):  # noqa: N802
        """downloadImageToByteArrayWithAnnotation(): the @DownloadFile copy first, then the
        controller's write of the returned byte[]."""
        body = forest.request("GET", IMAGE).content
        _write(body, f"{ANNOTATION_DIR}/temp.jpg")
        _write(body, BYTE_ARRAY_FILE)
        return HashMap(status="ok")

    def downloadImageToStream(self):  # noqa: N802
        """downloadImageToInputStream(): the @DownloadFile copy, then FileUtils's
        copyInputStreamToFile of the returned stream."""
        body = forest.request("GET", IMAGE).content
        _write(body, f"{ANNOTATION_DIR}/temp.jpg")
        _write(body, STREAM_FILE)
        return HashMap(status="ok")
