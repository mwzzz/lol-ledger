# AGENTS.md

AI 编码助手的开工规范与红线。**改代码前先读本页**；详尽架构、表结构、接口与业务规则见 [docs/文档索引.md](docs/文档索引.md)（按需阅读，不必全量加载）。

## 项目速览

多商家隔离的电竞馆 / LOL 内战频道开黑记账系统（已在真实门店跑生产数据）。

- 后端：FastAPI + SQLAlchemy 2.0 + SQLite（WAL，读写双引擎），schema 当前 **v46**（本地工作区；线上基线 `e150ab9` / v44）
- 前端：Vue 3 + TypeScript + Element Plus + Pinia + Vite（`lol.mwdec25.cn` 后台 SPA，`jg.mwdec25.cn/p` 玩家端）
- 官网：`jiguang/` 纯静态页（`index.html`、`events.html`、`honors.html` + `horse-icons/`），服务 `jg.mwdec25.cn`
- Python 环境：本地虚拟环境在**仓库根目录 `.venv/`**（Python 3.13），线上 venv 为 Python 3.11（编码注意 3.11 兼容）

## 红线（违反任何一条立即停下来问人）

1. **不碰生产库**。看数据只能 `sqlite3 .backup` 出只读快照在副本分析；禁止对线上执行任何 `INSERT/UPDATE/DELETE`。
2. **发布、回滚与写服务器必须用户明确点头**。未经用户说「上线 / 发布 / 同步服务器」，不得执行任何 `deploy/` 脚本，不得替换服务器代码、`frontend/dist` 或 `jiguang/`。
3. **迁移必先确认是否破坏性**。v8 曾清空场次与班次历史；新增或修改迁移前必读 `migrations.py` 确认影响范围。
4. **不动历史不可变数据**：禁止改 `audit_logs`、历史分红结算记录，禁止手工改 `players.deposit_cents` / `bonus_cents`（余额必须由流水推导）。
5. **敏感信息零泄露**：`.env`、SSH 私钥、账号密码、内部密钥（含 `AI_API_KEY`、`LOL_HELPER_INTERNAL_KEY`）不进仓库、不进日志、不写进文档。
6. **不删 `.codebuddy/`**；不误提交 `vibe_images/`、`.env` 与 `data/`。

## 本地开发与校验

```powershell
# 后端（使用仓库根目录 .venv）
cd backend; $env:DB_PATH='data/dev.db'
..\.venv\Scripts\python.exe -m app.cli init-db
..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8010

# 使用生产只读备份副本调试
powershell -ExecutionPolicy Bypass -File deploy/dev-from-backup.ps1 -Run

# 前端（代理 /api → 127.0.0.1:8010）
cd frontend; npm run dev
```

提交 / 完成改动前必跑（不要虚构未执行的测试结果）：

```powershell
cd backend; ..\.venv\Scripts\python.exe -m pytest -q
cd frontend; npm run typecheck; npm run test; npm run build
```

- **服务常驻规则**：改完需求且本地验证全绿后，**不要停掉** 8010 后端与 5173 前端，交给用户手点验证；**当用户确认「提交上线 / 推送上线」时，先关掉本机运行中的前后端开发服务再提交部署**。
- 启动前先清理遗留旧后端和多余 vite 进程，避免端口冲突或假 404。

## 高危业务不变量（改前必读 [docs/规则.md](docs/规则.md)）

| 概念 | 不可违背的口径 |
| --- | --- |
| 金额 | 一律**整数分**（`_cents`），前后端严禁浮点乘 100 |
| 余额恒等式 | 现金 `deposit_cents` = 现金流水净额；赠金 `bonus_cents` = 赠金流水净额；界面总余额 = 两者之和。`/api/v1/reconcile` 异常时停止自修并报告管理员 |
| 茶水优先级 | 免茶水名单 > 专属茶水（`custom_tea_cents`，含 0 元）> 本局默认（`sessions.tea_fee_cents`）；总额与分红按 `session_players.tea_fee_cents` 求和 |
| 赠金与活动 | 赠金只能被 `normal_deduct` 扣茶水（先赠金后现金），**禁退款/禁划押/禁转押金**；充值活动仅加押金触发（Excel 导入、发薪、签到不触发） |
| 差额口径 | 收押金 − 退押金（正=店员应交，负=店长应补）；**划转、发薪/撤销工资、签到发奖、清包 `±本金` 均不计入** |
| 分红幂等 | 逐局认领写入 `dividend_settlement_sessions`（未冲销行 `session_id` 唯一）；`hide_in_dashboard=1` 账号不进看板汇总与发薪 |
| 撤回与恢复 | 红冲退费 + 软撤回（`voided_at`）；护栏：本人或管理员（恢复仅管理员）、未落入未撤销发薪区间、参与玩家未删 |
| 发工资 | 默认 `deposit`（可切 `wechat`）；每人每工资日一条未冲销记录；工资单明细仅列微信转账人员；发薪操作须 `can_pay_salary`；频道收入 = `茶水总额 − 全员分红总额` |
| 记账清包 | 常规模式必满 10 人且胜负人数相等（可混打 `side=''` 发包）；纯清包 `skip_tea=1` 灵活偶数、0 茶水、不加局数/分红/签到且不受发薪锁定 |
| 签到活动 | 仅**已报名且无专属茶水、不在免茶水名单**的玩家参评；达标同事务加押金并记频道支出 |
| 荣誉榜 | **纳入 `skip_tea=1` 纯清包局**与免茶水玩家，排除发包/普通局/已删/黑名单；公开接口禁透出 `player_id`/押金/备注等敏感字段 |
| 时间归属 | 场次按 `played_at`，押金/分红按 `created_at`；统一东八区，字典序即时序 |

## 工程规范

### 后端（`backend/app/`）

- 分层：`api/` 仅做路由、参数校验与响应；业务逻辑写进 `services/`，**服务层只 `flush()` 不 `commit()`**（事务边界由 `deps.get_write_db` 控制）。
- 多租户隔离：一切业务查询带 `merchant_id`，单条越权统一走 `scope.scoped_get()` 返回 **404**，绝不信任请求体中的 `merchant_id`。
- 鉴权依赖严格区分：`get_current_user`（拒绝 `player`/`zj` token）、`require_admin`、`require_salary_payer`、`require_superadmin`、`get_current_player`。
- 异常统一抛 `AppError` 及其子类（中文 `detail`），不吞异常、不把堆栈返回给前端。
- 文件上传必做**文件头魔数校验** + 大小限制 + `resolve().relative_to(root)` 防穿越；私密附件（凭证/场次图）走鉴权接口读取。

### 前端（`frontend/src/`）

- 金额解析/格式化复用 `utils/money.ts`；时间控件统一 `value-format="YYYY-MM-DDTHH:mm:ss"`。
- 后台请求统一走 `api/http.ts`（拦截器已自动 `ElMessage.error`，支持 `silentError: true`；**不导出 `errorMessage`**）。
- 玩家端请求/状态与后台彻底隔离（`api/playerPortal.ts` + `stores/playerAuth.ts`）。
- 样式使用 `styles/tokens.css` 语义 CSS 变量，适配 `warm` / `light` / `kawaii` / `ghibli` / `dark` 全部 5 套主题，避免硬编码刺眼色。

### 数据库与迁移

- 表结构唯一来源：`backend/app/migrations.py`；每次加表/加列必须递增 `SCHEMA_VERSION`。
- 每个 `_upgrade_vN_to_vM` 固定顺序：`_backup(conn, db_path, "pre-vM")` → `PRAGMA foreign_keys=OFF` → `BEGIN IMMEDIATE` → 幂等 DDL → `PRAGMA user_version = M` → `_assert_foreign_keys` → `COMMIT`。
- 同步更新 `backend/tests/test_migrations.py` 的 `_ddl_for(version)` 旧版本跳过分支并补迁移单测。

## 已知坑与历史包袱

- **本地 `http://localhost:5173/` 是官网**（Vite 中间件镜像 `jg.mwdec25.cn`）；后台请访问 `/login` 或 `/players`。修改 `vite.config.ts` 中间件时保留 `if (url.search) return next()`（否则 `?import` 静态资源会挂）。
- **区间右边界统一走 `timeutil.parse_end_moment` / `bound_end_text`**（纯日期补 `23:59:59`、分钟补 `:59`、秒原样）；相邻区间从「上一段结束 +1 秒」起。
- **备份不能用 `cp`**：WAL 模式必须用 SQLite backup API；`deploy/*.sh` 必须 `755` 且 LF 换行；`.ps1` 须存 **UTF-8 with BOM**。
- **发布优先用 `deploy/push.ps1`**：`deploy/push.sh` 暂未打包 `jiguang/` 且未保护 `AI_*` 配置。
- **单机 2GB/1.6G 内存**：别起多余进程，uvicorn 单 worker 足够。
- **历史包袱（勿擅自清理或「修好」）**：v8 取消班次导致 `batches` 残留 6 条孤儿数据；v9 查战绩已拆至 `cc.mwdec25.cn`，5 张 `zj_*` 表保守保留；v14 两条历史分红认领记录勿改；`merchants.custodian_user_id` 列暂留兼容迁移链（`services/custody.py` 与保管人拦截已于 2026-12-28 移除）。

## 小工具约定

工具入口：`frontend/src/views/ToolsView.vue`。新增小工具 = 卡片配置 + `/tools/xxx` 路由 + `services/xxx.py`（及对应 API）。
已有：排队登记（`/tools/queue`）、常用名单（`/tools/name-lists`）、报名名单（`/tools/roster`）、玩家墙（`/tools/player-wall`）、频道签到（`/tools/checkin`）、荣誉榜（`/tools/honors`）、幸运抽奖（`/tools/lottery`）。

## AI 协作与长期知识维护

- **动手前**：先查 `docs/文档索引.md` 定位相关文档并阅读真实源码；不确定需求/规则时先向用户确认，**不擅自改变核心业务逻辑或删除已有功能**。
- **改动时**：先评估对其他模块、权限、公开接口与前后端一致性（尤其金额/状态/过滤口径）的影响。
- **交付前**：跑实际相关测试并如实汇报；**按受影响范围同步更新 `docs/`**（规则 → `规则.md`；接口 → `API.md`；表结构/版本 → `数据库设计.md`；功能/限制 → `功能清单.md`；架构/目录/依赖 → `技术架构.md`、`项目总览.md`；里程碑与坑 → `开发记录.md`；风险/未完成项 → `待办事项.md`；部署 → `deploy/部署说明.md`）。
- **发现文档与代码不符时**：以实际代码与已确认需求为准及时修正，绝不把失效历史文档当成当前事实。
- **结束独立任务时**：简要汇报完成内容、改动文件、关键方案、实际测试结果、已更新文档、未完成项与下一步建议；临时分析脚本用完即删。

## Git 约定

- **提交与推送备注一律用中文**：「英文类型前缀 + 中文描述」（`feat:`、`fix:`、`docs:`、`refactor:`、`chore:`），多行正文、Tag 注释与 PR 标题/说明同样使用中文。
- 不擅自提交或推送；暂存前核对 `git status`，排除 `.env`、`.codebuddy/`、`vibe_images/` 与 `data/`。
