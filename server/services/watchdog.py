"""桌面模式看门狗：浏览器全关了，服务自己退。

只在免安装版（exe）里启用。源码部署是给全组公用的常驻服务，关一个网页
不该把别人的任务砍了，所以那边默认不开。

判定依据是**页面连接**，不是定时心跳：
- 页面开着（哪怕切到后台）SSE 长连接一直在，服务就当有人在用
- 页面关掉 → 连接断 → 计数归零 → 空闲超时后退

之所以不信定时器：浏览器会把后台标签的 setInterval 节流到一分钟一次，
拿它当心跳会让"页面还开着"被误判成"人走了"。
前端另外还有一路 /api/ping 兜底，覆盖 SSE 被代理掐掉的情况。

退出保护：
- 队列里还有任务（排队或转换中）时不退，免得把正在跑的活砍了
- 启动后一直没人打开页面，给它 GRACE 秒再退，别刚拉起就自杀
"""

import logging
import os
import time

log = logging.getLogger("pdfhub.watchdog")

IDLE_SECONDS = float(os.getenv("PDFHUB_AUTOCLOSE_IDLE", "15"))
GRACE_SECONDS = float(os.getenv("PDFHUB_AUTOCLOSE_GRACE", "180"))

_connected = 0
_started = time.time()
_last_seen = _started
_ever_seen = False


def touch() -> None:
    global _last_seen, _ever_seen
    _last_seen = time.time()
    _ever_seen = True


def page_connected() -> None:
    global _connected
    _connected += 1
    touch()


def page_disconnected() -> None:
    global _connected
    _connected = max(0, _connected - 1)
    touch()


def snapshot() -> dict:
    return {
        "pages": _connected,
        "idle_s": round(time.time() - _last_seen, 1),
        "idle_limit": IDLE_SECONDS,
        "grace_left": round(max(0.0, GRACE_SECONDS - (time.time() - _started)), 1),
    }


async def watch(server, is_busy) -> None:
    """每 2 秒看一次，该退就把 uvicorn 的 should_exit 立起来。"""
    import asyncio

    log.info("看门狗启动：页面全关后 %.0f 秒退出，启动宽限 %.0f 秒",
             IDLE_SECONDS, GRACE_SECONDS)
    while True:
        await asyncio.sleep(2)
        if _connected > 0:
            continue
        try:
            if is_busy():
                touch()          # 还有活在跑，别退
                continue
        except Exception:
            pass
        if not _ever_seen and time.time() - _started < GRACE_SECONDS:
            continue
        if time.time() - _last_seen < IDLE_SECONDS:
            continue
        log.info("页面已关闭 %.0f 秒，服务自动退出", time.time() - _last_seen)
        server.should_exit = True
        return
