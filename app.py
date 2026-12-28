#!/usr/bin/env python3
"""ClawHunt 1807 骑手招聘平台 2/5：求职者端 H5（mock demo）。

仅 Python 标准库：http.server 提供 H5 页面 + mock 接口。
启动：python3 app.py  （默认 http://127.0.0.1:1807 ，PORT 环境变量可改）
"""
import json
import os
import re
import threading
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, unquote

CONSENT_VERSION = "consent-v1.0"
HUMAN_PHONE = "400-123-4567"  # mock 人工/电话咨询号码（演示占位）

FIELDS = [
    {"key": "name", "label": "称呼", "question": "您好，我是 AI 招聘助手。请问怎么称呼您？",
     "type": "text", "placeholder": "例如：小王", "options": []},
    {"key": "birth_year_month", "label": "出生年月", "question": "您的出生年月是？（格式 YYYY-MM，例如 1995-06）",
     "type": "text", "placeholder": "1995-06", "options": []},
    {"key": "region", "label": "意向区域", "question": "您希望在哪个区域配送？",
     "type": "choice", "options": ["南山区", "福田区", "宝安区", "龙岗区"]},
    {"key": "position", "label": "岗位意向", "question": "您意向的岗位是？",
     "type": "choice", "options": ["专送骑手", "众包骑手", "站点助理"]},
    {"key": "vehicle", "label": "车辆", "question": "您目前的车辆情况是？",
     "type": "choice", "options": ["自有电动车", "需租车", "自行车", "无车"]},
    {"key": "available_time", "label": "到岗时间", "question": "您最早什么时候可以到岗？",
     "type": "choice", "options": ["立即到岗", "3天内", "1周内", "2周内"]},
    {"key": "experience", "label": "配送经验", "question": "您有多少配送经验？",
     "type": "choice", "options": ["无经验", "1年以内", "1-3年", "3年以上"]},
]
FIELD_KEYS = [f["key"] for f in FIELDS]

STATIONS = [
    {"id": "st-nanshan-01", "name": "南山科技园站", "region": "南山区",
     "address": "南山区科技园路 1 号（mock 地址）", "distance_km": 1.2,
     "hiring_count": 12, "slots": ["明天 09:00", "明天 14:00", "后天 10:00"],
     "virtual_phone": "400-123-4501"},
    {"id": "st-nanshan-02", "name": "南山海岸城站", "region": "南山区",
     "address": "南山区文心五路 2 号（mock 地址）", "distance_km": 2.8,
     "hiring_count": 6, "slots": ["明天 10:30", "后天 09:00"],
     "virtual_phone": "400-123-4502"},
    {"id": "st-futian-01", "name": "福田中心站", "region": "福田区",
     "address": "福田区福华路 3 号（mock 地址）", "distance_km": 1.6,
     "hiring_count": 9, "slots": ["明天 09:30", "明天 15:00", "后天 11:00"],
     "virtual_phone": "400-123-4503"},
    {"id": "st-baoan-01", "name": "宝安中心站", "region": "宝安区",
     "address": "宝安区新安路 4 号（mock 地址）", "distance_km": 2.1,
     "hiring_count": 15, "slots": ["明天 08:30", "后天 14:00"],
     "virtual_phone": "400-123-4504"},
    {"id": "st-longgang-01", "name": "龙岗中心站", "region": "龙岗区",
     "address": "龙岗区龙城大道 5 号（mock 地址）", "distance_km": 3.4,
     "hiring_count": 8, "slots": ["明天 11:00", "后天 09:30"],
     "virtual_phone": "400-123-4505"},
]

POLICIES = [
    (("工资", "薪资", "收入", "多少钱"),
     "骑手收入由配送单量与时段补贴构成，mock 示例区间为每月 6000–10000 元，"
     "具体以站点签约时的计价规则为准。",
     "《骑手计价规则（mock）》第 2 条"),
    (("保险", "社保", "意外"),
     "在岗期间提供意外险（mock 说明），保障范围与投保方式以签约文件为准。",
     "《骑手保障说明（mock）》第 1 条"),
    (("年龄", "几岁", "多大"),
     "报名年龄要求为 18–55 周岁（mock 说明），以身份证核验结果为准。",
     "《报名资格说明（mock）》第 1 条"),
    (("租车", "车辆", "电动车"),
     "无自有车辆可选择站点合作租车（mock 说明），租金与押金以站点公示为准。",
     "《车辆与租车说明（mock）》第 3 条"),
    (("健康证", "体检"),
     "到站需携带有效健康证（mock 说明）；暂无健康证可先预约、按站长指引办理。",
     "《到站材料清单（mock）》第 2 条"),
]
POLICY_DISCLAIMER = "以上为 mock 演示信息，不构成录用或收入承诺；正式政策以签约文件与站点公示为准。"

ARRIVAL_NOTES = [
    "请提前 10 分钟到达站点，前台报预约姓名。",
    "携带身份证原件与健康证（暂无健康证请提前电话说明）。",
    "到站后由站长核验信息并介绍计价、排班与车辆安排。",
]

SESSIONS = {}
APPOINTMENTS = {}
LOCK = threading.Lock()


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def validate_value(key, value):
    value = str(value or "").strip()
    if not value:
        return None, "不能为空"
    field = next(f for f in FIELDS if f["key"] == key)
    if key == "birth_year_month":
        if not re.fullmatch(r"(19|20)\d{2}-(0[1-9]|1[0-2])", value):
            return None, "出生年月格式应为 YYYY-MM，例如 1995-06"
    if field["options"] and value not in field["options"]:
        return None, "请从快捷选项中选择：" + "、".join(field["options"])
    if len(value) > 50:
        return None, "输入过长"
    return value, None


def session_view(s):
    step = len([k for k in FIELD_KEYS if k in s["collected"]])
    nxt = None
    for f in FIELDS:
        if f["key"] not in s["collected"]:
            nxt = f
            break
    return {
        "session_id": s["session_id"],
        "source_channel": s["source_channel"],
        "consent_version": s["consent_version"],
        "consented_at": s["consented_at"],
        "collected": dict(s["collected"]),
        "progress": {"done": step, "total": len(FIELDS), "text": f"{step}/{len(FIELDS)}"},
        "next_question": nxt,
        "completed": nxt is None,
    }


def create_session(source_channel, consent_version, consented_at):
    sid = uuid.uuid4().hex[:16]
    s = {"session_id": sid, "source_channel": source_channel or "direct",
         "consent_version": consent_version, "consented_at": consented_at,
         "collected": {}, "created_at": now_iso()}
    with LOCK:
        SESSIONS[sid] = s
    return s


HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>骑手报名 · AI 招聘助手</title>
<style>
*{box-sizing:border-box}
html{font-size:16px}
body{margin:0;font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;
 background:#f4f6f8;color:#1c2530;line-height:1.55;word-break:break-word}
.ai-bar{position:fixed;top:0;left:0;right:0;z-index:50;background:#123a5f;color:#fff;
 padding:.55rem 1rem;font-size:.9rem;text-align:center}
.ai-bar button{margin-left:.5rem;background:#ffb020;border:0;border-radius:1rem;
 padding:.2rem .7rem;font-size:.85rem;cursor:pointer}
.wrap{max-width:28rem;margin:0 auto;padding:3.6rem 1rem 2.5rem;width:100%}
.card{background:#fff;border-radius:1rem;padding:1.1rem;margin-bottom:1rem;
 box-shadow:0 .1rem .5rem rgba(0,0,0,.06);min-width:0}
h1{font-size:1.35rem;margin:.2rem 0 .6rem} h2{font-size:1.1rem;margin:.2rem 0 .6rem}
.muted{color:#5b6b7a;font-size:.9rem}
.btn{display:inline-block;width:100%;padding:.85rem 1rem;border:0;border-radius:.8rem;
 background:#0a7cff;color:#fff;font-size:1rem;cursor:pointer;text-align:center;text-decoration:none}
.btn[disabled]{background:#b9c6d2;cursor:not-allowed}
.btn.secondary{background:#eef3f8;color:#123a5f}
.btn.danger{background:#d93636}
.btn+.btn{margin-top:.6rem}
label.consent{display:flex;gap:.6rem;align-items:flex-start;margin:1rem 0;font-size:.95rem}
label.consent input{width:1.2rem;height:1.2rem;flex:0 0 auto;margin-top:.15rem}
ul{padding-left:1.2rem;margin:.4rem 0}
.progress-track{height:.6rem;background:#e3ebf2;border-radius:1rem;overflow:hidden}
.progress-fill{height:100%;background:#0a7cff;width:0;transition:width .3s}
.chips{display:flex;flex-wrap:wrap;gap:.4rem;margin:.6rem 0}
.chip{background:#e8f2fd;color:#123a5f;border-radius:1rem;padding:.2rem .65rem;font-size:.85rem}
.bubble{max-width:88%;padding:.7rem .9rem;border-radius:1rem;margin:.5rem 0;clear:both}
.bubble.ai{background:#fff;float:left;border-bottom-left-radius:.25rem}
.bubble.me{background:#0a7cff;color:#fff;float:right;border-bottom-right-radius:.25rem}
.clear{clear:both}
.quick{display:flex;flex-wrap:wrap;gap:.5rem;margin:.8rem 0}
.quick button{border:1px solid #0a7cff;background:#fff;color:#0a7cff;border-radius:1rem;
 padding:.5rem .9rem;font-size:.95rem;cursor:pointer}
.row{display:flex;gap:.5rem;flex-wrap:wrap}
.row input,.row select{flex:1 1 8rem;min-width:0;padding:.8rem;border:1px solid #c8d4df;
 border-radius:.8rem;font-size:1rem}
.row button{flex:0 0 auto;padding:.8rem 1rem;border:0;border-radius:.8rem;background:#0a7cff;color:#fff;cursor:pointer}
.row button.voice{background:#eef3f8;color:#123a5f}
.tag{display:inline-block;background:#fff4d6;color:#7a5200;border-radius:.4rem;
 padding:.1rem .5rem;font-size:.8rem;margin-bottom:.4rem}
.disclaimer{color:#7a5200;font-size:.85rem;background:#fffaf0;border-radius:.6rem;padding:.6rem}
.station{border:1px solid #e0e9f1;border-radius:.9rem;padding:.9rem;margin:.7rem 0}
.slot{border:1px solid #0a7cff;background:#fff;color:#0a7cff;border-radius:1rem;
 padding:.45rem .8rem;margin:.25rem .25rem 0 0;cursor:pointer;font-size:.9rem}
.slot.sel{background:#0a7cff;color:#fff}
#toast{position:fixed;left:50%;transform:translateX(-50%);bottom:1.2rem;z-index:60;
 background:#1c2530;color:#fff;padding:.6rem 1rem;border-radius:1rem;font-size:.9rem;display:none;
 max-width:92vw;text-align:center}
.field{margin:.7rem 0}.field label{display:block;font-size:.9rem;color:#5b6b7a;margin-bottom:.25rem}
.field input{width:100%;padding:.75rem;border:1px solid #c8d4df;border-radius:.7rem;font-size:1rem}
[hidden]{display:none!important}
@media (max-width:26rem){.wrap{padding-left:.75rem;padding-right:.75rem}.card{padding:.95rem}}
</style>
</head>
<body>
<header class="ai-bar">本服务由 AI 提供 · 可随时转人工
  <button type="button" id="barHuman">转人工</button></header>

<main class="wrap">
  <p class="muted" id="channelLine">渠道入口 source_channel：<span id="channelVal">direct</span></p>
  <p class="muted" id="netLine" aria-live="polite"></p>

  <!-- 1. 告知同意页 -->
  <section id="screenConsent" class="card">
    <h1>骑手报名 · 告知与同意</h1>
    <p>开始前请先看清以下说明。本服务由 AI 提供 · 可随时转人工。</p>
    <h2>收集什么</h2>
    <ul><li>称呼、出生年月、意向区域、岗位意向、车辆情况、到岗时间、配送经验（共 7 项）</li>
        <li>渠道来源（source_channel）、同意版本号与同意时间、预约的站点与时段</li></ul>
    <h2>不收集什么</h2>
    <ul><li>不收集身份证号、银行卡号、精确住址、通讯录与位置轨迹</li>
        <li>本演示为 mock，不会把信息发送到任何真实招聘系统</li></ul>
    <h2>用途</h2>
    <ul><li>匹配附近站点、安排到站预约、回答政策问题、必要时由人工跟进</li></ul>
    <h2>保存期限</h2>
    <ul><li>报名信息保存至招聘结束或您撤回授权为止，最长不超过 180 天（mock 说明），到期删除</li></ul>
    <h2>您的权利</h2>
    <ul><li>随时查看、更正我的信息，下载信息副本（JSON）</li>
        <li>随时撤回授权并删除信息；随时转人工或电话咨询</li></ul>
    <label class="consent"><input type="checkbox" id="agreeBox">
      <span>我已阅读并同意以上告知（同意版本 consent-v1.0），同意按上述用途收集我的报名信息。</span></label>
    <button class="btn" id="startBtn" disabled>勾选同意后开始报名</button>
    <button class="btn secondary" id="disagreeBtn" type="button">我不同意</button>
    <p id="disagreeBox" hidden>您可以不使用 AI 报名，改为电话咨询：
      <a href="tel:400-123-4567">拨打 400-123-4567（mock）</a>，人工会为您登记。</p>
  </section>

  <!-- 2. 对话页 -->
  <section id="screenChat" class="card" hidden>
    <h2>AI 报名对话</h2>
    <p class="muted">进度 <span id="progressText">0/7</span></p>
    <div class="progress-track"><div class="progress-fill" id="progressFill"></div></div>
    <div class="chips" id="collectedChips" aria-label="已收集字段"></div>
    <div id="bubbles" aria-live="polite"></div><div class="clear"></div>
    <div class="quick" id="quickOptions"></div>
    <div class="row">
      <input id="answerInput" type="text" placeholder="输入回答" aria-label="输入回答">
      <button type="button" class="voice" id="voiceBtn">🎙 语音输入</button>
      <button type="button" id="sendBtn">发送</button>
    </div>
    <p class="muted" id="voiceHint"></p>
    <button class="btn secondary" id="humanBtn" type="button">转人工</button>
    <button class="btn secondary" id="toProfileBtn" type="button">查看 / 更正我的信息</button>
  </section>

  <!-- 3. 政策问答 + 站点推荐 -->
  <section id="screenPolicy" class="card" hidden>
    <h2>政策问答</h2>
    <div class="quick" id="policyChips"></div>
    <div class="row"><input id="policyInput" placeholder="例如：工资怎么算？保险有吗？">
      <button type="button" id="policyBtn">提问</button></div>
    <div id="policyCard"></div>
    <button class="btn" id="toStationsBtn" type="button" style="margin-top:1rem">查看推荐站点并预约</button>
  </section>

  <section id="screenStations" class="card" hidden>
    <h2>站点推荐</h2>
    <p class="muted">按您的意向区域推荐（mock 数据）：距离 / 在招人数 / 可约时段</p>
    <div id="stationList"></div>
    <button class="btn" id="bookBtn" type="button" disabled>选择时段后确认预约</button>
  </section>

  <!-- 4. 预约结果页 -->
  <section id="screenResult" class="card" hidden>
    <h2>预约成功</h2>
    <div id="resultBody"></div>
    <h2>到站须知</h2><ul id="arrivalNotes"></ul>
    <button class="btn secondary" id="navBtn" type="button">导航到站点（占位）</button>
    <div id="rescheduleBox"></div>
    <button class="btn secondary" id="rescheduleBtn" type="button">改约</button>
    <button class="btn danger" id="cancelBtn" type="button">取消预约</button>
    <a class="btn secondary" id="callMaster" href="tel:400-123-4567">拨打站长虚拟号</a>
    <button class="btn secondary" id="resultProfileBtn" type="button">我的信息（查看/更正/下载/删除）</button>
  </section>

  <!-- 5. 个人信息自助 -->
  <section id="screenProfile" class="card" hidden>
    <h2>我的信息</h2>
    <div id="profileFields"></div>
    <button class="btn" id="saveProfileBtn" type="button">保存更正</button>
    <button class="btn secondary" id="downloadBtn" type="button">下载信息副本（JSON）</button>
    <button class="btn secondary" id="profileHumanBtn" type="button">联系人工</button>
    <button class="btn danger" id="withdrawBtn" type="button">撤回授权并删除我的信息</button>
    <button class="btn secondary" id="backBtn" type="button">返回</button>
  </section>
</main>
<div id="toast" role="status"></div>

<script>
"use strict";
const $=id=>document.getElementById(id);
const params=new URLSearchParams(location.search);
const sourceChannel=params.get("source_channel")||"direct";
$("channelVal").textContent=sourceChannel;
const LS_KEY="rider1807_session";
let state={session_id:null,collected:{},progress:{done:0,total:7},next_question:null,
           appointment:null,selectedStation:null,selectedSlot:null,source_channel:sourceChannel};
const LABELS={name:"称呼",birth_year_month:"出生年月",region:"意向区域",position:"岗位意向",
  vehicle:"车辆",available_time:"到岗时间",experience:"配送经验"};

function toast(msg){const t=$("toast");t.textContent=msg;t.style.display="block";
  setTimeout(()=>t.style.display="none",3200);}
function saveLocal(){try{localStorage.setItem(LS_KEY,JSON.stringify({
  session_id:state.session_id,collected:state.collected,progress:state.progress,
  next_question:state.next_question,appointment:state.appointment,
  source_channel:state.source_channel}));}catch(e){}}
function loadLocal(){try{return JSON.parse(localStorage.getItem(LS_KEY)||"null");}catch(e){return null;}}
async function api(path,opts){
  const r=await fetch(path,Object.assign({headers:{"Content-Type":"application/json"}},opts||{}));
  const data=await r.json().catch(()=>({}));
  if(!r.ok) throw new Error(data.error||("请求失败 "+r.status));
  return data;
}
function show(id){["screenConsent","screenChat","screenPolicy","screenStations",
  "screenResult","screenProfile"].forEach(s=>$(s).hidden=(s!==id));
  if(id==="screenChat"){} window.scrollTo(0,0);}
function bubble(text,who){const d=document.createElement("div");
  d.className="bubble "+who;d.textContent=text;$("bubbles").appendChild(d);
  const c=document.createElement("div");c.className="clear";$("bubbles").appendChild(c);}
function renderProgress(){
  const done=state.progress.done,total=state.progress.total;
  $("progressText").textContent=done+"/"+total;
  $("progressFill").style.width=(total?done/total*100:0)+"%";
  $("collectedChips").innerHTML=Object.keys(state.collected).map(k=>
    '<span class="chip">'+(LABELS[k]||k)+"："+state.collected[k]+"</span>").join("");
}
function renderQuestion(){
  renderProgress();
  const q=state.next_question,quick=$("quickOptions");quick.innerHTML="";
  if(!q){bubble("7 项信息已收集完成！下面可以问政策问题，或直接查看推荐站点预约。","ai");
    $("screenPolicy").hidden=false;return;}
  bubble(q.question,"ai");
  $("answerInput").placeholder=q.placeholder||"输入回答，或点快捷选项";
  (q.options||[]).forEach(opt=>{const b=document.createElement("button");
    b.type="button";b.textContent=opt;b.onclick=()=>submitAnswer(opt);quick.appendChild(b);});
}
async function submitAnswer(value){
  value=(value||"").trim();if(!value){toast("请先输入或选择");return;}
  bubble(value,"me");$("answerInput").value="";
  try{
    const v=await api("/api/session/"+state.session_id+"/answer",
      {method:"POST",body:JSON.stringify({value:value})});
    Object.assign(state,v);saveLocal();renderQuestion();
  }catch(e){toast(e.message);bubble("抱歉："+e.message,"ai");}
}
/* 同意页 */
$("agreeBox").addEventListener("change",e=>{$("startBtn").disabled=!e.target.checked;});
$("disagreeBtn").onclick=()=>{$("disagreeBox").hidden=false;};
$("startBtn").onclick=async()=>{
  if(!$("agreeBox").checked){toast("请先勾选同意");return;}
  try{
    const v=await api("/api/consent",{method:"POST",body:JSON.stringify({
      source_channel:sourceChannel,consent_version:"consent-v1.0",
      agreed:true,agreed_at:new Date().toISOString()})});
    Object.assign(state,v);saveLocal();show("screenChat");renderQuestion();
  }catch(e){toast(e.message);}
};
$("sendBtn").onclick=()=>submitAnswer($("answerInput").value);
$("answerInput").addEventListener("keydown",e=>{if(e.key==="Enter")submitAnswer(e.target.value);});
/* 语音输入：Web Speech API，不支持时回退文字提示 */
$("voiceBtn").onclick=()=>{
  const SR=window.SpeechRecognition||window.webkitSpeechRecognition;
  if(!SR){$("voiceHint").textContent="当前浏览器不支持语音输入（Web Speech API），请改用文字输入。";
    $("answerInput").focus();return;}
  const rec=new SR();rec.lang="zh-CN";rec.interimResults=false;
  rec.onresult=e=>{$("answerInput").value=e.results[0][0].transcript;};
  rec.onerror=()=>{$("voiceHint").textContent="语音识别失败，请改用文字输入。";};
  rec.start();$("voiceHint").textContent="正在聆听，请说话…";
};
/* 转人工 / 联系人工 */
async function contactHuman(){
  try{const v=await api("/api/human",{method:"POST",
    body:JSON.stringify({session_id:state.session_id,reason:"用户主动转人工"})});
    toast(v.message+" 工单号 "+v.ticket_id);
    bubble("已为您转人工（工单 "+v.ticket_id+"），也可直接拨打 "+v.phone,"ai");
  }catch(e){toast("转人工失败，可拨打 400-123-4567");}
}
$("humanBtn").onclick=contactHuman;$("barHuman").onclick=contactHuman;
$("profileHumanBtn").onclick=contactHuman;
/* 政策问答卡 */
["工资怎么算？","有保险吗？","年龄要求？","需要租车吗？","健康证怎么办？"].forEach(q=>{
  const b=document.createElement("button");b.type="button";b.textContent=q;
  b.onclick=()=>{$("policyInput").value=q;askPolicy();};$("policyChips").appendChild(b);});
async function askPolicy(){
  const q=$("policyInput").value.trim();if(!q){toast("请输入问题");return;}
  try{const v=await api("/api/policy/ask",{method:"POST",body:JSON.stringify({question:q})});
    $("policyCard").innerHTML='<div class="station"><span class="tag">出处：'+v.source+
      '</span><p>'+v.answer+'</p><p class="disclaimer">免责声明：'+v.disclaimer+"</p></div>";
  }catch(e){toast(e.message);}
}
$("policyBtn").onclick=askPolicy;
/* 站点推荐与预约 */
$("toStationsBtn").onclick=async()=>{
  show("screenStations");
  const region=state.collected.region||"";
  const v=await api("/api/stations?region="+encodeURIComponent(region));
  const list=$("stationList");list.innerHTML="";
  v.stations.forEach(st=>{
    const d=document.createElement("div");d.className="station";
    d.innerHTML="<strong>"+st.name+"</strong><p class='muted'>"+st.address+"</p>"+
      "<p>距离 "+st.distance_km+" km · 在招 "+st.hiring_count+" 人</p><p>可约时段：</p>";
    st.slots.forEach(slot=>{const b=document.createElement("button");
      b.type="button";b.className="slot";b.textContent=slot;
      b.onclick=()=>{document.querySelectorAll(".slot").forEach(x=>x.classList.remove("sel"));
        b.classList.add("sel");state.selectedStation=st;state.selectedSlot=slot;
        $("bookBtn").disabled=false;$("bookBtn").textContent="确认预约 "+st.name+" · "+slot;};
      d.appendChild(b);});
    list.appendChild(d);});
};
$("bookBtn").onclick=async()=>{
  try{const v=await api("/api/appointments",{method:"POST",body:JSON.stringify({
      session_id:state.session_id,station_id:state.selectedStation.id,slot:state.selectedSlot})});
    state.appointment=v.appointment;saveLocal();renderResult();show("screenResult");
  }catch(e){toast(e.message);}
};
function renderResult(){
  const a=state.appointment;if(!a)return;
  $("resultBody").innerHTML="<p>站点：<strong>"+a.station_name+"</strong></p>"+
    "<p>时段："+a.slot+"</p><p>地址："+a.address+"</p>"+
    "<p class='muted'>预约号 "+a.appointment_id+" · 状态 "+a.status+"</p>";
  $("arrivalNotes").innerHTML=a.arrival_notes.map(n=>"<li>"+n+"</li>").join("");
  $("callMaster").href="tel:"+a.virtual_phone;
  $("callMaster").textContent="拨打站长虚拟号 "+a.virtual_phone;
}
$("navBtn").onclick=()=>toast("导航为占位功能：正式版将打开地图导航到站点地址。");
$("rescheduleBtn").onclick=()=>{
  const box=$("rescheduleBox");box.innerHTML="<p>选择新时段改约：</p>";
  (state.selectedStation?state.selectedStation.slots:["明天 09:00","明天 14:00"]).forEach(slot=>{
    const b=document.createElement("button");b.type="button";b.className="slot";b.textContent=slot;
    b.onclick=async()=>{try{const v=await api(
        "/api/appointments/"+state.appointment.appointment_id+"/reschedule",
        {method:"POST",body:JSON.stringify({slot:slot})});
      state.appointment=v.appointment;saveLocal();renderResult();box.innerHTML="";
      toast("已改约到 "+slot);}catch(e){toast(e.message);}};
    box.appendChild(b);});
};
$("cancelBtn").onclick=async()=>{
  if(!confirm("确定取消预约？"))return;
  try{const v=await api("/api/appointments/"+state.appointment.appointment_id+"/cancel",
      {method:"POST",body:"{}"});
    state.appointment=v.appointment;saveLocal();renderResult();toast("预约已取消");
  }catch(e){toast(e.message);}
};
/* 个人信息自助 */
function openProfile(){
  const box=$("profileFields");box.innerHTML="";
  Object.keys(LABELS).forEach(k=>{
    const d=document.createElement("div");d.className="field";
    d.innerHTML="<label>"+LABELS[k]+"</label>";
    const inp=document.createElement("input");inp.id="pf-"+k;
    inp.value=state.collected[k]||"";d.appendChild(inp);box.appendChild(d);});
  show("screenProfile");
}
$("toProfileBtn").onclick=openProfile;$("resultProfileBtn").onclick=openProfile;
$("backBtn").onclick=()=>show(state.appointment?"screenResult":"screenChat");
$("saveProfileBtn").onclick=async()=>{
  const fields={};Object.keys(LABELS).forEach(k=>{const v=$("pf-"+k).value.trim();
    if(v)fields[k]=v;});
  try{const v=await api("/api/session/"+state.session_id+"/profile",
      {method:"PATCH",body:JSON.stringify({fields:fields})});
    Object.assign(state,v);saveLocal();toast("信息已更正");renderProgress();
  }catch(e){toast(e.message);}
};
$("downloadBtn").onclick=async()=>{
  try{const r=await fetch("/api/session/"+state.session_id+"/export");
    const blob=await r.blob();const a=document.createElement("a");
    a.href=URL.createObjectURL(blob);a.download="my-rider-info.json";a.click();
    URL.revokeObjectURL(a.href);}catch(e){toast("下载失败");}
};
$("withdrawBtn").onclick=async()=>{
  if(!confirm("撤回授权将删除您的报名信息，确定？"))return;
  try{await api("/api/session/"+state.session_id,{method:"DELETE"});}catch(e){}
  localStorage.removeItem(LS_KEY);
  state={session_id:null,collected:{},progress:{done:0,total:7},next_question:null,
         appointment:null,source_channel:sourceChannel};
  $("bubbles").innerHTML="";show("screenConsent");toast("已撤回授权，本地与会话信息已删除");
};
/* 断网重连与会话恢复 */
function netStatus(){$("netLine").textContent=navigator.onLine?"":"当前离线：进度已保存在本机，联网后自动续上。";}
window.addEventListener("offline",()=>{netStatus();toast("网络已断开，进度已保存");});
window.addEventListener("online",async()=>{netStatus();toast("网络已恢复");
  if(state.session_id){try{const v=await api("/api/session/"+state.session_id);
    Object.assign(state,v);saveLocal();renderProgress();}catch(e){}}});
netStatus();
(async function restore(){
  const saved=loadLocal();
  if(saved&&saved.session_id){
    Object.assign(state,saved);
    try{const v=await api("/api/session/"+state.session_id);
      Object.assign(state,v);saveLocal();
      if(state.appointment){renderResult();show("screenResult");}
      else{show("screenChat");bubble("欢迎回来，已恢复上次报名进度。","ai");renderQuestion();}
      toast("已恢复上次会话进度");
    }catch(e){localStorage.removeItem(LS_KEY);show("screenConsent");}
  }
})();
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # 静默日志，便于测试输出干净
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:
            return {}

    def _session(self, sid):
        with LOCK:
            return SESSIONS.get(sid)

    # ---- GET ----
    def do_GET(self):
        u = urlparse(self.path)
        path, qs = u.path, parse_qs(u.query)
        if path in ("/", "/index.html"):
            return self._send(200, HTML, "text/html; charset=utf-8")
        if path == "/api/health":
            return self._send(200, {"ok": True, "service": "rider-h5-1807",
                                    "consent_version": CONSENT_VERSION})
        if path == "/api/stations":
            region = (qs.get("region") or [""])[0]
            sts = [s for s in STATIONS if not region or s["region"] == region] or STATIONS
            return self._send(200, {"stations": sorted(sts, key=lambda s: s["distance_km"])})
        m = re.fullmatch(r"/api/session/([\w-]+)", path)
        if m:
            s = self._session(m.group(1))
            return self._send(200, session_view(s)) if s else self._send(404, {"error": "会话不存在或已删除"})
        m = re.fullmatch(r"/api/session/([\w-]+)/export", path)
        if m:
            s = self._session(m.group(1))
            if not s:
                return self._send(404, {"error": "会话不存在或已删除"})
            payload = {"session_id": s["session_id"], "source_channel": s["source_channel"],
                       "consent_version": s["consent_version"], "consented_at": s["consented_at"],
                       "collected": s["collected"], "exported_at": now_iso()}
            return self._send(200, payload, extra={
                "Content-Disposition": 'attachment; filename="my-rider-info.json"'})
        return self._send(404, {"error": "not found"})

    # ---- POST ----
    def do_POST(self):
        path = urlparse(self.path).path
        data = self._body()
        if path in ("/api/consent", "/api/session"):
            if data.get("agreed") is not True:
                return self._send(400, {"error": "未勾选同意，无法开始报名"})
            version = data.get("consent_version") or CONSENT_VERSION
            agreed_at = data.get("agreed_at") or now_iso()
            s = create_session(data.get("source_channel"), version, agreed_at)
            view = session_view(s)
            view["message"] = "同意已记录"
            return self._send(201, view)
        m = re.fullmatch(r"/api/session/([\w-]+)/answer", path)
        if m:
            s = self._session(m.group(1))
            if not s:
                return self._send(404, {"error": "会话不存在或已删除"})
            nxt = session_view(s)["next_question"]
            if nxt is None:
                return self._send(400, {"error": "7 项信息已收集完成"})
            key = data.get("field") or nxt["key"]
            if key != nxt["key"]:
                return self._send(400, {"error": f"当前应回答：{nxt['label']}"})
            value, err = validate_value(key, data.get("value"))
            if err:
                return self._send(400, {"error": err})
            with LOCK:
                s["collected"][key] = value
            return self._send(200, session_view(s))
        if path == "/api/policy/ask":
            q = str(data.get("question") or "").strip()
            if not q:
                return self._send(400, {"error": "问题不能为空"})
            for keys, answer, source in POLICIES:
                if any(k in q for k in keys):
                    return self._send(200, {"question": q, "answer": answer,
                                            "source": source, "disclaimer": POLICY_DISCLAIMER})
            return self._send(200, {"question": q,
                                    "answer": "这个问题我暂时答不准，建议转人工确认，避免误导您。",
                                    "source": "AI 兜底说明（mock）",
                                    "disclaimer": POLICY_DISCLAIMER})
        if path == "/api/appointments":
            s = self._session(data.get("session_id") or "")
            if not s:
                return self._send(404, {"error": "会话不存在，请先完成同意与报名"})
            st = next((x for x in STATIONS if x["id"] == data.get("station_id")), None)
            if not st:
                return self._send(400, {"error": "站点不存在"})
            slot = data.get("slot")
            if slot not in st["slots"]:
                return self._send(400, {"error": "时段不可约，请选择可约时段"})
            aid = "apt-" + uuid.uuid4().hex[:10]
            appt = {"appointment_id": aid, "session_id": s["session_id"],
                    "station_id": st["id"], "station_name": st["name"],
                    "address": st["address"], "slot": slot, "status": "booked",
                    "virtual_phone": st["virtual_phone"],
                    "navigation_placeholder": f"导航占位：{st['address']}",
                    "arrival_notes": ARRIVAL_NOTES, "created_at": now_iso()}
            with LOCK:
                APPOINTMENTS[aid] = appt
            return self._send(201, {"appointment": appt})
        m = re.fullmatch(r"/api/appointments/([\w-]+)/(reschedule|cancel)", path)
        if m:
            with LOCK:
                appt = APPOINTMENTS.get(m.group(1))
            if not appt:
                return self._send(404, {"error": "预约不存在"})
            if appt["status"] == "cancelled":
                return self._send(400, {"error": "预约已取消，无法操作"})
            if m.group(2) == "cancel":
                appt["status"] = "cancelled"
            else:
                st = next(x for x in STATIONS if x["id"] == appt["station_id"])
                if data.get("slot") not in st["slots"]:
                    return self._send(400, {"error": "新时段不可约"})
                appt["slot"] = data["slot"]
                appt["status"] = "rescheduled"
            return self._send(200, {"appointment": appt})
        if path == "/api/human":
            return self._send(201, {"ticket_id": "human-" + uuid.uuid4().hex[:8],
                                    "phone": HUMAN_PHONE,
                                    "message": "已转人工，人工将尽快联系您（mock）。"})
        return self._send(404, {"error": "not found"})

    # ---- PATCH / PUT：更正信息 ----
    def _patch(self):
        m = re.fullmatch(r"/api/session/([\w-]+)/profile", urlparse(self.path).path)
        if not m:
            return self._send(404, {"error": "not found"})
        s = self._session(m.group(1))
        if not s:
            return self._send(404, {"error": "会话不存在或已删除"})
        fields = (self._body() or {}).get("fields") or {}
        for k, v in fields.items():
            if k not in FIELD_KEYS:
                return self._send(400, {"error": f"未知字段 {k}"})
            value, err = validate_value(k, v)
            if err:
                return self._send(400, {"error": f"{k}: {err}"})
            with LOCK:
                s["collected"][k] = value
        return self._send(200, session_view(s))

    do_PATCH = _patch
    do_PUT = _patch

    # ---- DELETE：撤回授权并删除 ----
    def do_DELETE(self):
        m = re.fullmatch(r"/api/session/([\w-]+)", urlparse(self.path).path)
        if not m:
            return self._send(404, {"error": "not found"})
        with LOCK:
            gone = SESSIONS.pop(m.group(1), None)
            for aid in [a for a, v in APPOINTMENTS.items() if v["session_id"] == m.group(1)]:
                APPOINTMENTS.pop(aid, None)
        if not gone:
            return self._send(404, {"error": "会话不存在或已删除"})
        return self._send(200, {"deleted": True, "message": "已撤回授权并删除报名信息"})


def make_server(port=1807, host="127.0.0.1"):
    return ThreadingHTTPServer((host, port), Handler)


def main():
    port = int(os.environ.get("PORT", "1807"))
    server = make_server(port, host="0.0.0.0")
    print(f"骑手报名 H5 (mock) 已启动: http://127.0.0.1:{port}/?source_channel=demo")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
