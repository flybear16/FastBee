"""com.fastbee.web.controller.common.CaptchaController (springboot/fastbee-admin/src/main/java/com/fastbee/web/controller/common/CaptchaController.java).

GET /captchaImage answers whether the captcha is on and, when it is, its image: the text is
stored in Redis under captcha_codes:<uuid> for two minutes and the image is a JPEG in base64.
"""

from __future__ import annotations

import base64
from typing import Any

from fastbee.app.common.config.ruo_yi_config import RuoYiConfig
from fastbee.app.common.constant.cache_constants import CAPTCHA_CODE_KEY
from fastbee.app.common.constant.constants import CAPTCHA_EXPIRATION
from fastbee.app.common.core.redis.redis_cache import MINUTES
from fastbee.app.common.utils.uuid import id_utils
from fastbee.web import container
from fastbee.web.errors import JavaError
from fastbee.web.jackson import AjaxResult


class CaptchaController:
    def __init__(self) -> None:
        self.captchaProducer = container.bean("captchaProducer")
        self.captchaProducerMath = container.bean("captchaProducerMath")
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")
        self.configService = container.bean("com.fastbee.system.service.ISysConfigService")

    def getCode(self, response: Any) -> AjaxResult:
        ajax = AjaxResult.success()
        captchaEnabled = self.configService.selectCaptchaEnabled()
        ajax.put("captchaEnabled", captchaEnabled)
        if not captchaEnabled:
            return ajax
        uuid = id_utils.simpleUUID()
        verifyKey = CAPTCHA_CODE_KEY + uuid
        capStr = code = image = None
        captchaType = RuoYiConfig.getCaptchaType()
        if "math" == captchaType:
            capText = self.captchaProducerMath.createText()
            at = capText.rfind("@")
            if at < 0:  # substring(0, -1)
                raise JavaError(None, "java.lang.StringIndexOutOfBoundsException")
            capStr = capText[:at]
            code = capText[at + 1 :]
            image = self.captchaProducerMath.createImage(capStr)
        elif "char" == captchaType:
            capStr = code = self.captchaProducer.createText()
            image = self.captchaProducer.createImage(capStr)
        self.redisCache.setCacheObject(verifyKey, code, CAPTCHA_EXPIRATION, MINUTES)
        if image is None:  # ImageIO.write(null, "jpg", stream)
            raise JavaError("im == null!", "java.lang.IllegalArgumentException")
        ajax.put("uuid", uuid)
        ajax.put("img", base64.b64encode(image).decode("ascii"))
        return ajax
