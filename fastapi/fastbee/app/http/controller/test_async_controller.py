"""com.fastbee.http.controller.TestAsyncController (springboot/fastbee-plugs/fastbee-http/src/main/java/com/fastbee/http/controller/TestAsyncController.java):
the async sample: /async/data answers a one-key map, /async/test is the stress loop of 20000
batches, each batch two latched rounds of 100 concurrent self-calls to the development instance."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import httpx

from fastbee.app.http import forest
from fastbee.web.jackson import HashMap

BATCH = 20000
TOTAL = 100


def _call(client: httpx.Client) -> None:
    try:  # Forest counts the failure in onError and counts the latch down all the same
        client.get(f"{forest.DEV_INSTANCE}/async/data")
    except httpx.RequestError:
        pass


class TestAsyncController:
    def getData(self) -> HashMap:  # noqa: N802
        return HashMap(value="foo")

    def testAsync(self) -> HashMap:  # noqa: N802
        with httpx.Client(trust_env=False, timeout=30.0) as client:
            with ThreadPoolExecutor(max_workers=TOTAL) as pool:
                for _ in range(BATCH):
                    for _ in range(2):  # the two latched rounds of one batch
                        futures = [pool.submit(_call, client) for _ in range(TOTAL)]
                        for future in futures:  # the CountDownLatch: the round completes as one
                            future.result()
        return HashMap(status="ok")
