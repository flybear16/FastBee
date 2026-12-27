"""com.fastbee.http.service.FileService (springboot/fastbee-plugs/fastbee-http/src/main/java/com/fastbee/http/service/FileService.java):
writes an uploaded part under the profile directory, into the flag/message map its callers add
the webUrl to."""

from __future__ import annotations

from pathlib import Path

from fastbee.web.jackson import HashMap


class FileService:
    def uploadReal(self, file_name: str, file) -> HashMap:  # noqa: N802
        result = HashMap()
        dest_file = Path(file_name)
        parent = dest_file.parent
        if not parent.exists():  # destFile.getParentFile().mkdirs(), a failure left standing
            try:
                parent.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
        if parent.is_file():
            result["flag"], result["message"] = "fail", "父级路径是文件而不是目录"
            return result
        try:
            file.transferTo(dest_file)
            result["flag"], result["message"] = "success", "文件上传成功"
        except OSError:  # the IOException transferTo declares
            result["flag"], result["message"] = "fail", "文件写入本地发生异常"
        return result
