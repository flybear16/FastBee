"""com.fastbee.http.controller.InterceptorController (springboot/fastbee-plugs/fastbee-http/src/main/java/com/fastbee/http/controller/InterceptorController.java):
the interceptor sample: TestInterceptorClient posts to this controller on the development
instance, its ApiClientInterceptor tagging the request with the accessToken header."""

from __future__ import annotations

import logging

from fastbee.app.http import forest

log = logging.getLogger("fastbee")


class InterceptorController:
    def receiveInterceptor(self, request, username):  # noqa: N802
        token = request.getHeader("accessToken")
        log.info("accessToken: %s", token)
        return "ok"

    def testInterceptor(self, username):  # noqa: N802
        response = forest.request(
            "POST",
            f"{forest.DEV_INSTANCE}/receive-interceptor",
            data={"username": username},
            headers={"accessToken": "111111111"},  # ApiClientInterceptor.beforeExecute
        )
        return response.text  # the client's dataType is text: the body as a String
