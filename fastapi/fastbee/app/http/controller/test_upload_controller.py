"""com.fastbee.http.controller.TestUploadController (springboot/fastbee-plugs/fastbee-http/src/main/java/com/fastbee/http/controller/TestUploadController.java):
the upload sample: a part written under ${fastbee.profile}/upload, and the client uploads that
fail on the classpath image the deployed jar does not carry."""

from __future__ import annotations

from fastbee.app.http import forest
from fastbee.settings import settings
from fastbee.web import container
from fastbee.web.errors import JavaError
from fastbee.web.jackson import HashMap, LinkedHashMap

FILE_NOT_FOUND = "java.io.FileNotFoundException"


def _resource_missing(path: str) -> str:
    """ClassPathResource#getFile's message for a resource the jar does not carry."""
    return f"class path resource [{path}] cannot be resolved to URL because it does not exist"


def append_web_path(src: str, *add_paths: str) -> str:
    """com.fastbee.http.utils.PathUtil.appendWebPath."""
    result = src
    for add_path in add_paths:
        if result.endswith("/"):
            result = result[: -len("/")]
        result += add_path if add_path.startswith("/") else "/" + add_path
    return result


class TestUploadController:
    def __init__(self) -> None:
        self.uploadPath = str(settings.get("fastbee.profile"))  # @Value("${fastbee.profile}")
        self.fileService = container.bean("com.fastbee.http.service.FileService")

    def hello(self):
        return "hello"

    def upload(self, file, request) -> HashMap:  # noqa: N802
        web_file_path = append_web_path("upload", file.getOriginalFilename())
        file_path = append_web_path(self.uploadPath, web_file_path)
        result = self.fileService.uploadReal(file_path, file)
        result["webUrl"] = web_file_path
        return result

    def upload2(self, file, username, request) -> HashMap:  # noqa: N802
        web_file_path = append_web_path("upload", file.getOriginalFilename())
        file_path = append_web_path(self.uploadPath, web_file_path)
        result = self.fileService.uploadReal(file_path, file)
        result["webUrl"] = web_file_path
        return result

    def uploadList(self, files, request) -> LinkedHashMap:  # noqa: N802
        result_map = LinkedHashMap()
        for file in files:
            web_file_path = append_web_path("upload", file.getOriginalFilename())
            file_path = append_web_path(self.uploadPath, web_file_path)
            result = self.fileService.uploadReal(file_path, file)
            result["webUrl"] = web_file_path
            result_map[file.getName()] = result
        return result_map

    def doUploadFilePath(self):  # noqa: N802
        """uploadClient.upload(filePath): the ClassPathResource#getFile fails before the call."""
        raise JavaError(_resource_missing("test-img.jpg"), FILE_NOT_FOUND)

    def doUploadFile(self):  # noqa: N802
        raise JavaError(_resource_missing("test-img.jpg"), FILE_NOT_FOUND)

    def doUploadBytes(self):  # noqa: N802
        raise JavaError(_resource_missing("test-img.jpg"), FILE_NOT_FOUND)

    def doUploadInputStream(self):  # noqa: N802
        raise JavaError(_resource_missing("test-img.jpg"), FILE_NOT_FOUND)

    def doUploadResource(self):  # noqa: N802
        """uploadClient.upload(resource): Forest reads the resource itself and reports the failure
        with the exception class prefixed."""
        raise JavaError(
            f"java.io.FileNotFoundException: {_resource_missing('test-img.jpg')}", FILE_NOT_FOUND
        )

    def doUploadMultipartFile(self, multipartFile):  # noqa: N802
        """uploadClient.upload(multipartFile, originalFilename, ..): the part forwarded to the
        development instance's /upload, answered 401 there (the client carries no credentials)."""
        response = forest.request(
            "POST",
            f"{forest.DEV_INSTANCE}/upload",
            files={"file": (multipartFile.getOriginalFilename(), multipartFile.getBytes())},
            data={"fileName": multipartFile.getOriginalFilename()},
        )
        return HashMap(response.json())  # the client's dataType is json: the answer as a Map

    def doUploadMultipartFileList(self, multipartFile1, multipartFile2):  # noqa: N802
        """Java returns null (the uploadList call is commented out): HTTP 200, an empty body."""
        return None

    def doUploadPathList(self):  # noqa: N802
        raise JavaError(_resource_missing("static/images/test-img.jpg"), FILE_NOT_FOUND)
