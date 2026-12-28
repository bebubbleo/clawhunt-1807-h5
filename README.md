# 骑手招聘平台 2/5：求职者端 H5（ClawHunt 1807 竞标 demo）

Python 标准库 `http.server` 单文件实现 H5 页面 + mock 接口，内联 CSS/JS，
无第三方依赖。全部数据为 mock，会话存内存，重启清空。

## 一条命令启动

```bash
python3 app.py
# 打开 http://127.0.0.1:1807/?source_channel=poster-qr
```

端口可用环境变量覆盖：`PORT=8080 python3 app.py`。

Docker（可选）：

```bash
docker compose up --build
# 打开 http://127.0.0.1:1807/?source_channel=poster-qr
```

## 可走完的全流程

渠道入口（URL 参数 `source_channel`）→ 告知同意（不勾选无法开始，
不同意可电话咨询）→ AI 对话 7 项报名（称呼、出生年月、意向区域、岗位意向、
车辆、到岗时间、配送经验；气泡 + 快捷选项 + 进度 x/7 + 已收集字段 +
语音输入 Web Speech API + 转人工）→ 政策问答卡（出处标签 + 免责声明）
→ 站点推荐卡（距离 / 在招人数 / 可约时段）→ 选时段预约 → 结果页
（导航占位、改约 / 取消、到站须知、站长虚拟号拨打）→ 我的信息
（查看 / 更正、下载 JSON 副本、撤回授权并删除、联系人工）。

每一屏顶部固定 AI 身份标识「本服务由 AI 提供 · 可随时转人工」。

## 适配与恢复

- 移动端优先：容器 `max-width:28rem`、全宽自适应，375/390/414 宽度下
  使用同一流式布局；字号与间距用 `rem`，字体放大 150% 时随根字号缩放、
  弹性换行不溢出。
- 会话恢复：进度与会话保存在 `localStorage`，刷新后向
  `GET /api/session/{id}` 续上；`online`/`offline` 事件提示断网与重连，
  重连后自动重新拉取会话。

## 测试

```bash
python3 -m unittest test_app -v
```

12 个用例：页面关键元素、同意门槛与版本/时间/渠道记录、7 项状态机与
校验、政策卡、站点筛选、预约/改约/取消、信息查看/更正/导出/删除、
转人工，以及渠道入口→预约结果的全流程 E2E（用 unittest 调接口模拟，
未使用 Playwright）。

## 文件

| 文件 | 说明 |
|---|---|
| `app.py` | H5 页面（内联 CSS/JS）+ mock 接口，单文件 |
| `test_app.py` | unittest 全套测试 |
| `openapi.yaml` | OpenAPI 3.0 接口说明 |
| `Dockerfile` / `docker-compose.yml` | 容器启动 |
| `VERIFICATION.md` | 真实运行与验证记录 |
