"""com.fastbee.iot.service.impl.NewsServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/NewsServiceImpl.java):
新闻资讯, and the top news grouped by category for the banner page."""

from __future__ import annotations

from fastbee.app.common.utils import date_utils
from fastbee.app.common.utils.html.rich_text_sanitizer import sanitize
from fastbee.app.iot.domain.news import News
from fastbee.app.iot.model.category_news import CategoryNews
from fastbee.web import container


class NewsServiceImpl:
    def __init__(self) -> None:
        self.newsMapper = container.bean("com.fastbee.iot.mapper.NewsMapper")

    def selectNewsByNewsId(self, newsId: int | None) -> News | None:  # noqa: N802
        return self.newsMapper.selectNewsByNewsId(newsId)

    def selectNewsList(self, news: News) -> list:  # noqa: N802
        return self.newsMapper.selectNewsList(news)

    def selectTopNewsList(self) -> list[CategoryNews]:  # noqa: N802
        category_news_list: list[CategoryNews] = []
        news_list = self.newsMapper.selectTopNewsList()
        for i in range(len(news_list)):
            is_add = False
            for j in range(len(category_news_list)):
                if news_list[i].categoryId == category_news_list[j].categoryId:  # longValue() ==
                    category_news_list[j].newsList.append(news_list[i])
                    is_add = True
                    break
            if not is_add:
                category_news = CategoryNews()
                category_news.categoryId = news_list[i].categoryId
                category_news.categoryName = news_list[i].categoryName
                category_news.newsList.append(news_list[i])
                category_news_list.append(category_news)
        return category_news_list

    def insertNews(self, news: News) -> int:  # noqa: N802
        news.content = sanitize(news.content)
        news.createTime = date_utils.getNowDate()
        return self.newsMapper.insertNews(news)

    def updateNews(self, news: News) -> int:  # noqa: N802
        news.content = sanitize(news.content)
        news.updateTime = date_utils.getNowDate()
        return self.newsMapper.updateNews(news)

    def deleteNewsByNewsIds(self, newsIds: list) -> int:  # noqa: N802
        return self.newsMapper.deleteNewsByNewsIds(newsIds)

    def deleteNewsByNewsId(self, newsId: int | None) -> int:  # noqa: N802
        return self.newsMapper.deleteNewsByNewsId(newsId)
