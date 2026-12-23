"""com.fastbee.web.controller.system.SysNoticeController (springboot/fastbee-admin/src/main/java/com/fastbee/web/controller/system/SysNoticeController.java):
the notices, a plain CRUD list behind @PreAuthorize, with an operation log on the writes."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.system.domain.sys_notice import SysNotice
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class SysNoticeController(BaseController):
    def __init__(self) -> None:
        self.noticeService = container.bean("com.fastbee.system.service.ISysNoticeService")

    def list(self, notice: SysNotice) -> TableDataInfo:
        self.startPage()
        rows = self.noticeService.selectNoticeList(notice)
        return self.getDataTable(rows)

    def getInfo(self, noticeId: int) -> AjaxResult:
        return self.success(self.noticeService.selectNoticeById(noticeId))

    def add(self, notice: SysNotice) -> AjaxResult:
        notice.createBy = self.getUsername()
        return self.toAjax(self.noticeService.insertNotice(notice))

    def edit(self, notice: SysNotice) -> AjaxResult:
        notice.updateBy = self.getUsername()
        return self.toAjax(self.noticeService.updateNotice(notice))

    def remove(self, noticeIds: list) -> AjaxResult:
        return self.toAjax(self.noticeService.deleteNoticeByIds(noticeIds))
