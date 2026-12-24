# AGENTS.md

给 AI 编码助手的开工说明。**改代码前先读完这一页**，它只写「不知道就会写错或搞坏数据」的事，其余看文档索引。

## 这是什么

网吧 / 电竞馆的开黑记账系统：记录每局游戏、玩家押金流水、店员分红与对账。
一套程序服务多个商家，**每家数据互相隔离**，店内多个店员共用本店数据。已经在真实门店跑生产数据。

## 红线（违反任何一条都要停下来问人）

1. **不碰生产库**。需要看数据只能 `sqlite3 .backup` 出只读快照，再在副本上分析。任何 `UPDATE/DELETE/INSERT` 打到线上都不允许。
2. **发布和回滚必须用户点头**。`deploy/` 下有 `push.ps1`、`rollback.sh`，能力清楚但不要自己执行；命令细节见 `deploy/部署说明.md`。
3. **迁移必须先确认是不是破坏性的**。v8 那次取消班次时清空过场次与班次历史（后来靠备份恢复）。新增迁移前先读 `migrations.py` 里对应函数，确认删了什么。
4. **不改 `audit_logs`**，不改历史分红结算记录，不手工改 `players.deposit_cents`（余额必须由流水推导）。
5. `.env`、SSH 私钥、任何账号密码与密钥，不进仓库、不进日志、不写进文档。
6. 不删 `.codebuddy/`。

## 开发与上线边界

- 所有代码修改和测试只在本机 `lol-ledger` 工作区进行。
- 未经用户明确说「上线 / 发布 / 同步服务器」，不得执行任何 `deploy/` 脚本，不得上传或替换服务器代码、`frontend/dist`。
- 服务器只允许只读排查；需要写服务器时必须先得到用户明确同意。

## 技术栈与目录

- 后端：FastAPI + SQLAlchemy 2.0 + SQLite（WAL），schema 版本化迁移，当前 **v38**
- 前端：Vue 3 + TypeScript + Element Plus + Pinia + Vite
- 目录：`backend/app`（`api/` 路由、`services/` 业务、`migrations.py` 建表与迁移）、`backend/tests`、`frontend/src`（`views/` 页面、`api/` 请求与类型）、`jiguang/`（极光电竞频道官网，纯静态单文件）、`deploy/`、`docs/`
- 官网：`jiguang/index.html`（根路径）与 `jiguang/events.html`（`/events` 赛事页，配图 `jiguang/event-poster.jpg`），均为自包含静态页，服务 `jg.mwdec25.cn`；玩家自助查询在同域名 `/p`（旧根路径 `/?t=` 专属链接由 nginx 302 兼容）。本地 `npm run dev` 时 vite 中间件镜像该布局

## 本地开发

```bash
# 后端（首次需 python -m venv .venv 并安装 backend/requirements.txt）
cd backend && DB_PATH=data/dev.db python -m app.cli init-db
DB_PATH=data/dev.db python -m uvicorn app.main:app --reload --port 8010

# 前端（代理默认指向 127.0.0.1:8010，见 frontend/vite.config.ts）
cd frontend && npm run dev

# 用生产数据副本开发（不碰线上）
powershell -File deploy/dev-from-backup.ps1              # 只准备数据
powershell -File deploy/dev-from-backup.ps1 -Run         # 直接起后端
```

提交前必须全绿：

```bash
cd backend && python -m pytest -q          # 后端全部用例
cd frontend && npm run typecheck && npm run build
```

**改完需求、本地测试全绿后，不要把服务停掉**：保持后端（8010）和前端 `npm run dev` 运行，交给用户手动点开页面验证。用户确认没问题之前，服务一直开着；**当用户确认「提交上线 / 推送上线」时，顺便先关掉本机运行中的前后端开发服务再提交部署**。
启动前先把遗留的旧后端和多余 vite 进程清掉（否则新接口会报假 404、端口被占）。

## 业务口径（最容易写错的地方）

| 概念 | 口径 |
| --- | --- |
| 金额 | 一律**整数分**，字段名带 `_cents`，展示时再除 100 |
| 茶水 | `sessions.tea_fee_cents` 是**本局默认每人茶水**；若玩家设了专属茶水（`players.custom_tea_cents`，仅管理员可设/清空，支持 0 元），优先于本局默认并固定按该金额扣费（`session_players.tea_fee_cents` 落实扣额）；免茶水名单仍最优先排除。一局茶水总额与操作人汇总按 `session_players.tea_fee_cents` 求和 |
| 分红 | 两种模式：`percent`（茶水总额 × 比例）/ `fixed`（局数 × 每局金额），全店默认存在 `merchant_settings`；`percent` 模式下 `users.dividend_rate_percent`（可空 0~100）支持按账号覆盖（`NULL` 跟随全店默认）。看板汇总按个人比例实时算，店员只看自己的汇总与比例、看不到他人数据及全店默认比例/设置；v31 起超管可在平台管理为专用账号开启 `users.hide_in_dashboard`（迁移时自动为 `gongzi`/「发工资」开启），开启后仅在看板「时段操作人汇总」及发工资汇总中隐藏并排除统计，段位维护/今日实时/账本流水不变 |
| 差额 | 收押金 − 退押金，按 `operator_id` 汇总；**正数=店员应交，负数=店长应补**，划转与发工资/撤销工资产生的押金流水不计入（看板时段汇总与顶部今日实时统一排除，账本原始流水保留） |
| 时间归属 | 场次按 `played_at`，押金与分红按 `created_at`；统一东八区，字符串字典序即时序 |
| 赠金 | `players.bonus_cents`，只能被 `normal_deduct` 扣茶水消耗，先扣赠金再扣现金；不能退款、不能划押。误加的赠金可由管理员或店员撤销（reason `bonus_void`，写一条反向流水只回退赠金、不动现金），仅限**未被茶水消耗且未撤销过**的 `add_bonus` 流水；已被茶水消耗撤不掉时，**仅门店管理员**可对玩家一键删除全部剩余赠金（`POST /players/{id}/bonus/delete`，同样写 `bonus_void`，只清赠金、不动现金） |
| 充值活动 | `recharge_campaigns` 按商家配置多档，加押金自动取满足金额的最高档送一次；Excel 导入不触发 |
| 余额 | 现金 `players.deposit_cents` = 现金流水净额 = 末条 `deposit_after_cents`；赠金 `players.bonus_cents` = 赠金流水净额 = 末条 `bonus_after_cents`；界面总余额 = 两者相加 |
| 分红幂等 | **每一局只结算一次**：结算时把区间内未认领的场次逐局写进 `dividend_settlement_sessions`（未冲销行里 `session_id` 唯一，DB 级防重复发钱）；区间重叠不再整段清零。历史记录只存到日期，比较前统一用 `timeutil.bound_start_text` / `bound_end_text` 归一化 |
| 撤回一局 | v16 改为红冲退费 + 软撤回。「场次记录」每行未发薪的局可「撤回」（**开这局的本人或门店管理员**，可填可选备注）：给 `sessions` 写 `voided_at`/`voided_by`/`void_note`（所有统计、看板汇总与发工资不再计入，场次记录里置灰留痕），并为每位参与者写一条正向 `session_void` 冲正流水把原扣现金/赠金原路退回、局数 −1；**不删历史流水、不计入收/退押金、不影响操作人差额**，之后有新流水也能撤回。护栏：未重复撤回、未落在操作人未撤销发薪区间（`salary_payments`）、参与玩家均未删除。误撤回时**仅门店管理员**可在「场次记录」对已撤回行点「恢复」（`POST /sessions/{id}/restore`，同护栏）：清撤回标记、重扣茶水并更新 `session_players.ledger_id`、局数 +1，保留原操作人与时间 |
| 发工资 | v15/v23/v33/v34/v35。店长在汇总页按区间一键给每人发工资：金额=本人 `dividend_cents`（服务端重算，与生成工资汇总一致），按店员持久记忆发薪方式（`users.salary_pay_method`）：v35 起**默认改回 `deposit` 加押金到绑定工资账户**（`users.salary_player_id`，`apply_campaign=False` 不触发充值活动赠金；未绑定押金账户的账号自动回调为 `deposit`）；也可随时切换为 `wechat` 微信转账（纯记账留痕、不要求绑定玩家、不改动押金与账本押金流水，同样写入 `salary_payments` 防重发、推进续接锚点与锁定对应场次撤回）。`salary_payments` 每人每「工资日」（区间开始日）只一条未冲销记录（DB 唯一索引防重复发），可整批撤销（押金行退押金、微信行仅作废记录并同步检查频道收入）；频道收入公式保持 `茶水总额 − 全员分红总额` 不变。v23 起看板发薪操作组与 `/salary/preview`、`next-window`、`bind`、`pay`、`quick-link` 需管理员开启 `users.can_pay_salary`；v34/v35 提供微信免登「快捷发薪链接」（`/quick-salary?t=...`，后端以 `X-Salary-Token` 鉴权并存 `users.salary_quick_token` 唯一列，支持在快捷页直接搜索本门店玩家并切换/绑定到账账户 `GET /quick/players` & `POST /quick/bind`，随时重置作废）；新版工资单仅在「💰 工资明细」中展示**微信转账方式**的店员，若没有则不显示工资明细与工资合计；【账本 → 发薪记录】与【频道收支】仍对所有门店管理员开放 |
| 频道收支 | v22，仅门店管理员可见可用（`/channel-finance`）。频道当前总余额 = `期初结余(channel_finance_configs) + 历史有效收入 - 历史有效支出`（不回填上线前历史发工资）。看板发工资时按工资日去重同步写入/更新频道收入（金额 = 区间 `茶水总额 − 全员分红总额`）；该日工资全部撤销时自动同步作废。手动支持记支出与其他收入、编辑原因/经手人/日期与补删凭证（最多 5 张，文件存 `data/channel_vouchers/` 走鉴权读取）、软作废留痕（金额与收支方向锁死，手动记录作废不可恢复）。发薪自动行不可编辑/传凭证，但**开启 `can_pay_salary` 的管理员**可在频道收支页独立作废（不动员工工资与押金；同日后续补发工资会正常新建有效收入）或恢复（`POST /channel-finance/entries/{id}/restore`，护栏：该工资日仍有未撤销发薪记录且无另一条有效发薪自动收入） |
| 玩家端与玩家墙 | v24，按门店开关（`merchant_settings.player_portal_enabled`，默认关闭，仅管理员可在设置开启）。独立玩家端路由 `/p/login`、`/p`（独立域名 `https://jg.mwdec25.cn/p` 直达，该域名根路径是频道官网）与独立 `typ=player` JWT（与店员/超管令牌互斥）。店员/管理员可在玩家库一键生成并复制玩家专属查询链接或「游戏 ID + 6位查询码（`portal_code`）」，管理员可重置使旧链接与旧登录态立即失效。未登录不可访问账单或玩家墙；「我的账单」仅查本人余额与流水并隐藏内部备注/黑名单/专属茶水；「玩家墙」展示本店未删除非黑名单玩家，按评论数由深到浅渐变，支持匿名/实名评论、单层楼中楼回复、点赞与自删（每分钟限 3 条）；门店管理员可在「小工具 → 玩家墙」（`/tools/player-wall`）查看匿名评论真实发评人并删除违规评论 |
| 频道签到活动 | v25/v26，按门店开关（`checkin_configs.enabled`，默认关闭，仅管理员可在「小工具 → 频道签到」开启并设发奖账号与档位，默认 10 天送 ¥28 / 20 天再送 ¥38）。v26 改为玩家报名打标制：店员或管理员在玩家库给玩家打上「参与签到」标记（`players.checkin_enrolled` + `checkin_enrolled_on`），**仅已报名且无专属茶水、不在免茶水名单的玩家从报名当天（含）起算**（专属茶水与免茶水玩家禁止报名，设专属茶水自动退签，进度榜/开局/玩家端均排除）；自然日（00:00~23:59）正常参与 ≥1 局未撤回且实扣茶水 > 0 的场次（按 `played_at`）即算当日打卡；领满 20 天后次日自动开启新一轮，断签重新累计。开局/恢复同事务达标时自动用指定发奖账号加现金押金（`apply_campaign=False`，且排除出看板汇总与今日实时差额）并同步记一笔频道支出；`checkin_rewards` 按 `(merchant_id, player_id, cycle_start_date, milestone_days)` 建唯一索引防重复发奖；签到页提供按日「达标发奖群播报」一键复制；玩家端对已报名玩家展示进度条、未报名普通玩家展示紧凑报名引导卡片 |
| 记账清包模式 | v27/v29/v30/v32，按门店开关（`settle_mode_enabled`，默认关闭）与单局固定输赢本金（`settle_stake_cents`，默认 3000 分=¥30，均仅管理员在「设置」可改），与普通开局并存。开启后玩家库上方显示全店共享的多房工作台（`workbench_tables`，每房最多 10 人，增删房内玩家不影响 `players` 表）。常规模式为**满 10 人对称零和+茶水一次性结算（支持混打发包玩家）**（`/sessions/settle/preview` & `/sessions/settle`，传 `winner_ids`、`loser_ids`、可选 `tea_only_ids`）：总人数必须严格等于 10 人且胜方与败方人数相等（1V1~5V5，发包 0/2/4/6/8 人）；工作台房间需凑满 10 人才能选胜方并按偶数记账人数清包，战绩图卡片默认隐藏删人按钮（仅 AI 误识别超 10 项时出现）防止漏人，房间与战绩图均支持标为「发包·只扣茶水」（`session_players.side=''`、`settle_cents=0`，同一局里按规则扣茶水、`games_played + 1`、算分红与签到，不产生 `±本金` 流水）。免茶水名单玩家保留参与对局（`tea_fee_cents=0`、拿全额 `±本金`、`games_played + 1`，不触发签到）；专属茶水按专属价；茶水先扣赠金再扣现金（`normal_deduct`），输赢 `±本金` 只动现金押金（`settle_win` / `settle_loss`，`bonus_amount_cents=0`，不计入操作人现金差额）。v32 起工作台右上角与战绩图弹窗新增**个人级「仅清包（不扣茶水）」开关**（`skip_tea=True`，记忆在浏览器本地）：用于已通过「开一局」扣过茶水的场景，不限制凑满 10 人（支持 1V1~5V5 任意相等偶数人数，不可设发包），全员 0 茶水（含专属茶水）、不动赠金、局数 +0，**不计入看板茶水/局数/分红、工资统计与签到打卡**，且不受发薪窗口撤回锁定。允许清包后负余额，预览提示欠费与 120 秒内相同胜方/败方/发包阵容重复清包预警；撤回与恢复同步红冲/重演茶水（`skip_tea=True` 无茶水流水）与 `±本金` 流水（`settle_void_in` / `settle_void_out`）。支持战绩图 AI 识别一键清包（`/ai/recognize-match`，兼容败方在上及 `...` 截断 ID 前缀匹配），确认清包后前端自动压缩为 WebP 并留存战绩图到 `data/session_images/`（`sessions.match_image_path`，不打进每日备份，保留 30 天由 `backup.sh` 清理，不支持手动补传/替换；后台场次记录与玩家端「我的账单」本人参与局可查，过期后流水保留、提示已清理） |

对账不通过（`/api/v1/reconcile`）说明有人绕过接口改过余额，找管理员，不要自行修数据。

## 数据与迁移

- 表结构以 `backend/app/migrations.py` 为准，模型只是映射；`SCHEMA_VERSION` 每次加表 / 加列都要 +1。
- 每个 `_upgrade_vN_to_vM` 的结构：`_backup(conn, db_path, "pre-vM")` → `PRAGMA foreign_keys=OFF` → `BEGIN IMMEDIATE` → 改表 → `PRAGMA user_version = M` → `_assert_foreign_keys` → `COMMIT`。
- 迁移必须幂等（`IF NOT EXISTS`、判重后再插），测试里的 `_ddl_for(version)` 要同步加「旧版本跳过新表」的分支。
- 事务边界由 `deps.get_write_db` 控制，服务层用 `session.flush()`，不要自己 `commit()`。

## 已知坑（踩过一次就别再踩）

- **备份不能用 `cp`**：WAL 模式下直接复制会得到不一致副本，必须 `sqlite3 db ".backup out.db"`。
- **`deploy/*.sh` 必须 755**：权限掉了 systemd 报 `status=203/EXEC`，备份会静默失败。
- **PowerShell 脚本存 UTF-8 with BOM**：PS 5.1 按 GBK 读会报语法错。
- **前端 `el-date-picker` 用 `value-format="YYYY-MM-DDTHH:mm:ss"`**（汇总/报表/分红结算都精确到秒），后端 `timeutil.moment_bounds` 同时吃纯日期、分钟和秒。
- **区间右边界一律走 `timeutil.parse_end_moment`/`bound_end_text`**：纯日期补 `23:59:59`、分钟补 `:59`、秒原样。自己 `parse_moment(date_to)` 会把分钟边界变成 `23:59:00`，那一分钟的场次两头都不在任何区间里。秒精度下相邻区间要从「上一段结束 +1 秒」起，否则同一秒的场次被两段都算。
- 单机 1.6G 内存，别起多余进程；uvicorn 单 worker 足够。

## 历史包袱（不要试图「修好」，先问）

- **v8 取消了开班/交班**，`sessions.batch_id` 已删除，场次与班次的归属**永久丢失**；`batches` 表残留 6 条孤儿数据，新代码完全不读它。
- **v9 的查战绩模块已于 2026-12-23 拆出至 `cc.mwdec25.cn` 并移除全部代码/路由/接口**；数据库里的 5 张 `zj_*` 历史表与 `migrations.py` 的 v9 建表链按保守原则暂保留不动。
- v14 之前那两条历史分红结算（`11-01~11-05` 极光电竞、`11-01~11-06` 面包人）曾把同区间的人整段跳过；v14 迁移已把它们按场次回填成认领记录，之后补录进同区间的局回到待结算。**不要**再手工改这两行或删认领记录。
- `services/batches.py` 已随死代码清理删除；`services/custody.py` 只剩 `is_holder()`，仍在用（停用账号时拦截当前保管人），不是死代码。

## 小工具约定

`frontend/src/views/ToolsView.vue` 是工具入口，加新工具 = 加一张卡片 + 一个 `/tools/xxx` 路由 + 一个 `services/xxx.py`。
已有：排队登记（`/tools/queue`）、常用名单（`/tools/name-lists`）、报名名单（`/tools/roster`）、玩家墙（`/tools/player-wall`）、频道签到（`/tools/checkin`）。

## 文档索引

| 文件 | 什么时候看 |
| --- | --- |
| `README.md` | 项目全貌、功能清单 |
| `docs/规则.md` | 改业务逻辑前，金额与统计口径 |
| `docs/API.md` | 加接口、改参数 |
| `deploy/部署说明.md` | 部署、备份、回滚、恢复（含所有连接信息） |
| `docs/店员操作手册.md` | 需求里的「店员怎么用」 |

## 改完记得

- 加表 / 加页面 / 加小工具时，同步更新本文件的「技术栈与目录」「小工具约定」对应段落。
- 动了业务口径，同步 `docs/规则.md` 与相关测试；口径只写在代码里等于没写。
- 不写「临时脚本」留在仓库：分析用的脚本用完就删。
- **Git 提交与推送备注一律用中文**：采用「英文类型前缀 + 中文描述」格式（如 `feat: 新增报名名单小工具，支持自定义列（v19）`、`fix: 顶部打卡改按实际操作人统计`、`docs: 约定 Git 提交备注使用中文`）；多行提交正文、Tag 注释与 PR 说明同样使用中文。
