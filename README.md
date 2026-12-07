# 故障诊断台

本地分类模型根据设备运行参数和历史检修记录判断故障类型，展示判断依据并将低置信度预测交给人工研判。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 设备台账 | `device` | 设备 | 设备编号、设备名称、设备类型 |
| 运行参数 | `parameter` | 参数 | 参数编号、参数名称、当前数值 |
| 诊断模型 | `model` | 模型 | 模型版本、训练日期、准确率值 |
| 诊断预测 | `prediction` | 预测 | 预测编号、设备编号、预测故障 |
| 人工研判 | `review` | 研判 | 研判编号、原预测项、研判意见 |
| 维修记录 | `repair_log` | 维修记录 | 记录编号、故障类型、报修时间 |
| 工具领用 | `tool_issue` | 工具领用 | 领用编号、维修记录编号、工具名称、领用依据 |
| 撤回复核回执 | `withdrawal_receipt` | 撤回复核回执 | 回执编号、原研判结论、原模型判断、签收处置、复核结论 |
| 传感器校准 | `sensor` | 传感器 | 传感器编号、安装位置、校准日期 |
| 趋势分析 | `trend` | 趋势 | 趋势编号、参数编号、变化方向 |
| 振动监测 | `vibration` | 振动 | 监测编号、振动频率、振幅数值 |
| 温度热像 | `thermal` | 温度 | 热像编号、最高温度、异常区域 |
| 润滑油分析 | `lubrication` | 润滑油 | 油样编号、采样日期、粘度数值 |
| 部件关联 | `component` | 部件 | 部件编号、部件名称、适用设备 |
| 训练样本 | `training` | 样本 | 样本编号、故障现象、标注类型 |
| 纠错记录 | `feedback` | 纠错 | 纠错编号、错误预测、正确故障 |
| 停机记录 | `downtime` | 停机 | 停机编号、设备编号、停机时长 |
| 诊断规则 | `rule` | 规则 | 规则编号、规则条件、故障类型 |
| 告警策略 | `alarm` | 告警 | 策略编号、告警级别、通知方式 |
| 检修计划 | `plan` | 计划 | 计划编号、设备编号、计划日期 |
| 可靠性指标 | `mtbf` | 可靠性 | 指标编号、MTBF值、MTTR值 |
| 诊断审计 | `audit` | 审计 | 审计编号、诊断时间、模型版本 |

## 研判撤回 → 维修签收联动（撤回复核）

人工研判的「撤回记录」不再只改状态：撤回误结研判时，后端在同一事务内固化
**已签发研判结论快照**与**模型原始判断及证据快照**，并驱动同一诊断链上的维修签收分流。
前端入口为侧边栏「撤回复核联动」（`/linkage`，`frontend/src/views/LinkageView.vue`），
领域编排集中在 `backend/app/services/linkage.py`，跨模块写入走 `Store.edit_modules` 单事务。

剧情种子（`backend/app/scenario_seed.py`，全新库自动写入，旧库按 id 幂等补齐）：

| 链路 | 模型判断 | 人工签发 | 现场状态 | 演示路径 |
| --- | --- | --- | --- | --- |
| `PRED-20261207-BRG01` | 轴承故障（外圈剥落，0.87，3 项证据） | 电气故障（接线盒绝缘劣化）`REVI-20261207-E01` | 拆机申请 `DISA-...-01` 已受理，电气专用工具 `TOOL-20261207-E01` 已领用，签收未提交 | 分流 B |
| `PRED-20261207-BRG02` | 轴承故障（泵端磨损，0.81） | 电气故障（接触器烧蚀）`REVI-...-E02` | 已受理，无专用工具领用 | 分流 A |
| `PRED-20261207-BRG03` | 轴承故障（保持架磨损，0.92） | 电气故障（电缆击穿），研判已撤回 | 维修 `REPA-...-E03` 撤回前已签收 | 快照留存 |
| `PRED-20261207-BRG04` | 轴承故障（主轴内圈，0.79） | 电气故障（变频器），研判已撤回 | 回执 `RCPT-20261207-0001` 已复核闭环 | 完成态样例 |

分流规则（`GET /api/linkage/repairs/{id}/triage` 返回 `gate`）：

- `NORMAL`：关联研判有效，维修确认直接签收并固化双快照。
- `ALLOW_ORIGINAL_SIGNOFF`（分流 A）：撤回时已在途且无凭撤回结论领用的专用工具，
  原受理仍可签收；`POST /api/linkage/repairs/{id}/signoff` 生成
  `withdrawal_receipt`（状态 `待复核`），维修进入 `复查中`；
  `POST /api/linkage/receipts/{id}/complete` 完成复核后维修转 `已确认`。
- `NEED_REVOKE_COLLECTION`（分流 B1）：存在凭撤回研判领用的结论专用工具
  （如电气专用工具），原签收被拦截；`POST /api/linkage/tool-issues/{id}/revoke`
  撤销领用，领取记录与 `依据快照` 保留可回查。
- `NEED_NEW_REVIEW_ROUND`（分流 B2）：领用已撤销，原签收仍不再受理；
  经 `POST /api/linkage/review-rounds` 发起并确认补一轮研判后，
  新维修关联新研判走通用 `维修确认`，并自动出具闭环的撤回复核回执
  （`kind=NEW_ROUND_AFTER_REVOCATION`，关联原预测证据、原受理当时处置与撤销领用）。
- `WITHDRAWN_REVIEW_NOT_CLAIMABLE`：撤回完成后新登记的维修不能领取原研判。
- 唯一性：同一 `预测编号` 诊断链只允许一份 `已确认` 维修；回执闭环与新维修签收均做冲突拦截。

通用动作入口同样承载联动，便于沿用既有接口与工作台：
`POST /api/review/{id}/actions {"action":"撤回记录"}`、
`POST /api/repair_log/{id}/actions {"action":"维修确认"}`、
`POST /api/tool_issue/{id}/actions {"action":"撤销领用|领取工具"}`、
`POST /api/withdrawal_receipt/{id}/actions {"action":"完成撤回复核"}`。

联动专用接口（`backend/app/routers/linkage.py`，前缀 `/api/linkage`）：

```text
GET  /api/linkage/chains                         联动链路摘要
GET  /api/linkage/chains/{key}                  单链全量核对（预测/研判/维修/领用/回执/事件）
GET  /api/linkage/repairs/{id}/triage            维修签收分流研判
POST /api/linkage/reviews/{id}/withdraw          撤回误结研判并联动
POST /api/linkage/tool-issues                    登记领用并固化依据快照
POST /api/linkage/tool-issues/{id}/claim         确认领取
POST /api/linkage/tool-issues/{id}/revoke        撤销领用（依据保留）
POST /api/linkage/repairs/{id}/signoff          提交原签收（按闸门放行/拦截）
POST /api/linkage/receipts/{id}/complete         完成撤回复核
POST /api/linkage/review-rounds                  发起补一轮研判
```

测试：`cd backend && .venv/bin/python -m pytest tests/ -q`
（`tests/conftest.py` 会把 `WORKBENCH_DB` 指向独立临时库；联动用例见
`tests/test_withdrawal_linkage.py`，覆盖两条分流、快照留存、新认领拦截与唯一性冲突。）

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
