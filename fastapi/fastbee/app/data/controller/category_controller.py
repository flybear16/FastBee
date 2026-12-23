"""com.fastbee.data.controller.CategoryController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/CategoryController.java):
产品分类, a CRUD list behind @PreAuthorize with an Excel export."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.iot.domain.category import Category
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class CategoryController(BaseController):
    def __init__(self) -> None:
        self.categoryService = container.bean("com.fastbee.iot.service.ICategoryService")

    def list(self, category: Category) -> TableDataInfo:  # 查询产品分类列表
        self.startPage()
        return self.getDataTable(self.categoryService.selectCategoryList(category))

    def shortlist(self) -> AjaxResult:  # 查询产品简短分类列表
        return AjaxResult.success(self.categoryService.selectCategoryShortList())

    def export(self, response, category: Category) -> None:  # 导出产品分类列表
        rows = self.categoryService.selectCategoryList(category)
        ExcelUtil(Category).exportExcel(response, rows, "产品分类数据")

    def getInfo(self, categoryId: int) -> AjaxResult:  # noqa: N802  # 获取产品分类详细信息
        return AjaxResult.success(self.categoryService.selectCategoryByCategoryId(categoryId))

    def add(self, category: Category) -> AjaxResult:  # 新增产品分类
        return self.toAjax(self.categoryService.insertCategory(category))

    def edit(self, category: Category) -> AjaxResult:  # 修改产品分类
        return self.toAjax(self.categoryService.updateCategory(category))

    def remove(self, categoryIds: list) -> AjaxResult:  # 删除产品分类
        return self.categoryService.deleteCategoryByCategoryIds(categoryIds)
