"""com.fastbee.web.controller.system.SysPostController (springboot/fastbee-admin/src/main/java/com/fastbee/web/controller/system/SysPostController.java):
the posts, a CRUD list behind @PreAuthorize with an Excel export."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils import string_utils
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.system.domain.sys_post import SysPost
from fastbee.web import container
from fastbee.web.i18n import message
from fastbee.web.jackson import AjaxResult, TableDataInfo


class SysPostController(BaseController):
    def __init__(self) -> None:
        self.postService = container.bean("com.fastbee.system.service.ISysPostService")

    def list(self, post: SysPost) -> TableDataInfo:
        self.startPage()
        rows = self.postService.selectPostList(post)
        return self.getDataTable(rows)

    def export(self, response, post: SysPost) -> None:
        rows = self.postService.selectPostList(post)
        ExcelUtil(SysPost).exportExcel(response, rows, "岗位数据")

    def getInfo(self, postId: int) -> AjaxResult:  # noqa: N802
        return self.success(self.postService.selectPostById(postId))

    def add(self, post: SysPost) -> AjaxResult:
        if not self.postService.checkPostNameUnique(post):
            return self.error(string_utils.format(message("post.add.failed.name.exists"), post.postName))
        elif not self.postService.checkPostCodeUnique(post):
            return self.error(string_utils.format(message("post.add.failed.code.exists"), post.postName))
        post.createBy = self.getUsername()
        return self.toAjax(self.postService.insertPost(post))

    def edit(self, post: SysPost) -> AjaxResult:
        if not self.postService.checkPostNameUnique(post):
            return self.error(string_utils.format(message("post.update.failed.name.exists"), post.postName))
        elif not self.postService.checkPostCodeUnique(post):
            return self.error(string_utils.format(message("post.update.failed.code.exists"), post.postName))
        post.updateBy = self.getUsername()
        return self.toAjax(self.postService.updatePost(post))

    def remove(self, postIds: list) -> AjaxResult:
        return self.toAjax(self.postService.deletePostByIds(postIds))

    def optionselect(self) -> AjaxResult:
        posts = self.postService.selectPostAll()
        return self.success(posts)
