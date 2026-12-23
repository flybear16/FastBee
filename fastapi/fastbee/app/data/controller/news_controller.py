"""com.fastbee.data.controller.NewsController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/NewsController.java):
新闻资讯."""

from __future__ import annotations

from fastbee.app.common.core.controller.base_controller import BaseController
from fastbee.app.common.utils.poi.excel_util import ExcelUtil
from fastbee.app.iot.domain.news import News
from fastbee.web import container
from fastbee.web.jackson import AjaxResult, TableDataInfo


class NewsController(BaseController):
    def __init__(self) -> None:
        self.newsService = container.bean("com.fastbee.iot.service.INewsService")

    def list(self, news: News) -> TableDataInfo:  # 新闻分页列表
        self.startPage()
        return self.getDataTable(self.newsService.selectNewsList(news))

    def bannerList(self) -> AjaxResult:  # noqa: N802  # 轮播新闻列表
        news = News()
        news.isBanner = 1
        news.status = 1
        return AjaxResult.success(self.newsService.selectNewsList(news))

    def topList(self) -> AjaxResult:  # noqa: N802  # 置顶新闻列表
        return AjaxResult.success(self.newsService.selectTopNewsList())

    def export(self, response, news: News) -> None:  # 导出新闻资讯
        rows = self.newsService.selectNewsList(news)
        ExcelUtil(News).exportExcel(response, rows, "新闻资讯数据")

    def getInfo(self, newsId: int) -> AjaxResult:  # noqa: N802  # 新闻详情
        return AjaxResult.success(self.newsService.selectNewsByNewsId(newsId))

    def add(self, news: News) -> AjaxResult:  # 添加新闻资讯
        return self.toAjax(self.newsService.insertNews(news))

    def edit(self, news: News) -> AjaxResult:  # 修改新闻资讯
        return self.toAjax(self.newsService.updateNews(news))

    def remove(self, newsIds: list) -> AjaxResult:  # 删除新闻资讯
        return self.toAjax(self.newsService.deleteNewsByNewsIds(newsIds))
