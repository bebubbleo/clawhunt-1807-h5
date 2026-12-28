# VERIFICATION — 真实运行结果（2026-12-28）

环境：Python 3.12.3。本机无 Docker（`docker: not available in this VM`），
因此 Dockerfile / docker-compose.yml 只做了文件交付，未实际构建验证。

## 1. unittest（一条命令全绿）

命令：`python3 -m unittest test_app -v`

结果：`Ran 12 tests in 2.574s — OK`（12/12 通过）

覆盖：页面关键元素（AI 顶栏、同意五要素、语音 API 与回退、政策/站点/结果/
我的信息、localStorage 与 online/offline、max-width/rem）、健康检查、
未同意返回 400、同意版本号/时间/渠道记录、7 项状态机顺序与格式/选项校验、
政策卡出处与免责声明、站点按区域筛选（距离/在招/时段）、
预约→改约→取消、信息查看/更正/JSON 导出（attachment）/撤回删除后 404、
转人工工单、全流程 E2E（接口模拟，未用 Playwright）。

## 2. 真实启动冒烟（python3 app.py，PORT=1807）

渠道入口 → 同意 → 7 项 → 政策 → 站点 → 预约 → 导出，实际输出：

```
GET /?source_channel=poster-qr -> 200 AI-bar: True
consent 201 {'done': 0, 'total': 7, 'text': '0/7'} 称呼
answer 阿强 200 1/7 completed False
answer 1992-11 200 2/7 completed False
answer 福田区 200 3/7 completed False
answer 众包骑手 200 4/7 completed False
answer 需租车 200 5/7 completed False
answer 3天内 200 6/7 completed False
answer 无经验 200 7/7 completed True
policy 200 《骑手保障说明（mock）》第 1 条 | disclaimer: 以上为 mock 演示信息，不构成录用或
stations 200 福田中心站 1.6 km hiring 9 ['明天 09:30', '明天 15:00', '后天 11:00']
appointment 201 booked 福田中心站 明天 09:30 400-123-4503
export 200 {'name': '阿强', 'birth_year_month': '1992-11', 'region': '福田区',
            'position': '众包骑手', 'vehicle': '需租车',
            'available_time': '3天内', 'experience': '无经验'}
health after smoke: 200
```

## 3. 未做真机验证的项（如实说明）

- 375/390/414 宽度与字体 150%：靠响应式 CSS（max-width 容器、rem、
  flex-wrap、box-sizing）与页面断言保证，未做真机/浏览器截图验证。
- 语音输入：已接 Web Speech API 并有不支持回退提示，未在真实浏览器
  麦克风环境验证识别效果。
- Docker 构建：本机无 Docker，未验证。
