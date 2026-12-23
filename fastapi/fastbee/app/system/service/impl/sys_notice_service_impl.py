"""com.fastbee.system.service.impl.SysNoticeServiceImpl (springboot/fastbee-service/fastbee-system-service/src/main/java/com/fastbee/system/service/impl/SysNoticeServiceImpl.java)."""

from __future__ import annotations

from typing import Any

from fastbee.app.common.utils.html.rich_text_sanitizer import sanitize as _sanitize
from fastbee.web import container


class SysNoticeServiceImpl:
    def __init__(self) -> None:
        self.noticeMapper = container.bean("com.fastbee.system.mapper.SysNoticeMapper")

    def selectNoticeById(self, noticeId: int) -> Any:
        return self.noticeMapper.selectNoticeById(noticeId)

    def selectNoticeList(self, notice: Any) -> list:
        return self.noticeMapper.selectNoticeList(notice)

    def insertNotice(self, notice: Any) -> int:
        notice.noticeContent = _sanitize(notice.noticeContent)
        return self.noticeMapper.insertNotice(notice)

    def updateNotice(self, notice: Any) -> int:
        notice.noticeContent = _sanitize(notice.noticeContent)
        return self.noticeMapper.updateNotice(notice)

    def deleteNoticeById(self, noticeId: int) -> int:
        return self.noticeMapper.deleteNoticeById(noticeId)

    def deleteNoticeByIds(self, noticeIds: list) -> int:
        return self.noticeMapper.deleteNoticeByIds(noticeIds)
