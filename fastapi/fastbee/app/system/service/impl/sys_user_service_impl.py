"""com.fastbee.system.service.impl.SysUserServiceImpl (springboot/fastbee-service/fastbee-system-service/src/main/java/com/fastbee/system/service/impl/SysUserServiceImpl.java).

The users: a list narrowed by the signed-in user's data scope, the checks before a save or a
delete, the user's roles and posts, and the Excel import."""

from __future__ import annotations

import logging
from typing import Any

from fastbee.app.common.constant import user_constants
from fastbee.app.common.core.domain.entity.sys_user import SysUser
from fastbee.app.common.enums.social_platform_type import listWechatPlatform
from fastbee.app.common.utils import security_utils, string_utils
from fastbee.app.common.utils.bean.bean_validators import validateWithException
from fastbee.app.framework.aspectj.data_scope_aspect import DataScope
from fastbee.app.system.domain.sys_user_post import SysUserPost
from fastbee.app.system.domain.sys_user_role import SysUserRole
from fastbee.mybatis.tx import transactional
from fastbee.web import container
from fastbee.web.errors import NullPointerException, ServiceException, null_dereference
from fastbee.web.text import java_str

log = logging.getLogger("fastbee.system")


_unset = object()


def _long_value(value: Any) -> int:
    """A Long unboxed or asked for longValue(): a NullPointerException when it is null."""
    if value is None:
        raise NullPointerException(None)
    return value


class SysUserServiceImpl:
    def __init__(self) -> None:
        self.userMapper = container.bean("com.fastbee.system.mapper.SysUserMapper")
        self.roleMapper = container.bean("com.fastbee.system.mapper.SysRoleMapper")
        self.postMapper = container.bean("com.fastbee.system.mapper.SysPostMapper")
        self.userRoleMapper = container.bean("com.fastbee.system.mapper.SysUserRoleMapper")
        self.userPostMapper = container.bean("com.fastbee.system.mapper.SysUserPostMapper")
        self.configService = container.bean("com.fastbee.system.service.ISysConfigService")
        self.deptService = container.bean("com.fastbee.system.service.ISysDeptService")
        self.validator = None  # the javax Validator; BeanValidators validate through fastbee.web.validation

    @DataScope(dept_alias="d", user_alias="u")
    def selectUserList(self, user: Any) -> list:  # noqa: N802
        currentUser = security_utils.getLoginUser().user
        if not security_utils.isAdmin(currentUser.userId):  # the aspect has filled the scope by now
            user.deptId = currentUser.deptId
            user.userId = currentUser.userId
        return self.userMapper.selectUserList(user)

    @DataScope(dept_alias="d", user_alias="u")
    def selectAllocatedList(self, user: Any) -> list:  # noqa: N802
        return self.userMapper.selectAllocatedList(user)

    @DataScope(dept_alias="d", user_alias="u")
    def selectUnallocatedList(self, user: Any) -> list:  # noqa: N802
        return self.userMapper.selectUnallocatedList(user)

    def selectUserByUserName(self, userName: str | None) -> Any:  # noqa: N802
        return self.userMapper.selectUserByUserName(userName)

    def selectUserById(self, userId: int | None) -> Any:  # noqa: N802
        return self.userMapper.selectUserById(userId)

    def selectUserRoleGroup(self, userName: str | None) -> str | None:  # noqa: N802
        """The names of the user's roles joined with commas, or the empty string."""
        list_ = self.roleMapper.selectRolesByUserName(userName)
        if not list_:
            return ""
        return ",".join(java_str(role.roleName) for role in list_)

    def selectUserPostGroup(self, userName: str | None) -> str | None:  # noqa: N802
        list_ = self.postMapper.selectPostsByUserName(userName)
        if not list_:
            return ""
        return ",".join(java_str(post.postName) for post in list_)

    def _unique(self, info: Any, user: Any) -> bool:
        userId = -1 if string_utils.isNull(user.userId) else user.userId
        if string_utils.isNotNull(info) and _long_value(info.userId) != _long_value(userId):
            return user_constants.NOT_UNIQUE
        return user_constants.UNIQUE

    def checkUserNameUnique(self, user: Any) -> bool:  # noqa: N802
        return self._unique(self.userMapper.checkUserNameUnique(user.userName), user)

    def checkPhoneUnique(self, user: Any) -> bool:  # noqa: N802
        return self._unique(self.userMapper.checkPhoneUnique(user.phonenumber), user)

    def checkEmailUnique(self, user: Any) -> bool:  # noqa: N802
        return self._unique(self.userMapper.checkEmailUnique(user.email), user)

    def checkUserAllowed(self, user: Any) -> None:  # noqa: N802
        if string_utils.isNotNull(user.userId) and user.admin:
            raise ServiceException("不允许操作超级管理员用户")

    def checkUserDataScope(self, userId: int | None) -> None:  # noqa: N802
        if security_utils.isAdmin(security_utils.getUserId()):
            return  # 超管直接放行
        accessibleUsers = self.selectUserList(SysUser())  # through the proxy: the data scope applies
        hasPermission = any(_long_value(u.userId) == userId for u in accessibleUsers)
        targetUser = self.selectUserById(userId)
        if targetUser is not None and security_utils.isAdmin(targetUser.userId):
            raise ServiceException("禁止访问超级管理员信息！")
        if not hasPermission:
            raise ServiceException("没有权限访问用户数据！")

    @transactional
    def insertUser(self, user: Any) -> int:
        rows = self.userMapper.insertUser(user)  # the generated key lands in user.userId
        self.insertUserPost(user)  # 新增用户岗位关联
        self.insertUserRole(user)  # 新增用户与角色管理
        return rows

    def registerUser(self, user: Any) -> bool:  # noqa: N802
        return self.userMapper.insertUser(user) > 0

    @transactional
    def updateUser(self, user: Any) -> int:  # noqa: N802
        userId = user.userId
        self.userRoleMapper.deleteUserRoleByUserId(userId)  # 删除用户与角色关联
        self.insertUserRole(user)  # 新增用户与角色管理
        self.userPostMapper.deleteUserPostByUserId(userId)  # 删除用户与岗位关联
        self.insertUserPost(user)  # 新增用户与岗位管理
        return self.userMapper.updateUser(user)

    @transactional
    def insertUserAuth(self, userId: int | None, roleIds: list) -> None:  # noqa: N802
        self.userRoleMapper.deleteUserRoleByUserId(userId)
        self.insertUserRole(userId, roleIds)

    def updateUserStatus(self, user: Any) -> int:  # noqa: N802
        return self.userMapper.updateUser(user)

    def updateUserProfile(self, user: Any) -> int:  # noqa: N802
        return self.userMapper.updateUser(user)

    def updateUserAvatar(self, userName: str | None, avatar: str | None) -> bool:  # noqa: N802
        return self.userMapper.updateUserAvatar(userName, avatar) > 0

    def resetPwd(self, user: Any) -> int:
        return self.userMapper.updateUser(user)

    def resetUserPwd(self, userName: str | None, password: str | None) -> int:  # noqa: N802
        return self.userMapper.resetUserPwd(userName, password)

    def insertUserRole(self, user: Any, roleIds: Any = _unset) -> None:  # noqa: N802, ARG002
        """insertUserRole(SysUser), which calls insertUserRole(Long userId, Long[] roleIds)."""
        userId = user
        if roleIds is _unset:
            userId, roleIds = user.userId, user.roleIds
        if not string_utils.isEmpty(roleIds):
            list_ = []
            for roleId in roleIds:
                ur = SysUserRole()
                ur.userId = userId
                ur.roleId = roleId
                list_.append(ur)
            self.userRoleMapper.batchUserRole(list_)

    def insertUserPost(self, user: Any) -> None:  # noqa: N802
        posts = user.postIds
        if not string_utils.isEmpty(posts):
            list_ = []
            for postId in posts:
                up = SysUserPost()
                up.userId = user.userId
                up.postId = postId
                list_.append(up)
            self.userPostMapper.batchUserPost(list_)

    @transactional
    def deleteUserById(self, userId: int | None) -> int:  # noqa: N802
        self.userRoleMapper.deleteUserRoleByUserId(userId)  # 删除用户与角色关联
        self.userPostMapper.deleteUserPostByUserId(userId)  # 删除用户与岗位表
        self.userMapper.deleteBySysUserIdAndSourceClient(userId, listWechatPlatform)  # 与微信绑定
        return self.userMapper.deleteUserById(userId)

    @transactional
    def deleteUserByIds(self, userIds: list) -> int:  # noqa: N802
        for userId in userIds:
            self.checkUserAllowed(_user_of(userId))
            self.checkUserDataScope(userId)
        self.userRoleMapper.deleteUserRole(userIds)
        self.userPostMapper.deleteUserPost(userIds)
        self.userMapper.deleteBySysUserIdsAndSourceClient(userIds, listWechatPlatform)
        return self.userMapper.deleteUserByIds(userIds)

    def importUser(self, userList: list | None, isUpdateSupport: bool, operName: str | None) -> str:  # noqa: N802
        if not userList:
            raise ServiceException("导入用户数据不能为空！")
        successNum = 0
        failureNum = 0
        successMsg = []
        failureMsg = []
        for user in userList:
            try:
                u = self.userMapper.selectUserByUserName(user.userName)  # 验证是否存在这个用户
                if string_utils.isNull(u):
                    validateWithException(self.validator, user)
                    self.deptService.checkDeptDataScope(user.deptId)
                    password = self.configService.selectConfigByKey("sys.user.initPassword")
                    user.password = security_utils.encryptPassword(password)
                    user.createBy = operName
                    self.userMapper.insertUser(user)
                    successNum += 1
                    successMsg.append(f"<br/>{successNum}、账号 {java_str(user.userName)} 导入成功")
                elif isUpdateSupport:
                    validateWithException(self.validator, user)
                    self.checkUserAllowed(u)
                    self.checkUserDataScope(u.userId)
                    self.deptService.checkDeptDataScope(user.deptId)
                    user.userId = u.userId
                    user.updateBy = operName
                    self.userMapper.updateUser(user)
                    successNum += 1
                    successMsg.append(f"<br/>{successNum}、账号 {java_str(user.userName)} 更新成功")
                else:
                    failureNum += 1
                    failureMsg.append(f"<br/>{failureNum}、账号 {java_str(user.userName)} 已存在")
            except Exception as e:  # one bad row is reported, the others go on
                failureNum += 1
                msg = f"<br/>{failureNum}、账号 {java_str(user.userName)} 导入失败："
                failureMsg.append(msg + java_str(_java_message(e)))
                log.error(msg, exc_info=e)  # log.error(msg, e): the message, then the exception
        if failureNum > 0:
            raise ServiceException(
                "很抱歉，导入失败！共 "
                + str(failureNum)
                + " 条数据格式不正确，错误如下："
                + "".join(failureMsg)
            )
        return "恭喜您，数据已全部导入成功！共 " + str(successNum) + " 条，数据如下：" + "".join(successMsg)

    def selectUserByPhoneNumber(self, phoneNumber: str | None) -> Any:  # noqa: N802
        return self.userMapper.selectUserByPhoneNumber(phoneNumber)

    def validatePassword(self, userPassword: str | None, inputPassword: str | None) -> bool:  # noqa: N802
        return security_utils.matchesPassword(inputPassword, userPassword)


def _java_message(error: BaseException) -> str | None:
    """e.getMessage() of what the port raised: a Java exception's own message (none for a null
    dereference), anything else its text."""
    text = getattr(error, "message", None)
    if text is None and not null_dereference(error):
        text = str(error) or None
    return text


def _user_of(userId: int | None) -> SysUser:
    """new SysUser(userId)."""
    user = SysUser()
    user.userId = userId
    return user
