"""com.fastbee.system.service.impl.SysPostServiceImpl (springboot/fastbee-service/fastbee-system-service/src/main/java/com/fastbee/system/service/impl/SysPostServiceImpl.java).

The posts (岗位): a list the visitor role does not see, the uniqueness checks on name and code,
and a delete that refuses a post still given to a user.
"""

from __future__ import annotations

from typing import Any

from fastbee.app.common.constant import user_constants
from fastbee.app.common.utils import security_utils, string_utils
from fastbee.web import container
from fastbee.web.errors import NullPointerException, ServiceException


def _role_keys(user: Any) -> list:
    if user is None or user.roles is None:  # a stream over a null collection
        raise NullPointerException(None)
    return [role.roleKey for role in user.roles]


class SysPostServiceImpl:
    def __init__(self) -> None:
        self.postMapper = container.bean("com.fastbee.system.mapper.SysPostMapper")
        self.userPostMapper = container.bean("com.fastbee.system.mapper.SysUserPostMapper")

    def selectPostList(self, post: Any) -> list:
        loginUser = security_utils.getLoginUser()
        if "visitor" in _role_keys(loginUser.user):
            return []
        postList = self.postMapper.selectPostList(post)
        return [] if not postList else postList

    def selectPostAll(self) -> list:
        return self.postMapper.selectPostAll()

    def selectPostById(self, postId: int | None) -> Any:  # noqa: N802
        return self.postMapper.selectPostById(postId)

    def selectPostListByUserId(self, userId: int | None) -> list:  # noqa: N802
        return self.postMapper.selectPostListByUserId(userId)

    def checkPostNameUnique(self, post: Any) -> bool:  # noqa: N802
        postId = -1 if string_utils.isNull(post.postId) else post.postId
        info = self.postMapper.checkPostNameUnique(post.postName)
        if string_utils.isNotNull(info) and info.postId != postId:
            return user_constants.NOT_UNIQUE
        return user_constants.UNIQUE

    def checkPostCodeUnique(self, post: Any) -> bool:  # noqa: N802
        postId = -1 if string_utils.isNull(post.postId) else post.postId
        info = self.postMapper.checkPostCodeUnique(post.postCode)
        if string_utils.isNotNull(info) and info.postId != postId:
            return user_constants.NOT_UNIQUE
        return user_constants.UNIQUE

    def countUserPostById(self, postId: int | None) -> int:  # noqa: N802
        return self.userPostMapper.countUserPostById(postId)

    def deletePostById(self, postId: int | None) -> int:  # noqa: N802
        return self.postMapper.deletePostById(postId)

    def deletePostByIds(self, postIds: list) -> int:  # noqa: N802
        for postId in postIds:
            post = self.selectPostById(postId)
            if self.countUserPostById(postId) > 0:
                raise ServiceException(f"{post.postName}已分配,不能删除")
        return self.postMapper.deletePostByIds(postIds)

    def insertPost(self, post: Any) -> int:
        return self.postMapper.insertPost(post)

    def updatePost(self, post: Any) -> int:
        return self.postMapper.updatePost(post)
