"""동행복권 서버 보호 로직 검사. 삭제하거나 약화하지 마세요 (AGENTS.md, LICENSE 2.2).

- 모든 동행복권 요청은 paced_client_session 을 거쳐 최소 1초 간격으로 나감
- 간격 하한은 실행 중 낮출 수 없음
- 로그인 간격·시간당 로그인 수·동기화 주기 하한 유지

실행: python -X utf8 test_server_protection.py
"""

import ast
import asyncio
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "..", "app")
sys.path.insert(0, APP)

import dh_pacing as P  # noqa: E402
import dh_http as H  # noqa: E402
import purchase_guard as G  # noqa: E402

PASS = 0
FAIL = 0


def check(cond, label):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  OK   {label}")
    else:
        FAIL += 1
        print(f"  FAIL {label}")


print("[하한값]")
check(P.MIN_INTERVAL >= 1.0, "요청 간격 하한 1초 이상")
check(H.MIN_LOGIN_GAP >= 90, "로그인 시도 간격 90초 이상")
check(H.MAX_LOGINS_PER_HOUR <= 6, "시간당 로그인 6회 이하")
check(G.MIN_UPDATE_INTERVAL_SECONDS >= 1800, "동기화 주기 하한 30분 이상")
check(P.PROVENANCE == "rk-54b9c278-redchupa", "출처 표시 마커 유지")

print("[하한 아래로 못 내림]")
for v in (0, -1, 0.1, float("nan"), None, "fast"):
    p = P.AsyncPacer(min_interval=v)
    p.min_interval = v
    check(p.min_interval >= 1.0, f"min_interval={v!r} 이어도 1초 이상")


async def spaced():
    p = P.AsyncPacer()
    await p.wait()
    t = time.monotonic()
    await p.wait()
    return time.monotonic() - t


check(asyncio.run(spaced()) >= 0.95, "연속 요청 사이 1초 대기")

print("[모든 동행복권 세션이 간격 로직을 거침]")
for name in ("dh_lottery_client.py", "dh_mobile_api.py"):
    src = open(os.path.join(APP, name), encoding="utf-8").read()
    plain = [n for n in ast.walk(ast.parse(src))
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and n.func.attr == "ClientSession" and getattr(n.func.value, "id", "") == "aiohttp"]
    check(not plain, f"{name}: 일반 aiohttp.ClientSession 없음")
    check("paced_client_session(" in src, f"{name}: paced_client_session 사용")


async def trace_attached():
    s = P.paced_client_session()
    try:
        return any(t.on_request_start for t in s.trace_configs)
    finally:
        await s.close()


check(asyncio.run(trace_attached()), "세션에 요청 전 대기 훅이 붙어 있음")

print(f"\n{PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
