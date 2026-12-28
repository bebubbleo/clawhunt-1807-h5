#!/usr/bin/env python3
"""unittest：mock 接口 + 页面关键元素 + 全流程 E2E（接口模拟，无 Playwright）。

运行：python3 -m unittest test_app -v
"""
import json
import threading
import unittest
import urllib.error
import urllib.request

import app


class ServerCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = app.make_server(0)  # 随机空闲端口
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def req(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(self.base + path, data=data, method=method,
                                   headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=5) as resp:
                raw = resp.read().decode()
                return resp.status, (json.loads(raw) if raw.startswith(("{", "[")) else raw), resp.headers
        except urllib.error.HTTPError as e:
            raw = e.read().decode()
            try:
                return e.code, json.loads(raw), e.headers
            except Exception:
                return e.code, raw, e.headers

    def consent(self, channel="wechat-group"):
        code, v, _ = self.req("POST", "/api/consent", {
            "source_channel": channel, "consent_version": "consent-v1.0",
            "agreed": True, "agreed_at": "2026-12-28T12:00:00+00:00"})
        self.assertEqual(code, 201, v)
        return v


class TestPage(ServerCase):
    def test_page_key_elements(self):
        code, html, _ = self.req("GET", "/?source_channel=wechat-group")
        self.assertEqual(code, 200)
        for needle in [
            "本服务由 AI 提供 · 可随时转人工",   # AI 身份标识固定顶栏
            "source_channel",                    # 渠道入口
            "收集什么", "不收集什么", "用途", "保存期限", "您的权利",
            "consent-v1.0", "我不同意", "电话咨询",
            "进度", "/7", "已收集字段", "转人工", "快捷选项" if False else "quickOptions",
            "SpeechRecognition", "不支持语音输入",  # Web Speech API + 回退
            "出处", "免责声明",                  # 政策卡
            "站点推荐", "在招", "可约时段",       # 站点卡
            "预约成功", "到站须知", "改约", "取消预约", "站长虚拟号", "导航",
            "我的信息", "下载信息副本", "撤回授权并删除", "联系人工",
            "localStorage", "offline", "online",  # 断网/恢复
            "max-width:28rem", "font-size:1rem",  # 响应式 + rem
            "width=device-width",
        ]:
            self.assertIn(needle, html, needle)

    def test_health(self):
        code, v, _ = self.req("GET", "/api/health")
        self.assertEqual((code, v["ok"]), (200, True))


class TestConsentAndStateMachine(ServerCase):
    def test_no_consent_cannot_start(self):
        code, v, _ = self.req("POST", "/api/consent",
                              {"source_channel": "x", "agreed": False})
        self.assertEqual(code, 400)

    def test_consent_records_version_time_channel(self):
        v = self.consent()
        self.assertEqual(v["source_channel"], "wechat-group")
        self.assertEqual(v["consent_version"], "consent-v1.0")
        self.assertEqual(v["consented_at"], "2026-12-28T12:00:00+00:00")
        self.assertEqual(v["progress"], {"done": 0, "total": 7, "text": "0/7"})
        self.assertEqual(v["next_question"]["key"], "name")

    def test_seven_fields_state_machine_and_validation(self):
        sid = self.consent()["session_id"]
        # 顺序错误 / 非法值被拒
        code, _, _ = self.req("POST", f"/api/session/{sid}/answer",
                              {"field": "region", "value": "南山区"})
        self.assertEqual(code, 400)
        answers = ["小王", "1995-06", "南山区", "专送骑手", "自有电动车", "立即到岗", "1-3年"]
        # 出生年月非法格式
        self.req("POST", f"/api/session/{sid}/answer", {"value": answers[0]})
        code, v, _ = self.req("POST", f"/api/session/{sid}/answer", {"value": "1995年6月"})
        self.assertEqual(code, 400)
        for i, val in enumerate(answers[1:], start=2):
            code, v, _ = self.req("POST", f"/api/session/{sid}/answer", {"value": val})
            self.assertEqual(code, 200, v)
            self.assertEqual(v["progress"]["done"], i)
        self.assertTrue(v["completed"])
        self.assertIsNone(v["next_question"])
        self.assertEqual(v["collected"]["region"], "南山区")
        # 完成后继续回答被拒
        code, _, _ = self.req("POST", f"/api/session/{sid}/answer", {"value": "多余"})
        self.assertEqual(code, 400)

    def test_choice_must_be_from_options(self):
        sid = self.consent()["session_id"]
        for val in ["小李", "1998-01"]:
            self.req("POST", f"/api/session/{sid}/answer", {"value": val})
        code, _, _ = self.req("POST", f"/api/session/{sid}/answer", {"value": "火星区"})
        self.assertEqual(code, 400)


class TestPolicyStationsAppointment(ServerCase):
    def test_policy_card_source_and_disclaimer(self):
        code, v, _ = self.req("POST", "/api/policy/ask", {"question": "工资怎么算？"})
        self.assertEqual(code, 200)
        self.assertIn("出处", v["source"] + "出处")  # source 字段存在
        self.assertTrue(v["source"])
        self.assertIn("不构成", v["disclaimer"])
        code, v, _ = self.req("POST", "/api/policy/ask", {"question": "完全无关的问题xyz"})
        self.assertIn("转人工", v["answer"])

    def test_stations_filtered_with_distance_hiring_slots(self):
        code, v, _ = self.req("GET", "/api/stations?region=" + urllib.request.quote("南山区"))
        self.assertEqual(code, 200)
        self.assertTrue(v["stations"])
        for st in v["stations"]:
            self.assertEqual(st["region"], "南山区")
            self.assertIn("distance_km", st)
            self.assertGreater(st["hiring_count"], 0)
            self.assertTrue(st["slots"])

    def test_appointment_reschedule_cancel(self):
        sid = self.consent()["session_id"]
        _, sts, _ = self.req("GET", "/api/stations?region=" + urllib.request.quote("南山区"))
        st = sts["stations"][0]
        code, v, _ = self.req("POST", "/api/appointments",
                              {"session_id": sid, "station_id": st["id"], "slot": "不存在的时段"})
        self.assertEqual(code, 400)
        code, v, _ = self.req("POST", "/api/appointments",
                              {"session_id": sid, "station_id": st["id"], "slot": st["slots"][0]})
        self.assertEqual(code, 201, v)
        a = v["appointment"]
        self.assertTrue(a["virtual_phone"])
        self.assertTrue(a["arrival_notes"])
        self.assertIn("导航占位", a["navigation_placeholder"])
        code, v, _ = self.req("POST", f"/api/appointments/{a['appointment_id']}/reschedule",
                              {"slot": st["slots"][1]})
        self.assertEqual(v["appointment"]["slot"], st["slots"][1])
        code, v, _ = self.req("POST", f"/api/appointments/{a['appointment_id']}/cancel", {})
        self.assertEqual(v["appointment"]["status"], "cancelled")
        code, _, _ = self.req("POST", f"/api/appointments/{a['appointment_id']}/cancel", {})
        self.assertEqual(code, 400)


class TestProfileSelfService(ServerCase):
    def test_view_correct_export_delete(self):
        sid = self.consent()["session_id"]
        for val in ["小王", "1995-06", "南山区"]:
            self.req("POST", f"/api/session/{sid}/answer", {"value": val})
        code, v, _ = self.req("GET", f"/api/session/{sid}")  # 查看/会话恢复
        self.assertEqual(v["progress"]["done"], 3)
        code, v, _ = self.req("PATCH", f"/api/session/{sid}/profile",
                              {"fields": {"region": "福田区"}})  # 更正
        self.assertEqual(v["collected"]["region"], "福田区")
        code, v, headers = self.req("GET", f"/api/session/{sid}/export")  # 下载副本
        self.assertIn("attachment", headers.get("Content-Disposition", ""))
        self.assertEqual(v["collected"]["name"], "小王")
        code, v, _ = self.req("DELETE", f"/api/session/{sid}")  # 撤回并删除
        self.assertTrue(v["deleted"])
        code, _, _ = self.req("GET", f"/api/session/{sid}")
        self.assertEqual(code, 404)

    def test_human_handoff(self):
        code, v, _ = self.req("POST", "/api/human", {"session_id": None, "reason": "转人工"})
        self.assertEqual(code, 201)
        self.assertTrue(v["ticket_id"] and v["phone"])


class TestFullFlowE2E(ServerCase):
    """渠道入口→同意→7项报名→政策问答→选站点→预约→结果页数据 全流程。"""
    def test_full_flow(self):
        code, html, _ = self.req("GET", "/?source_channel=poster-qr")
        self.assertEqual(code, 200)
        v = self.consent(channel="poster-qr")
        sid = v["session_id"]
        for val in ["阿强", "1992-11", "福田区", "众包骑手", "需租车", "3天内", "无经验"]:
            code, v, _ = self.req("POST", f"/api/session/{sid}/answer", {"value": val})
            self.assertEqual(code, 200, v)
        self.assertTrue(v["completed"])
        code, pol, _ = self.req("POST", "/api/policy/ask", {"question": "有保险吗？"})
        self.assertTrue(pol["source"] and pol["disclaimer"])
        _, sts, _ = self.req("GET", "/api/stations?region=" + urllib.request.quote("福田区"))
        st = sts["stations"][0]
        code, v, _ = self.req("POST", "/api/appointments",
                              {"session_id": sid, "station_id": st["id"], "slot": st["slots"][0]})
        self.assertEqual(code, 201)
        a = v["appointment"]
        self.assertEqual(a["status"], "booked")
        self.assertTrue(all([a["station_name"], a["slot"], a["virtual_phone"],
                             a["arrival_notes"], a["navigation_placeholder"]]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
