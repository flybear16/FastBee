"""com.fastbee.data.controller.SceneController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/SceneController.java):
场景联动."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.iot.domain.scene import Scene
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class SceneController(BaseController):
    def __init__(self) -> None:
        self.sceneService = container.bean("com.fastbee.iot.service.ISceneService")

    def list(self, scene: Scene) -> TableDataInfo:  # 查询场景联动列表
        self.startPage()
        return self.getDataTable(self.sceneService.selectSceneList(scene))

    def export(self, response, scene: Scene) -> None:  # 导出场景联动列表
        rows = self.sceneService.selectSceneList(scene)
        ExcelUtil(Scene).exportExcel(response, rows, "场景联动数据")

    def getInfo(self, sceneId: int) -> AjaxResult:  # noqa: N802  # 获取场景联动详细信息
        return AjaxResult.success(self.sceneService.selectSceneBySceneId(sceneId))

    def add(self, scene: Scene) -> AjaxResult:  # 新增场景联动
        login_user = self.getLoginUser()
        if login_user is None or login_user.user is None:
            return self.error("请登录后重试！")
        scene.userId = login_user.user.userId
        scene.userName = login_user.user.userName
        return self.toAjax(self.sceneService.insertScene(scene))

    def edit(self, scene: Scene) -> AjaxResult:  # 修改场景联动
        return self.toAjax(self.sceneService.updateScene(scene))

    def remove(self, sceneIds: list) -> AjaxResult:  # 删除场景联动
        return self.toAjax(self.sceneService.deleteSceneBySceneIds(sceneIds))

    def updateStatus(self, scene: Scene) -> AjaxResult:  # noqa: N802  # 修改场景联动状态
        return self.toAjax(self.sceneService.updateStatus(scene))
