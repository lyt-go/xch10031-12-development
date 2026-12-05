# 林火防控指挥调度系统

瞭望员、巡护队员和指挥长共同管理森林火险监测预警和扑救调度，记录火情信息和队伍部署，核验火险等级后发布禁火令并启动扑救响应。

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
| 瞭望塔登记 | `watchtower_reg` | 塔台档案 | 塔台编号、所在林区、经纬坐标 |
| 火险等级 | `fire_risk` | 等级评估 | 评估区域、气象因素、植被干燥度 |
| 巡护队伍 | `patrol_team` | 队伍档案 | 队伍编号、所属林区、队伍人数 |
| 值守记录 | `duty_watch` | 值班日志 | 值班人员、值守塔台、班次时段 |
| 火情报告 | `fire_report` | 火情档案 | 发现时间、火点位置、火势描述 |
| 扑救调度 | `dispatch_order` | 调度指令 | 关联火情、调度队伍、调度人数 |
| 隔离带开设 | `fireline_build` | 开设记录 | 关联火情、开设位置、隔离带宽度 |
| 装备使用 | `equipment_use` | 装备档案 | 装备名称、装备类型、存放地点 |
| 航空巡护 | `aerial_patrol` | 飞行任务 | 任务编号、巡护区域、飞行路线 |
| 禁火令发布 | `fireban_issue` | 禁火令 | 令号、发布区域、禁止行为 |
| 培训演练 | `training_exercise` | 演练记录 | 演练名称、演练类型、参与单位 |
| 气象站监测 | `weather_station` | 气象数据 | 监测站点、气温、风速 |
| 过火评估 | `burn_area` | 评估档案 | 关联火情、过火面积、林木损失 |
| 灾后恢复 | `rehab_plan` | 恢复方案 | 关联火情、恢复区域、恢复措施 |
| 宣传行动 | `propaganda_camp` | 宣传活动 | 活动主题、宣传方式、覆盖村组 |
| 违规记录 | `violate_record` | 查处档案 | 违规行为、违规地点、违规人员 |
| 志愿者队伍 | `volunteer_team` | 志愿档案 | 队伍名称、负责人、队伍人数 |
| 经费支出 | `fund_expend` | 经费台账 | 支出项目、资金来源、预算金额 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 恢复审批与复评的代理核对

恢复方案审批、过火评估复评都从同一份委托台账（`approval.py`）取授权依据，
不再让两个页面各自解释“谁可以办”。

- **委托台账**：委托编号、委托人／岗位、代理人／工号、小班范围、代签环节、
  生效／失效日期。只有状态为“已生效”且当天在生效区间内、小班范围和
  代签环节都覆盖本次办理的委托才可用；旧委托只能补交凭据，不能批准。
- **本人身份**：代理办理必须提供代理人姓名，姓名、工号与委托登记不一致即拒绝。
- **小班约束**：恢复方案的每个小班分别核对，渡口小班的委托不能审批同方案的
  上游小班。
- **唯一生效结论**：同一复评依据同一审批环节只保留一份已生效代理结论；
  恢复审批按方案＋小班＋环节同样唯一。已生效的结论保留实际代理人，同时保留
  原落款岗位／原落款人。
- **送件号**：送件本身只走一条路径。送件号可作为补交凭据的抓手，也可作为
  结论依据，但一旦已产生生效结论，同一送件号不能再让第二位经办人批准。
- **办理视图**：`GET /api/rehab_plan/approval?entry_id=…` 和
  `GET /api/burn_area/approval?entry_id=…` 返回此刻可办理人、旧委托、送件与
  已生效结论；复评页额外返回恢复审批进展。前端两个工作台页共用“代理办理核对”面板。

动作请求可附带委托上下文：

```json
POST /api/rehab_plan/2/actions
{
  "action": "审批通过",
  "delegate": {
    "agent_name": "林接岗",
    "agent_id": "AG-0432",
    "delegation_code": "WT-2026-1201",
    "tract": "松岭林区-西坡小班",
    "delivery_no": "SJ-2026-1204-01"
  }
}
```

`delivery_no` 可选；`burn_area` 另支持动作 `补交凭据`（必须带送件号，
只有送件人本人可以补交）。
