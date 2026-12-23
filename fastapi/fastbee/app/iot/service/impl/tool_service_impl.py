"""com.fastbee.iot.service.impl.ToolServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/ToolServiceImpl.java):
so far the random strings a new product's MQTT credentials and a new device's number are made
of; the rest of the class comes with the tool endpoints."""

from __future__ import annotations

import random


class ToolServiceImpl:
    def getStringRandom(self, length: int) -> str:  # noqa: N802
        """生成随机数字和字母: at every step a letter (A to Z) or a digit with equal chance."""
        val = ""
        for _ in range(length):
            charOrNum = random.randint(0, 1)  # nextInt(2) % 2
            if charOrNum == 0:
                val += chr(random.randint(0, 25) + 65)
            else:
                val += str(random.randint(0, 9))
        return val

    def generateRandomHex(self, length: int) -> str:  # noqa: N802
        """生成任意长度 HEX格式字符串: a D, then length - 1 uppercase hex digits."""
        return "D" + "".join("%X" % random.randint(0, 15) for _ in range(1, length))
