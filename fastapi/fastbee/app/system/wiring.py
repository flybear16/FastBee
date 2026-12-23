"""The system module's start-up work: SysConfigServiceImpl's @PostConstructor loads the
parameters into the cache.  server.py calls ``wire`` after the framework's beans are registered."""

from __future__ import annotations

from fastbee.web import container


def wire() -> None:
    container.bean("com.fastbee.system.service.ISysConfigService").loadingConfigCache()
    container.bean("com.fastbee.system.service.ISysDictTypeService").loadingDictCache()
