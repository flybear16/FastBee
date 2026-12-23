"""com.fastbee.data.controller.NewsCategoryController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/NewsCategoryController.java):
新闻分类."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.iot.domain.news_category import NewsCategory
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class NewsCategoryController(BaseController):
    def __init__(self) -> None:
        self.newsCategoryService = container.bean("com.fastbee.iot.service.INewsCategoryService")

    def list(self, newsCategory: NewsCategory) -> TableDataInfo:  # 新闻分类分页列表
        self.startPage()
        return self.getDataTable(self.newsCategoryService.selectNewsCategoryList(newsCategory))

    def newsCategoryShortList(self) -> AjaxResult:  # noqa: N802  # 分类简短列表
        return AjaxResult.success(self.newsCategoryService.selectNewsCategoryShortList())

    def export(self, response, newsCategory: NewsCategory) -> None:  # 导出新闻分类
        rows = self.newsCategoryService.selectNewsCategoryList(newsCategory)
        ExcelUtil(NewsCategory).exportExcel(response, rows, "新闻分类数据")

    def getInfo(self, categoryId: int) -> AjaxResult:  # noqa: N802  # 新闻分类详情
        return AjaxResult.success(self.newsCategoryService.selectNewsCategoryByCategoryId(categoryId))

    def add(self, newsCategory: NewsCategory) -> AjaxResult:  # 添加新闻分类
        return self.toAjax(self.newsCategoryService.insertNewsCategory(newsCategory))

    def edit(self, newsCategory: NewsCategory) -> AjaxResult:  # 修改新闻分类
        return self.toAjax(self.newsCategoryService.updateNewsCategory(newsCategory))

    def remove(self, categoryIds: list) -> AjaxResult:  # 删除新闻分类
        return self.newsCategoryService.deleteNewsCategoryByCategoryIds(categoryIds)
