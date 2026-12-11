"""연금복권 구매 흐름 회귀 테스트(가짜 페이지, 실제 브라우저·구매 없음).

실행: python -X utf8 test_pension_flow.py
v2.11.2 제보: "1매 샀는데 2매가 결제됨". 원인 후보였던 번호확정(doVerify) 재호출을 막았는지,
그리고 완료 화면에 요청보다 많은 티켓이 보이면 숨기지 않고 경고하는지 검사한다.
"""

import asyncio
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "..", "app")
sys.path.insert(0, APP)
os.environ.setdefault("DHL_DATA_DIR", tempfile.mkdtemp(prefix="dhl_pf_"))

import dh_pension_browser as B  # noqa: E402

PASS = 0
FAIL = 0


def check(cond, label):
    global PASS, FAIL
    if cond:
        PASS += 1
    else:
        FAIL += 1
        print("  FAIL:", label)


async def _no_sleep(*_a, **_k):
    return None


B.asyncio.sleep = _no_sleep  # 테스트 속도용(대기 생략)

# ------------------------------------------------ 1. source: doVerify called in one place only
print("[doVerify 호출 위치]")
src = open(os.path.join(APP, "dh_pension_browser.py"), encoding="utf-8").read()
calls = re.findall(r'_safe_eval\(\s*tab,\s*"doVerify\(\)"\s*\)', src)
check(len(calls) == 1, f"doVerify() 실제 호출은 한 곳뿐 ({len(calls)})")
body = src[src.index("async def _verify_once"):src.index("async def _confirm_order")]
check("for " not in body and "while " not in body, "_verify_once 안에 반복(재호출) 없음")


# ------------------------------------------------ 2. slow verify → stop before payment
class FakeBrowser(B.DhPensionBrowser):
    def __init__(self, idle_results, tickets=None):
        super().__init__("sampleid01", "pw")
        self.calls = []
        self.idle_results = list(idle_results)
        self.tickets = tickets or []
        self._dialog_msgs = []

    async def _safe_eval(self, tab, expr):
        self.calls.append(expr)
        if "typeof selNumberPopup" in expr:
            return True
        m = re.search(r"const g = (\d)|getElementById\('group_sel(\d)'\)", expr)
        if m:
            g = m.group(1) or m.group(2)
            return '{"found": true, "target": true, "all": false, "checked": ["group_sel%s"]}' % g
        return None

    async def _wait_ajax_idle(self, tab, timeout):
        return self.idle_results.pop(0) if self.idle_results else True

    async def _wait_js(self, tab, expr, timeout):
        return True

    async def _ensure_balance(self, tab, amount):
        return None

    async def _confirm_order(self, tab, count, dialogs_before):
        return None

    async def _extract_tickets(self, tab):
        return list(self.tickets)

    async def _resolve_round(self):
        return 344


class FakeTab:
    async def get(self, url):
        return None


print("[응답이 늦을 때]")
fb = FakeBrowser(idle_results=[True, False])  # 앞선 요청 대기 OK, doVerify 응답은 끝내 안 옴
try:
    asyncio.run(fb._purchase(FakeTab(), 1))
    check(False, "늦으면 예외로 중단")
except B.DhPensionBrowserError as e:
    check("구매하지 않았습니다" in str(e) and "지출 없음" in str(e), "결제 전 중단 문구")
check(fb.calls.count("doVerify()") == 1, f"doVerify 는 한 번만 ({fb.calls.count('doVerify()')})")
check("doOrder()" not in fb.calls, "doOrder(결제) 호출 안 함")

print("[정상 1매]")
fb = FakeBrowser(idle_results=[], tickets=[{"no": 1, "group": 2, "numbers": "123456"}])
res = asyncio.run(fb._purchase(FakeTab(), 1))
check(len(res) == 1 and fb.calls.count("doVerify()") == 1 and fb.calls.count("doOrder()") == 1, "1매: verify 1회·order 1회")

print("[5매]")
fb = FakeBrowser(idle_results=[], tickets=[{"no": i, "group": i, "numbers": "12345%d" % i} for i in range(1, 6)])
res = asyncio.run(fb._purchase(FakeTab(), 5))
check(fb.calls.count("doVerify()") == 5 and fb.calls.count("doOrder()") == 1 and len(res) == 5, "5매: 줄마다 verify 1회")

print("[완료 화면에 더 많은 티켓]")
fb = FakeBrowser(idle_results=[], tickets=[{"no": 1, "group": 2, "numbers": "123456"}, {"no": 2, "group": 2, "numbers": "123456"}])


async def run_do_buy():
    async def fake_session(work):
        return await work(FakeTab())
    fb._session = fake_session
    return await fb._do_buy(1)


r = asyncio.run(run_do_buy())
check(r["count"] == 1 and len(r["extra_tickets"]) == 1, "요청분과 추가분을 나눠 돌려줌(숨기지 않음)")
w = B.extra_ticket_warning(1, r["extra_tickets"])
check("1매 외에 1매" in w and "구매내역" in w, "경고 문구")
check(B.extra_ticket_warning(1, []) == "", "추가분 없으면 경고 없음")
check("40초" in B.verify_timeout_message("조1"), "대기 시간 안내")

# ------------------------------------------------ 3. main: warning sensor + conservative daily count
print("[main 처리]")
import main as M  # noqa: E402

published = {}


async def fake_publish(account, entity_id, state, attributes=None):
    published[entity_id] = state


async def fake_refresh(account):
    return None


M.publish_sensor_for_account = fake_publish
M._refresh_pension_history_after_purchase = fake_refresh


class FakePension:
    async def async_buy_auto(self, count):
        return {"round": 344, "count": 1, "amount": 1000, "numbers": "2조 123456",
                "tickets": [{"group": 2, "numbers": "123456"}], "extra_tickets": [{"group": 2, "numbers": "654321"}]}


acc = M.AccountData("sampleid01", "pw")
acc.pension = FakePension()
M.accounts["sampleid01"] = acc
M.purchase_guard.reset()
M.pension_daily_tracker._counts.clear()
asyncio.run(M.execute_pension_purchase(acc, 1))
check(str(published.get("pension720_purchase_error", "")).startswith("⚠️") and "654321" in published["pension720_purchase_error"],
      "추가 티켓이 보이면 오류 센서에 경고(없음으로 지우지 않음)")
cnt = M.pension_daily_tracker.get_today_count("sampleid01")
check(cnt == 2, f"하루 한도는 화면에 보인 2매로 셈 ({cnt})")


# ------------------------------------------------ 4. 이슈 #4: '모든 조'로 5매 결제 방지
print("[조 선택 확인 — 이슈 #4]")
ok = '{"found": true, "target": true, "all": false, "checked": ["group_sel4"]}'
check(B.group_selection_ok(ok, 4), "요청 조만 선택 → 통과")
check(not B.group_selection_ok('{"found": true, "target": false, "all": true, "checked": ["group_sel0"]}', 4), "모든 조 → 중단")
check(not B.group_selection_ok('{"found": true, "target": true, "all": true, "checked": ["group_sel0", "group_sel4"]}', 4), "모든 조 같이 켜짐 → 중단")
check(not B.group_selection_ok('{"found": false}', 4), "라디오 없음 → 중단")
check(not B.group_selection_ok(None, 4), "읽기 실패 → 중단")
check(not B.group_selection_ok("garbage", 4), "깨진 값 → 중단")
check(B.cart_anomaly("모든조 447213 1,000원", 4, "447213") != "", "장바구니에 모든조 → 감지")
check(B.cart_anomaly("1조 447213\n2조 447213\n4조 447213", 4, "447213") != "", "다른 조 줄 → 감지")
check(B.cart_anomaly("4조 447213 1,000원", 4, "447213") == "", "요청 줄만 → 통과")
check(B.cart_anomaly("", 4, "447213") == "", "화면 글자 없음 → 다른 안전장치에 맡김")
check(B.order_confirm_mismatch("5매 5,000원 구매하시겠습니까?", 1), "확인창 5매 → 취소")
check(not B.order_confirm_mismatch("1매 1,000원 구매하시겠습니까?", 1), "확인창 1매 → 수락")
check(not B.order_confirm_mismatch("구매하시겠습니까?", 1), "매수 없는 확인창 → 수락")


class GroupStuckBrowser(FakeBrowser):
    """조 클릭이 먹지 않아 '모든 조'가 남는 사이트를 흉내."""

    async def _safe_eval(self, tab, expr):
        self.calls.append(expr)
        if "typeof selNumberPopup" in expr:
            return True
        if "group_sel" in expr:
            return '{"found": true, "target": false, "all": true, "checked": ["group_sel0"]}'
        if "num_full_list" in expr or "numdgroup" in expr:
            return "447213"
        return None


class ResetAfterDigitsBrowser(FakeBrowser):
    """번호 입력 뒤 조 선택이 '모든 조'로 되돌아가는 사이트를 흉내."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.digits_done = False

    async def _safe_eval(self, tab, expr):
        self.calls.append(expr)
        if "typeof selNumberPopup" in expr:
            return True
        if "num_full_list" in expr:
            self.digits_done = True
            return 6
        if "numdgroup" in expr:
            return "447213"
        if "group_sel" in expr:
            if self.digits_done:
                return '{"found": true, "target": false, "all": true, "checked": ["group_sel0"]}'
            return '{"found": true, "target": true, "all": false, "checked": ["group_sel4"]}'
        return None


class CartAllBrowser(FakeBrowser):
    async def _safe_eval(self, tab, expr):
        r = await super()._safe_eval(tab, expr)
        if "numdgroup" in expr:
            return "447213"
        if "document.body.innerText" in expr:
            return "선택번호 모든조 447213"
        return r

    async def _check_soldout(self, tab):
        return False, ""


for cls, label in ((GroupStuckBrowser, "조 클릭 실패"), (ResetAfterDigitsBrowser, "번호 입력 후 조 초기화"), (CartAllBrowser, "장바구니에 모든 조")):
    fb = cls(idle_results=[], tickets=[{"no": 1, "group": 4, "numbers": "447213"}])
    try:
        asyncio.run(fb._purchase_manual(FakeTab(), 4, "447213"))
        check(False, f"{label}: 예외로 중단")
    except B.DhPensionBrowserError as e:
        check("지출 없음" in str(e), f"{label}: 결제 전 중단 문구 ({str(e)[:60]})")
        check(not getattr(e, "uncertain", False), f"{label}: 확정 미구매")
    check("doOrder()" not in fb.calls, f"{label}: doOrder(결제) 호출 안 함")
    if cls is not CartAllBrowser:
        check("doVerify()" not in fb.calls, f"{label}: 번호확정(doVerify)도 안 함")

print("[자동 구매도 조 확인]")
fb = GroupStuckBrowser(idle_results=[])
try:
    asyncio.run(fb._purchase(FakeTab(), 1))
    check(False, "자동: 조 확인 실패 시 중단")
except B.DhPensionBrowserError as e:
    check("지출 없음" in str(e), "자동: 결제 전 중단")
check("doOrder()" not in fb.calls, "자동: doOrder 호출 안 함")

print("[정상 수동 1매 + 금액 기록]")


class ManualOkBrowser(FakeBrowser):
    async def _safe_eval(self, tab, expr):
        r = await super()._safe_eval(tab, expr)
        if "numdgroup" in expr:
            return "447213"
        return r

    async def _check_soldout(self, tab):
        return False, ""


fb = ManualOkBrowser(idle_results=[], tickets=[{"no": 1, "group": 4, "numbers": "447213"}])
res = asyncio.run(fb._purchase_manual(FakeTab(), 4, "447213"))
check(res["group"] == 4 and fb.calls.count("doOrder()") == 1, "정상: 1회 결제")
order_i = fb.calls.index("doOrder()")
check(any("group_sel" in c for c in fb.calls[:order_i]), "결제 전에 조 상태 확인")
reset_i = next(i for i, c in enumerate(fb.calls) if "resetNumber()" in c and "num_full_list" not in c)
grp_i = next(i for i, c in enumerate(fb.calls) if "const g = 4" in c)
check(reset_i < grp_i, "초기화는 조 선택보다 먼저")
digit_js = next(c for c in fb.calls if "num_full_list" in c)
check("if (false)" in digit_js, "번호 입력 단계에서는 초기화 안 함(조 선택 유지)")

fb = ManualOkBrowser(idle_results=[], tickets=[{"no": i, "group": i, "numbers": "447213"} for i in range(1, 6)])


async def run_do_buy_manual():
    async def fake_session(work):
        return await work(FakeTab())
    fb._session = fake_session
    return await fb._do_buy_manual(4, "447213")


r = asyncio.run(run_do_buy_manual())
check(r["amount"] == 5000 and len(r["extra_tickets"]) == 4, f"5매가 보이면 금액 5000원으로 기록 ({r['amount']})")

print(f"\n{PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
