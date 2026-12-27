"""com.fastbee.http.controller.ForestExampleController (springboot/fastbee-plugs/fastbee-http/src/main/java/com/fastbee/http/controller/ForestExampleController.java):
the Forest samples: the amap reverse geocode calls, and the gitee and 12306 calls whose request
templates reference variables the configuration does not define."""

from __future__ import annotations

from fastbee.app.http import forest
from fastbee.app.http.model.coordinate import Coordinate
from fastbee.app.http.model.location import Location
from fastbee.app.http.model.result import Result

GITEE = "com.fastbee.http.client.Gitee"
BASE_REQUEST = "com.dtflys.forest.annotation.@BaseRequest"


def _integer(value):
    """Jackson's read of a scalar into an Integer field, None passed through."""
    return None if value is None else int(value)


def _boolean(value):
    """Jackson's read of a scalar into a Boolean field, None passed through."""
    if value is None or isinstance(value, bool):
        return value
    return str(value).lower() == "true"


def _location(raw) -> Location | None:
    """The amap payload read into Location: its known properties only, the scalars coerced."""
    if not isinstance(raw, dict):
        return None
    values = {}
    for field in Location.all_fields():
        item = raw.get(field.name)
        if field.java_type == "Integer":
            item = _integer(item)
        elif field.java_type == "Boolean":
            item = _boolean(item)
        values[field.name] = item
    return Location(**values)


def _coordinate(longitude, latitude) -> Coordinate:
    """new Coordinate(lng, lat) of the BigDecimal parameters as toEngineeringString prints them."""
    return Coordinate(longitude=longitude.to_eng_string(), latitude=latitude.to_eng_string())


def _regeo(coordinate: Coordinate):
    """Amap#getLocation(Coordinate) and getLocationByCoordinate(Coordinate): the bean's properties
    as the query of the same regeo URL, the answer read into the untyped tree."""
    return forest.read_json(f"{forest.AMAP_REGEO}?longitude={coordinate.longitude}&latitude={coordinate.latitude}")


class ForestExampleController:
    def cn12306(self):  # noqa: N802
        """Cn12306.index(): the @Get url is ${idServiceUrl}, which nothing defines."""
        raise forest.cannot_resolve(
            "idServiceUrl",
            "com.fastbee.http.client.Cn12306.index()",
            "com.dtflys.forest.annotation.@Get",
            "url",
            "${idServiceUrl}",
        )

    def amapLocation(self, longitude, latitude):  # noqa: N802
        """Amap.getLocation(String, String): the template URL, the answer read into Result<Location>."""
        longitude, latitude = longitude.to_eng_string(), latitude.to_eng_string()
        raw = forest.read_json(f"{forest.AMAP_REGEO}?longitude={longitude}&latitude={latitude}")
        return Result(status=_integer(raw.get("status")), data=_location(raw.get("data")))

    def amapLocation2(self, longitude, latitude):  # noqa: N802
        return _regeo(_coordinate(longitude, latitude))

    def amapLocation3(self, longitude, latitude):  # noqa: N802
        return _regeo(_coordinate(longitude, latitude))

    def gitee(self):  # noqa: N802
        """Gitee.index(): the @BaseRequest baseUrl is ${giteeUrl}, which nothing defines."""
        raise forest.cannot_resolve(
            "giteeUrl", f"{GITEE}.index()", BASE_REQUEST, "baseUrl", "${giteeUrl}"
        )

    def aysncGitee(self):  # noqa: N802
        raise forest.cannot_resolve(
            "giteeUrl", f"{GITEE}.asyncIndex()", BASE_REQUEST, "baseUrl", "${giteeUrl}"
        )

    def aysncGitee2(self):  # noqa: N802
        raise forest.cannot_resolve(
            "giteeUrl",
            f"{GITEE}.asyncIndex2(com.dtflys.forest.callback.OnSuccess, "
            f"com.dtflys.forest.callback.OnError)",
            BASE_REQUEST,
            "baseUrl",
            "${giteeUrl}",
        )

    def giteeBranches(self, accessToken, owner, repo):  # noqa: N802
        raise forest.cannot_resolve(
            "giteeUrl",
            f"{GITEE}.branches(java.lang.String, java.lang.String, java.lang.String)",
            BASE_REQUEST,
            "baseUrl",
            "${giteeUrl}",
        )

    def giteeReadme(self, accessToken, owner, repo, ref):  # noqa: N802
        raise forest.cannot_resolve(
            "giteeUrl",
            f"{GITEE}.readme(java.lang.String, java.lang.String, java.lang.String, java.lang.String)",
            BASE_REQUEST,
            "baseUrl",
            "${giteeUrl}",
        )
