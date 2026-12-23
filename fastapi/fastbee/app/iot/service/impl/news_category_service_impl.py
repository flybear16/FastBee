"""com.fastbee.iot.service.impl.NewsCategoryServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/NewsCategoryServiceImpl.java):
新闻分类; a category still holding news refuses the delete."""

from __future__ import annotations

from fastbee.app.common.utils import date_utils
from fastbee.app.iot.domain.news_category import NewsCategory
from fastbee.app.iot.model.id_and_name import IdAndName
from fastbee.web import container
from fastbee.web.i18n import message
from fastbee.web.jackson import AjaxResult


class NewsCategoryServiceImpl:
    def __init__(self) -> None:
        self.newsCategoryMapper = container.bean("com.fastbee.iot.mapper.NewsCategoryMapper")

    def selectNewsCategoryByCategoryId(self, categoryId: int | None) -> NewsCategory | None:  # noqa: N802
        return self.newsCategoryMapper.selectNewsCategoryByCategoryId(categoryId)

    def selectNewsCategoryList(self, newsCategory: NewsCategory) -> list:  # noqa: N802
        return self.newsCategoryMapper.selectNewsCategoryList(newsCategory)

    def selectNewsCategoryShortList(self) -> list[IdAndName]:  # noqa: N802
        return self.newsCategoryMapper.selectNewsCategoryShortList()

    def insertNewsCategory(self, newsCategory: NewsCategory) -> int:  # noqa: N802
        newsCategory.createTime = date_utils.getNowDate()
        return self.newsCategoryMapper.insertNewsCategory(newsCategory)

    def updateNewsCategory(self, newsCategory: NewsCategory) -> int:  # noqa: N802
        newsCategory.updateTime = date_utils.getNowDate()
        return self.newsCategoryMapper.updateNewsCategory(newsCategory)

    def deleteNewsCategoryByCategoryIds(self, categoryIds: list) -> AjaxResult:  # noqa: N802
        product_count = self.newsCategoryMapper.newsCountInCategorys(categoryIds)
        if product_count > 0:
            return AjaxResult.error(message("newsCategory.delete.fail.please.delete.category.info"))
        if self.newsCategoryMapper.deleteNewsCategoryByCategoryIds(categoryIds) > 0:
            return AjaxResult.success(message("delete.success"))
        return AjaxResult.error(message("delete.fail"))

    def deleteNewsCategoryByCategoryId(self, categoryId: int | None) -> int:  # noqa: N802
        return self.newsCategoryMapper.deleteNewsCategoryByCategoryId(categoryId)
