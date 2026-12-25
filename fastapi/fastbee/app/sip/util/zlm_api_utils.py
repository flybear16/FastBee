"""com.fastbee.sip.util.ZlmApiUtils (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/util/ZlmApiUtils.java).

The ZLMediaKit HTTP API client.  OkHttp is replaced by http.client with the same timeouts
(connect 5 s, read 10 s): every call posts form-encoded to http://{ip}:{portHttp}/index/api/{api}
with the secret as the first field, and any failure — a refused connection, a timeout, a
non-2xx reply — leaves the null the Java backend logs and returns."""

from __future__ import annotations

import http.client
import logging
import os
from typing import Any
from urllib.parse import quote

from fastbee.app.common.utils.file.file_upload_utils import getDefaultBaseDir
from fastbee.app.sip.domain.media_server import MediaServer
from fastbee.app.sip.model.zlm_media_server import ZlmMediaServer
from fastbee.fastjson import (
    JSONObject,
    NumberFormatException,
    dumps,
    get_boolean,
    get_integer,
    get_json_array,
    get_string,
    loads,
)
from fastbee.web.errors import NullPointerException
from fastbee.web.jackson import HashMap
from fastbee.web.text import java_parse_int, java_str

log = logging.getLogger("com.fastbee.sip.util.ZlmApiUtils")

CONNECT_TIMEOUT = 5  # 秒, OkHttp connectTimeout(5, SECONDS)
READ_TIMEOUT = 10  # 秒, OkHttp readTimeout(10, SECONDS)


def _form_urlencode(fields: list[tuple[str, Any]]) -> str:
    """OkHttp FormBody: name=value pairs joined with &, each percent-encoded (a space as %20)."""
    safe = "'()*-._~"
    return "&".join(
        quote(java_str(name), safe=safe) + "=" + quote(java_str(value), safe=safe) for name, value in fields
    )


def _host_and_port(media: MediaServer) -> tuple[str, int]:
    """The connection target: String.format("http://%s:%s/...", ip, portHttp) built on Java's
    string conversion, so a null field is the text "null" and a non-numeric port is the
    IllegalArgumentException OkHttp's HttpUrl.parse turns into a null URL (no request)."""
    host = java_str(media.ip)
    try:
        port = java_parse_int(java_str(media.portHttp))
    except ValueError:
        return "", -1
    return host, port


class ZlmApiUtils:
    def __init__(self) -> None:
        self.mediaServerService = None  # @Autowired IMediaServerService, no API call reads it
        self.udpPortRangeArray = [0, 0]
        self.client = None
        self.currentPort = 0

    # ---------------------------------------------------------------- the post

    def sendPost(self, media: MediaServer | None, api: str, param: dict | None) -> JSONObject | None:
        responseJSON = None
        if media is not None:
            log.debug("http://%s:%s/index/api/%s", java_str(media.ip), java_str(media.portHttp), api)
            fields = [("secret", media.secret)]
            if param is not None:
                for key in param:  # the map's own iteration order
                    fields.append((key, param[key]))
            body = _form_urlencode(fields).encode()
            host, port = _host_and_port(media)
            if not host or port <= 0:  # HttpUrl.parse(url) == null: the request is never built
                return None
            try:
                connection = http.client.HTTPConnection(host, port=port, timeout=CONNECT_TIMEOUT)
                try:
                    connection.connect()  # a refused connection raises here, as OkHttp's execute does
                    connection.timeout = READ_TIMEOUT
                    connection.request(
                        "POST",
                        "/index/api/" + api,
                        body=body,
                        headers={
                            "Content-Type": "application/x-www-form-urlencoded",
                            "Content-Length": str(len(body)),
                            "Host": f"{host}:{port}",
                            "Connection": "Keep-Alive",
                            "Accept-Encoding": "gzip",
                            "User-Agent": "okhttp/3.12.0",
                        },
                    )
                    response = connection.getresponse()
                    if 200 <= response.status < 300:  # response.isSuccessful()
                        responseStr = response.read().decode("utf-8", "replace")
                        responseJSON = loads(responseStr)
                finally:
                    connection.close()
            except ConnectionRefusedError as e:  # ConnectException
                log.error("连接ZLM失败: %s", e.strerror or e)
                log.info("请检查media配置并确认ZLM已启动...")
            except OSError as e:  # IOException: timeouts, resets, unresolvable hosts
                log.error("IOException %s: %s", type(e).__name__, e)
        return responseJSON

    # ---------------------------------------------------------------- config

    def getMediaServerConfig(self, media: MediaServer) -> ZlmMediaServer | None:  # noqa: N802
        responseJSON = self.sendPost(media, "getServerConfig", None)
        mediaServer = None
        if responseJSON is not None:
            data = get_json_array(responseJSON, "data")
            if data is not None and len(data) > 0:
                # JSON.parseObject(JSON.toJSONString(data.get(0)), ZlmMediaServer.class)
                mediaServer = loads(dumps(data[0], class_names=False), ZlmMediaServer)
        else:
            log.error("获取流媒体服务配置失败！")
        return mediaServer

    def setServerConfig(self, media: MediaServer, param: dict) -> JSONObject | None:  # noqa: N802
        return self.sendPost(media, "setServerConfig", param)

    def restartServer(self, media: MediaServer) -> JSONObject | None:  # noqa: N802
        return self.sendPost(media, "restartServer", None)

    def getMediaList(self, media: MediaServer, app: str, schema: str, stream: str) -> JSONObject | None:  # noqa: N802
        param = HashMap()
        param["app"] = app
        param["vhost"] = "__defaultVhost__"
        if stream is not None:
            param["stream"] = stream
        if schema is not None:
            param["schema"] = schema
        return self.sendPost(media, "getMediaInfo", param)

    # ---------------------------------------------------------------- Record

    def startRecord(self, media: MediaServer, type: str, app: str, stream: str) -> JSONObject | None:  # noqa: A002, N802
        param = HashMap()
        param["app"] = app
        param["type"] = type  # 0为hls，1为mp4
        param["stream"] = stream
        param["vhost"] = "__defaultVhost__"
        # 可选 customized_path 录像保存目录
        # 可选 max_second mp4录像切片时间大小,单位秒，置0则采用配置项
        return self.sendPost(media, "startRecord", param)

    def stopRecord(self, media: MediaServer, type: str, app: str, stream: str) -> JSONObject | None:  # noqa: A002, N802
        param = HashMap()
        param["app"] = app
        param["type"] = type  # 0为hls，1为mp4
        param["stream"] = stream
        param["vhost"] = "__defaultVhost__"
        return self.sendPost(media, "stopRecord", param)

    def isRecording(self, media: MediaServer, type: str, app: str, stream: str) -> JSONObject | None:  # noqa: A002, N802
        param = HashMap()
        param["app"] = app
        param["type"] = type  # 0为hls，1为mp4
        param["stream"] = stream
        param["vhost"] = "__defaultVhost__"
        return self.sendPost(media, "isRecording", param)

    def getMp4RecordFile(self, media: MediaServer, period: str, app: str, stream: str) -> JSONObject | None:  # noqa: N802
        param = HashMap()
        param["app"] = app
        param["period"] = period  # 示例值：2020-05-26
        param["stream"] = stream
        param["vhost"] = "__defaultVhost__"
        # 可选 customized_path 自定义搜索路径，与startRecord方法中的customized_path一样，默认为配置文件的路径
        return self.sendPost(media, "getMp4RecordFile", param)

    def setRecordSpeed(self, media: MediaServer, speed: str, app: str, stream: str) -> JSONObject | None:  # noqa: N802
        param = HashMap()
        param["app"] = app
        param["speed"] = speed  # 要设置的录像倍速
        param["stream"] = stream
        param["vhost"] = "__defaultVhost__"
        return self.sendPost(media, "setRecordSpeed", param)

    def seekRecordStamp(self, media: MediaServer, stamp: str, app: str, stream: str) -> JSONObject | None:  # noqa: N802
        param = HashMap()
        param["app"] = app
        param["stamp"] = stamp  # 要设置的录像播放位置
        param["stream"] = stream
        param["vhost"] = "__defaultVhost__"
        return self.sendPost(media, "seekRecordStamp", param)

    # ---------------------------------------------------------------- Rtp

    def getRtpInfo(self, media: MediaServer, stream_id: str) -> JSONObject | None:  # noqa: N803
        param = HashMap()
        param["stream_id"] = stream_id
        return self.sendPost(media, "getRtpInfo", param)

    def openRtpServer(self, media: MediaServer, param: dict) -> JSONObject | None:  # noqa: N802
        return self.sendPost(media, "openRtpServer", param)

    def closeRtpServer(self, media: MediaServer, param: dict) -> JSONObject | None:  # noqa: N802
        return self.sendPost(media, "closeRtpServer", param)

    def listRtpServer(self, media: MediaServer) -> JSONObject | None:  # noqa: N802
        param = HashMap()  # built and never sent, as in the Java method
        _ = param
        return self.sendPost(media, "listRtpServer", None)

    def startSendRtp(  # noqa: N802
        self,
        media: MediaServer,
        app: str,
        stream: str,
        ssrc: str,
        dst_url: str,
        dst_port: str,
        is_udp: str,
    ) -> JSONObject | None:
        param = HashMap()
        param["app"] = app
        param["vhost"] = "__defaultVhost__"
        param["stream"] = stream
        param["ssrc"] = ssrc  # rtp推流的ssrc，ssrc不同时，可以推流到多个上级服务器
        param["dst_url"] = dst_url  # 目标ip或域名
        param["dst_port"] = dst_port  # `目标端口
        param["is_udp"] = is_udp  # 是否udp方式
        # 可选参数 src_port 使用的本机端口，为0或不传时默认为随机端口
        # 可选参数 pt 发送时，rtp的pt（uint8_t）,不传时默认为96
        # 可选参数 use_ps 发送时，rtp的负载类型。为1时，负载为ps；为0时，为es；不传时默认为1
        # 可选参数 only_audio 当use_ps 为0时，有效。为1时，发送音频；为0时，发送视频；不传时默认为0
        return self.sendPost(media, "seekRecordStamp", param)

    def startSendRtpPassive(self, media: MediaServer, ssrc: str, app: str, stream: str) -> JSONObject | None:  # noqa: N802
        param = HashMap()
        param["app"] = app
        param["stream"] = stream
        param["vhost"] = "__defaultVhost__"
        param["ssrc"] = ssrc  # rtp推流的ssrc，ssrc不同时，可以推流到多个上级服务器
        # 可选参数 src_port / pt / use_ps / only_audio, 见 startSendRtp
        return self.sendPost(media, "seekRecordStamp", param)

    def stopSendRtp(self, media: MediaServer, ssrc: str, app: str, stream: str) -> JSONObject | None:  # noqa: N802
        param = HashMap()
        param["app"] = app
        param["stream"] = stream
        param["vhost"] = "__defaultVhost__"
        param["ssrc"] = ssrc  # 可选参数 根据ssrc关停某路rtp推流，置空时关闭所有流
        return self.sendPost(media, "seekRecordStamp", param)

    def createRTPServer(  # noqa: N802
        self,
        media: MediaServer,
        streamId: str,  # noqa: N803
        ssrc: str,
        onlyAuto: bool | None,  # noqa: N803
        reUsePort: bool | None,  # noqa: N803
        tcpMode: int | None,  # noqa: N803
    ) -> int:
        result = -1
        # 查询此rtp server 是否已经存在
        rtpInfo = self.getRtpInfo(media, streamId)
        log.info(dumps(rtpInfo, class_names=False) if rtpInfo is not None else "null")
        if rtpInfo is None:  # rtpInfo.getInteger("code"): the null dereference Java makes
            raise NullPointerException()
        if get_integer(rtpInfo, "code") == 0:
            if get_boolean(rtpInfo, "exist"):
                result = get_integer(rtpInfo, "local_port")
                if result == 0:
                    # 此时说明rtpServer已经创建但是流还没有推上来
                    # 此时重新打开rtpServer
                    param = HashMap()
                    param["stream_id"] = streamId
                    jsonObject = self.closeRtpServer(media, param)
                    if jsonObject is not None:
                        if get_integer(jsonObject, "code") == 0:
                            return self.createRTPServer(media, streamId, ssrc, onlyAuto, reUsePort, tcpMode)
                        log.warn("[开启rtpServer], 重启RtpServer错误")
                return result
        elif get_integer(rtpInfo, "code") == -2:
            return result

        if media is not None:
            param = HashMap()
            # 推流端口设置0则使用随机端口
            param["port"] = 0
            if tcpMode is None:
                tcpMode = 0
            # 0 udp 模式，1 tcp 被动模式, 2 tcp 主动模式。 (兼容enable_tcp 为0/1)
            param["tcp_mode"] = tcpMode
            param["stream_id"] = streamId
            if reUsePort is not None:
                param["re_use_port"] = "1" if reUsePort else "0"
            if onlyAuto is not None:
                param["only_audio"] = "1" if onlyAuto else "0"
            if ssrc is not None:
                param["ssrc"] = ssrc
            jsonObject = self.openRtpServer(media, param)
            log.warn("param:%s,createRTPServer:%s", dict(param), jsonObject)
            if jsonObject is not None:
                if get_integer(jsonObject, "code") == 0:
                    result = get_integer(jsonObject, "port")
                else:
                    log.error("创建RTP Server 失败 %s: ", get_string(jsonObject, "msg"))
            else:
                log.error("创建RTP Server 失败: 请检查ZLM服务")
        return result

    def closeRTPServer(self, media: MediaServer, streamId: str) -> bool:  # noqa: N802
        result = False
        param = HashMap()
        param["stream_id"] = streamId
        jsonObject = self.closeRtpServer(media, param)
        if jsonObject is not None:
            if get_integer(jsonObject, "code") == 0:
                result = get_integer(jsonObject, "hit") == 1
            else:
                log.error("关闭RTP Server 失败: " + java_str(get_string(jsonObject, "msg")))
        else:
            # 检查ZLM状态
            log.error("关闭RTP Server 失败: 请检查ZLM服务")
        return result

    def getPortFromUdpPortRange(self, udpPortRange: str) -> int:  # noqa: N802
        if self.currentPort == 0:
            udpPortRangeStrArray = udpPortRange.split(",")
            try:
                self.udpPortRangeArray[0] = java_parse_int(udpPortRangeStrArray[0])
                self.udpPortRangeArray[1] = java_parse_int(udpPortRangeStrArray[1])
            except (ValueError, IndexError) as e:
                raise NumberFormatException(java_str(e)) from None

        if self.currentPort == 0 or self._current_then_bump() > self.udpPortRangeArray[1]:
            self.currentPort = self.udpPortRangeArray[0]
            return self.udpPortRangeArray[0]
        if self.currentPort % 2 == 1:
            self.currentPort += 1
        port = self.currentPort
        self.currentPort += 1
        return port

    def _current_then_bump(self) -> int:
        """The post-increment ``currentPort++``: the old value is what gets compared."""
        current = self.currentPort
        self.currentPort += 1
        return current

    # ---------------------------------------------------------------- 获取截图

    def getSnap(  # noqa: N802
        self,
        media: MediaServer,
        streamUrl: str,
        timeout_sec: int,
        expire_sec: int,
        fileName: str,  # noqa: N803
    ) -> None:
        param = HashMap()
        param["url"] = streamUrl
        param["timeout_sec"] = timeout_sec
        param["expire_sec"] = expire_sec
        self.sendGetForImg(media, "getSnap", param, fileName)

    def sendGetForImg(self, media: MediaServer, api: str, params: dict, fileName: str) -> None:  # noqa: N802
        host, port = _host_and_port(media)
        if not host or port <= 0:  # HttpUrl.parse(url) == null: the request is never built
            return
        path = "/index/api/" + api
        query = [("secret", media.secret)]
        if params is not None:
            for key, value in params.items():
                query.append((key, value))
        url = f"http://{host}:{port}{path}"
        try:
            connection = http.client.HTTPConnection(host, port=port, timeout=CONNECT_TIMEOUT)
            try:
                connection.connect()
                connection.timeout = READ_TIMEOUT
                connection.request(
                    "GET",
                    path + "?" + _form_urlencode(query),
                    headers={
                        "Host": f"{host}:{port}",
                        "Connection": "Keep-Alive",
                        "Accept-Encoding": "gzip",
                        "User-Agent": "okhttp/3.12.0",
                    },
                )
                response = connection.getresponse()
                if 200 <= response.status < 300:
                    snapFolder = os.path.join(java_str(getDefaultBaseDir()), "snap")
                    if not os.path.exists(snapFolder):
                        if not _mkdirs(snapFolder):
                            log.warn("%s路径创建失败", os.path.abspath(snapFolder))
                    snapFile = os.path.join(snapFolder, fileName)
                    log.info("截图成功：%s", os.path.abspath(snapFile))
                    with open(snapFile, "wb") as outStream:
                        outStream.write(response.read())
                else:
                    log.error("[ %s ]请求失败: %s %s", url, response.status, response.reason)
            finally:
                connection.close()
        except ConnectionRefusedError as e:
            log.error("连接ZLM失败: %s, %s", e.strerror or e, e)
            log.info("请检查media配置并确认ZLM已启动...")
        except OSError as e:
            log.error("[ %s ]请求失败: %s", url, e)


def _mkdirs(path: str) -> bool:
    """File.mkdirs(): true only when the directory exists at the end."""
    try:
        os.makedirs(path, exist_ok=True)
    except OSError:
        return False
    return os.path.isdir(path)
