"""com.fastbee.web.controller.common.CommonController (springboot/fastbee-admin/src/main/java/com/fastbee/web/controller/common/CommonController.java):
the generic uploads and the two downloads.  A download that fails says nothing to the client:
the exception is logged and the response keeps whatever was written before it."""

from __future__ import annotations

import logging
import time

from fastbee.app.common.config.ruo_yi_config import RuoYiConfig
from fastbee.app.common.constant import constants
from fastbee.app.common.utils import string_utils
from fastbee.app.common.utils.file import file_upload_utils, file_utils
from fastbee.app.framework.config.server_config import ServerConfig
from fastbee.web import errors
from fastbee.web.i18n import message
from fastbee.web.jackson import AjaxResult

log = logging.getLogger("fastbee")

FILE_DELIMETER = ","


class CommonController:
    def __init__(self) -> None:
        self.serverConfig = ServerConfig()

    def fileDownload(self, fileName: str | None, delete: bool | None, response, request) -> None:  # noqa: N802
        """文件下载: a file under the download directory, by the name an export answered."""
        try:
            if not file_utils.checkAllowDownload(fileName):
                raise JavaException(string_utils.format(message("download.filename.not.valid"), fileName))
            realFileName = str(int(time.time() * 1000)) + fileName[fileName.find("_") + 1 :]
            filePath = RuoYiConfig.getDownloadPath() + fileName

            response.setContentType(file_utils.APPLICATION_OCTET_STREAM_VALUE)
            file_utils.setAttachmentResponseHeader(response, realFileName)
            file_utils.writeBytes(filePath, response.getOutputStream())
            if delete is None:  # if (delete) unboxes a Boolean
                raise errors.NullPointerException(None)
            if delete:
                file_utils.deleteFile(filePath)
        except Exception as e:
            log.error("下载文件失败", exc_info=e)

    def uploadFile(self, file) -> AjaxResult:  # noqa: N802
        """单个文件上传"""
        try:
            filePath = RuoYiConfig.getUploadPath()  # 上传文件路径
            fileName = file_upload_utils.upload(filePath, file)  # 上传并返回新文件名称
            url = self.serverConfig.getUrl() + fileName
            ajax = AjaxResult.success()
            ajax.put("url", url)
            ajax.put("fileName", fileName)
            ajax.put("newFileName", file_utils.getName(fileName))
            ajax.put("originalFilename", file.getOriginalFilename())
            return ajax
        except Exception as e:
            return AjaxResult.error(errors.get_message(e))

    def uploadFiles(self, files: list | None) -> AjaxResult:  # noqa: N802
        """多个文件上传: every part named files, answered as comma-joined lists."""
        try:
            filePath = RuoYiConfig.getUploadPath()
            urls, fileNames, newFileNames, originalFilenames = [], [], [], []
            for file in files:  # null when the request has no such part: the loop dereferences it
                fileName = file_upload_utils.upload(filePath, file)
                urls.append(self.serverConfig.getUrl() + fileName)
                fileNames.append(fileName)
                newFileNames.append(file_utils.getName(fileName))
                originalFilenames.append(file.getOriginalFilename())
            ajax = AjaxResult.success()
            ajax.put("urls", string_utils.join(urls, FILE_DELIMETER))
            ajax.put("fileNames", string_utils.join(fileNames, FILE_DELIMETER))
            ajax.put("newFileNames", string_utils.join(newFileNames, FILE_DELIMETER))
            ajax.put("originalFilenames", string_utils.join(originalFilenames, FILE_DELIMETER))
            return ajax
        except Exception as e:
            return AjaxResult.error(errors.get_message(e))

    def resourceDownload(self, resource: str | None, request, response) -> None:  # noqa: N802
        """本地资源通用下载: a file under the profile directory, by its /profile/... URL."""
        try:
            if not file_utils.checkAllowDownload(resource):
                raise JavaException(string_utils.format(message("download.resource.not.valid"), resource))
            localPath = RuoYiConfig.getProfile()  # 本地资源路径
            downloadPath = localPath + string_utils.substringAfter(
                resource, constants.RESOURCE_PREFIX
            )  # 数据库资源地址
            downloadName = string_utils.substringAfterLast(downloadPath, "/")  # 下载名称
            response.setContentType(file_utils.APPLICATION_OCTET_STREAM_VALUE)
            file_utils.setAttachmentResponseHeader(response, downloadName)
            file_utils.writeBytes(downloadPath, response.getOutputStream())
        except Exception as e:
            log.error("下载文件失败", exc_info=e)


class JavaException(errors.JavaError):
    """java.lang.Exception, which the download handlers raise for a name they refuse."""

    def __init__(self, message_text: str | None):
        super().__init__(message_text, "java.lang.Exception")
