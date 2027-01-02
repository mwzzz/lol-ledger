# 接口说明

统一前缀 `/api/v1`。除 `POST /auth/login`、`GET /auth/merchant-hint` 和 `GET /api/health` 外都要带：

```
Authorization: Bearer <access_token>
```

金额字段一律是**整数分**，字段名以 `_cents` 结尾。错误统一返回 `{"detail": "中文提示"}`（部分冲突场景附加 `code`，如撞名登录 `code: "MERCHANT_REQUIRED"`）：
业务错误 400、未登录/过期 401、越权 403、不存在 404、多商家撞名需补编码 409、登录试错过多 429。

所有业务接口都会自动按**当前账号所属商家**过滤，请求体不需要也不能传 `merchant_id`。
用别家的 id 访问玩家、场次、流水、账号，一律返回 **404**（不暴露数据是否存在）。

商家和门店账号由**开发者账号**（`is_superadmin`）在 `/platform/*` 下管理；开发者账号只能用命令行引导一次：
`create-superadmin --username <账号>`。门店管理员仍然只在 `/users` 里管本店账号。

开发时 `DEBUG=true` 可以在 `/docs` 看到交互式文档（生产关闭）。

## 认证

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/auth/merchant-hint?code=` | 公开接口，供 `/login?m=编码` 展示店名，返回 `{code, name, is_platform}`；不存在或停用返回 404 |
| POST | `/auth/login` | `{username, password, remember?, merchant_code?}` → `{access_token, token_type, expires_in, remember, user}`；不传 `merchant_code` 时若全平台未删除同名账号唯一则直接登录，若多家存在返回 `409`（`code: "MERCHANT_REQUIRED"`，不暴露店名）；传 `merchant_code` 时按 `(merchant_code, username)` 鉴权并独立限流。默认 `remember=false`（12 小时，前端存 `sessionStorage` 关页即退），`remember=true` 签发 30 天可续期令牌（`REMEMBER_TOKEN_TTL_DAYS`，前端存 `localStorage`） |
| POST | `/auth/refresh` | 滑动续期：仅对 `remember=true` 令牌生效，校验账号/商家启用且密码未改后换发全新 30 天令牌与最新 `user` 信息；临时登录调用返回 400 |
| GET | `/auth/me` | 当前用户，含 `merchant_id`、`merchant: {id, name, login_code}`、`is_superadmin`、`can_pay_salary` |
| POST | `/auth/password` | `{old_password, new_password}`，改完旧令牌立即失效 |
| POST | `/auth/logout` | 只写审计日志，前端清本地与会话存储令牌 |

## AI 识别（需登录）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/ai/status` | `{enabled, model}`；未配置 Key 时 enabled=false |
| POST | `/ai/recognize-players` | `multipart/form-data`，字段 `file`；jpg/png/webp/gif，≤5MB，识别开局房间图（最多 10 人） |
| POST | `/ai/recognize-match` | `multipart/form-data`，字段 `file`；jpg/png/webp/gif，≤5MB，识别结算战绩图胜负阵营（兼容败方在上与 `...` 截断前缀匹配） |

返回：

```json
{
  "items": [
    {
      "raw_name": "山中刘德华、",
      "status": "matched",
      "confidence": 0.95,
      "team": 1,
      "matched_player": {
        "id": 12, "game_id": "山中刘德华、", "account": "",
        "deposit_cents": 5000, "is_blacklisted": false
      },
      "candidates": []
    }
  ],
  "count": 9,
  "warnings": ["识别到 9 个玩家，请确认是否完整"],
  "elapsed_ms": 3800
}
```

- `status`：`matched` 匹配（精确或相似度 ≥0.8）/ `ambiguous` 需要人工选候选 / `unmatched` 未匹配
- 只匹配当前商家未删除玩家，不写任何业务数据
- 每用户 10 次/分钟；超时 25 秒；未配置或模型异常时返回 503/504/502，前端降级为手动选人
- 模糊候选阈值 0.72，最多 3 个；相似度 ≥0.8 直接按匹配返回；`名字#tag` 会兼容匹配

## 战绩查询代理（v37，需登录）

调用同机 `lol-helper` 内部接口（需门店开启 `settle_mode_enabled` 且服务端配置 `LOL_HELPER_INTERNAL_URL` / `LOL_HELPER_INTERNAL_KEY`）：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/match-lookup/status` | `{enabled, default_area_id, areas}` |
| POST | `/match-lookup/matches` | `{nickname, area_id?, all_count?, force_refresh?}` 拉取近期对局并标记 `settled`（依据 `sessions.external_game_id`） |
| POST | `/match-lookup/detail` | `{open_id, game_id, area_id?, force_refresh?}` 拉取 10 人胜败名单（含 MVP/SVP/评分），自动匹配本店玩家库并预警是否已清包 |

## 平台（仅开发者账号）

开发者账号（`is_superadmin = 1`）挂在隐藏的「平台管理」系统商家下，只能管商家和账号，不读门店经营数据。
非开发者账号访问这些路径一律 **403**；平台商家本身不可改名/停用（404）。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/platform/merchants` | 所有商家（不含平台商家），带 `user_count`、`player_count` |
| POST | `/platform/merchants` | `{name, login_code?, note?, admin_username?, admin_password?, admin_display_name?}`，可同时建第一个管理员；`login_code` 留空自动生成 `m{id}` |
| PATCH | `/platform/merchants/{id}` | 改 `name` / `login_code` / `note` / `status(active/disabled)`；停用后该店账号立即无法登录 |
| POST | `/platform/merchants/{id}/delete` | `{confirm_name}`，归档删除**已停用**商家（无回收站）：隐藏并释放商家名与 `login_code`，同步归档该店账号并保留历史审计记录 |
| GET | `/platform/merchants/{id}/purge-preview` | 清空前预览：各表将删除的行数、当前在库现金、保留项、风险提示。只读 |
| POST | `/platform/merchants/{id}/purge` | `{confirm_name, note?}`，清空该店玩家/场次/流水/分红结算（旧版班次、交接残留一并清理）；`confirm_name` 必须与商家名完全一致，删除前自动整库备份，写审计 |
| GET | `/platform/merchants/{id}/users` | 指定商家的账号（不含开发者账号） |
| POST | `/platform/merchants/{id}/users` | `{username, password, display_name?, role}`，商家停用时拒绝 |
| PATCH | `/platform/users/{user_id}` | 改显示名 / 角色 / 启停 / 定向权限 `can_edit_ledger_operator`、`can_pay_salary`、`hide_in_dashboard`；最后一个启用的管理员不能降级或停用 |
| POST | `/platform/users/{id}/password` | 重置密码；目标为开发者账号时 404 |

## 账号（仅管理员）

只能看到并操作**本商家**的账号；用户名全平台唯一。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/users` | 本商家账号列表，含个人分红比例 `dividend_rate_percent`（`null` 表示跟随全店默认） |
| POST | `/users` | `{username, password, display_name, role, dividend_rate_percent?}`，自动归属当前商家 |
| PATCH | `/users/{id}` | 改显示名 / 角色 / 启停 / 个人分红比例 `dividend_rate_percent`（传 `null` 恢复跟随默认）；别家账号 404 |
| POST | `/users/{id}/password` | 重置密码；别家账号 404 |
| DELETE | `/users/{id}` | 删除已停用非本人账号（v41；2026-12-28 已移除历史保管人拦截）：动态扫描外键，零引用物理删除（`mode: "deleted"`），有历史引用则软删除写 `deleted_at` 并清空 `salary_quick_token`（`mode: "archived"`），保留历史流水与操作人名称 |

## 玩家

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/players` | `keyword, level(negative/low/warn/safe), sort, blacklisted(true/false), checkin_enrolled(true/false), missing_account(true/false), group_id, page, page_size`（`negative` 按现金押金 < 0 过滤）；返回含 `deposit_sum_cents`（当前筛选全部匹配玩家的现金押金合计） |
| GET | `/players/options` | `keyword, exclude_ids=1,2, limit`，给下拉框用，返回含 `is_blacklisted`、`deposit_cents`、`bonus_cents`、`balance_cents` |
| POST | `/players` | `{game_id, account?, remark?, is_blacklisted?, custom_tea_cents?}`；`custom_tea_cents` 仅管理员可设（≥0 整数分），店员传入返回 403 |
| POST | `/players/import` | `multipart/form-data`，字段 `file`；仅 `.xls/.xlsx`，第一列玩家 id，第二列押金（元，可空）；导入不触发充值活动 |
| GET | `/players/export` | 导出玩家库 `.xlsx`，两列：游戏名、押金(元)；押金只含现金部分，当前商家全部未删除玩家 |
| GET | `/players/{id}` | 详情，含现金押金、赠金、总余额、累计充值/支出 |
| PATCH | `/players/{id}` | 改游戏名 / 段位 / 备注 / 黑名单标记 `is_blacklisted` / 专属茶水 `custom_tea_cents`（传 `null` 恢复跟随默认，仅管理员可改，店员传该字段返回 403） |
| DELETE | `/players/{id}` | 软删除，现金押金和赠金都必须为 0，仅管理员 |
| GET | `/players/{id}/ledger` | 个人流水，分页 |
| GET | `/players/deleted` | 回收站列表（`keyword, page, page_size`），返回含 `deleted_at`、`has_history`；仅管理员 |
| GET | `/players/deleted/{id}` | 回收站玩家详情（含累计充值/支出/赠金）；仅管理员 |
| GET | `/players/deleted/{id}/ledger` | 回收站玩家只读流水，分页；仅管理员 |
| POST | `/players/deleted/{id}/restore` | 从回收站恢复玩家（同名冲突返回 400）；仅管理员 |
| DELETE | `/players/deleted/{id}` | 回收站再次删除：无历史关联的空玩家物理删除（`mode: "deleted"`），有历史关联的标记 `purged_at` 永久隐藏（`mode: "archived"`，保留底层账本外键）；仅管理员 |

### 玩家自定义快捷分组（v38，按账号独立）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/player-groups` | 获取当前账号自己的分组与成员列表（每账号最多 20 组） |
| POST | `/player-groups` | `{name, player_ids?}` 新建分组 |
| PATCH | `/player-groups/{group_id}` | `{name?, player_ids?}` 重命名或整体更新成员 |
| DELETE | `/player-groups/{group_id}` | 删除分组（级联删除成员关系） |
| POST | `/player-groups/{group_id}/members/{player_id}` | 添加玩家到分组 |
| DELETE | `/player-groups/{group_id}/members/{player_id}` | 从分组移出玩家 |

`account` 字段现在用于存段位（常玩位置），例如「钻石II / 中单、打野」；前端表单、玩家列表和 AI 识别结果都按「段位」展示。

`sort` 可选：`deposit_asc`（后端接口默认值）、`deposit_desc`、`games_played_desc`（非法值回退项）、`last_active_desc`（前端玩家库默认传值）、`game_id_asc`。

批量导入说明：取第一个工作表，第一行可以是表头；押金按元转成分，支持负数（写 `refund` 流水记期初欠费），最多两位小数；整批校验通过才写入，任何一行重复/非法都会返回 400 和 `errors: [{row, message}]`，不会导入一半。单文件上限 5MB、1000 行。

## 押金

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/players/{id}/deposits` | 加押金，`{amount_cents, note?}`，必须 > 0；命中充值活动时同事务追加 `add_bonus` 流水，返回 `{entry, bonus_entry, campaign, player}` |
| POST | `/players/{id}/bonus` | 手动加赠金，`{amount_cents, note?}`，必须 > 0；管理员和店员都可用 |
| POST | `/ledger/entries/{entry_id}/void-bonus` | 撤销一笔误加的赠金，`{note?}`，**管理员和店员都可用**；写一条反向 `bonus_void` 流水只回退赠金、不动现金；要求该笔 `add_bonus` 未被茶水消耗且未撤销过，否则 400；跨商家 404 |
| PATCH | `/ledger/entries/{entry_id}/operator` | 定向授权账号（`can_edit_ledger_operator=true`）静默修改**自己名下**非发薪「加押金」流水的看板汇总归属（`summary_operator_id`），`{operator_id}`；原流水展示操作人（`operator_id`）及顶部本班打卡（`/summary/operators?actual=true`）不变，仅经营看板时段汇总按新归属统计；选回本人可恢复默认；未授权 403 |
| POST | `/players/{id}/bonus/delete` | **仅管理员**一键删除该玩家当前剩余的全部赠金，`{note?}`；写一条反向 `bonus_void` 流水（`amount_cents` = 当前赠金）只清赠金、不动现金；赠金为 0 时 400，跨商家 404。用于误加赠金且已被茶水部分消耗、单笔撤销不了的收尾 |
| POST | `/players/{id}/refunds` | 退押金，只退**现金押金**，不能超过现金押金；玩家有赠金时照样可退现金，赠金不动 |
| POST | `/transfers` | `{from_player_id, to_player_id, amount_cents, note?}`；只动现金押金，有赠金时不能超过现金部分 |

手动扣押已取消，历史数据在 v4 迁移时并入 `refund`。

玩家对象金额字段：

- `deposit_cents`：现金押金，可退款/划押；
- `bonus_cents`：赠金，只能扣茶水；
- `balance_cents = deposit_cents + bonus_cents`：界面显示的总余额。

流水新增 `bonus_amount_cents`（本笔赠金抵扣额）、`deposit_after_cents`（变动后现金）、`bonus_after_cents`（变动后赠金）；`balance_after_cents` 为总余额。`reason` 取值集合含 `bonus_void`（撤销加赠金，赠金减少、现金不变），撤销流水用 `reverses_ledger_id` 指回被撤销的 `add_bonus` 行；`/records/deposits` 与玩家流水里的 `add_bonus` 行会带 `voided`（是否已被撤销）。

流水 `reason` 取值：`add_deposit`、`add_bonus`、`bonus_void`、`normal_deduct`、`session_void`、`refund`、`transfer_out`、`transfer_in`。

返回 `{entry, player}`；加押金命中活动时还返回 `bonus_entry` 和 `campaign`。`entry.reason_label` 已经拼好中文（划转带对手名和箭头）。

## 场次

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/sessions` | `keyword, date_from, date_to, page, page_size`；仅返回未撤回场次，每行带 `voidable`、`void_block_reason` |
| POST | `/sessions/preview` | `{player_ids, tea_fee_cents}` → 每人扣前/扣后/是否变负 |
| POST | `/sessions` | `{name?, played_at?, note?, tea_fee_cents, player_ids}`（单局茶水仅作用于本局，不覆盖全店默认 `last_tea_cents`） |
| POST | `/sessions/settle/preview` | `{winner_ids, loser_ids, tea_only_ids?, skip_tea?, external_game_id?, settle_stake_cents?, tea_fee_cents?}` 预览清包扣费、±本金、欠费与 120 秒重复预警；不传则取店铺默认，`skip_tea=true` 时茶水强制为 `0` |
| POST | `/sessions/settle` | `{winner_ids, loser_ids, tea_only_ids?, skip_tea?, external_game_id?, settle_stake_cents?, tea_fee_cents?, played_at?, note?, name?}` 一次性执行对称清包（`skip_tea=false` 必满 10 人可混打发包；`skip_tea=true` 灵活偶数不扣茶不加局数；单局本金须 `>0`、茶水须 `≥0`，均不覆盖全店默认） |
| POST | `/sessions/{id}/match-image` | `multipart/form-data` 上传首次场次图片（压缩后 ≤2MB，仅支持一次写入禁止替换；清包战绩图 30 天 / 开局图 14 天清理） |
| GET | `/sessions/{id}/match-image` | 鉴权读取场次战绩图或开局图 |
| GET | `/sessions/{id}` | 场次详情，含每人扣费与撤回状态 `voided`/`voided_at`/`voided_by`/`void_note`/`voidable`/`void_block_reason`/`restorable` |
| POST | `/sessions/{id}/void` | `{note?}`，撤回未发薪的一局（开这局的本人或门店管理员）。软标记该场 `voided_at`/`voided_by`/`void_note`，并为每位参与者写一条正向 `session_void` 红冲流水把原扣现金/赠金原路退回、局数 −1；不删除任何历史流水、不影响操作人差额。护栏：未重复撤回、所在时段未落入操作人未撤销发薪区间、参与玩家未被删除，否则 400；非本人非管理员 403；跨商家 404 |
| POST | `/sessions/{id}/restore` | `{note?}`，**仅门店管理员**恢复已撤回场次。清除 `voided_at`/`voided_by`/`void_note`，按原每人茶水为每位参与者重扣茶水（新写 `normal_deduct` 流水并更新 `session_players.ledger_id`）、局数 +1，保留原操作人与开局时间，写审计 `restore_session`。护栏与撤回对称（须已撤回、未落入原操作人未撤销发薪区间、参与玩家未删除），否则 400；非管理员 403；跨商家 404 |

规则：1~10 人、自动去重、默认每人扣本局茶水（若玩家设有 `custom_tea_cents` 专属茶水则固定按专属金额扣，含 0 元）、允许扣成负数、整局一个事务；`tea_total_cents` 为每位参与者实扣茶水合计。常用名单「免茶水」分类里的玩家优先被自动排除（按游戏 id，忽略 `#后缀` 和大小写）；黑名单玩家不能开局，返回 400。

### 记账清包工作台（v27，全店共享）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/workbench/tables` | 获取本店全部房间与房内玩家（含段位位置） |
| POST | `/workbench/tables` | 新建房间 |
| PATCH | `/workbench/tables/{table_id}` | 改名或更新房内玩家 ID（最多 10 人，不影响 `players` 表） |
| DELETE | `/workbench/tables/{table_id}` | 删除房间 |

## 记录与总览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/records/deposits` | `keyword, player_id, session_id, operator_id, reason, date_from, date_to, sort, page, page_size` |
| GET | `/records/sessions` | 场次记录，支持 `operator_id, mode(normal\|settle), skip_tea(true\|false)` |
| GET | `/records/operators` | 本店操作人（含已停用），供筛选下拉 |
| GET | `/records/operator-summary` | `operator_id, date_from, date_to`；返回收押金、退押金、差额、笔数，划转不计入 |
| GET | `/records/transfers/{group_id}` | 一笔划转的两条流水 |
| GET | `/overview` | 现金押金净额 `total_deposit_cents`（并拆出 `positive_deposit_cents`、`negative_deposit_cents`、`negative_player_count`）、赠金合计 `total_bonus_cents`、在用玩家、低押金人数、今日统计、最近 10 条、`settle_mode_enabled`、`website_url`；非管理员剔除 `today_operators`、`dividend_*` 与 `today.dividend_cents` |
| GET | `/reconcile` | 对账，仅管理员；同时校验现金押金和赠金两条恒等式 |
| GET | `/settings` | 读设置；管理员返回含 `dividend_rate_percent`、`dividend_mode`、`dividend_fixed_cents`，店员仅返回基础门店与押金线设置（隐藏所有分红配置） |
| PATCH | `/settings` | 改设置，仅管理员；含 `dividend_*`、`player_portal_enabled`、`settle_mode_enabled`、`settle_stake_cents`、`website_url` |
| GET | `/settings/tools-order` | 读取当前商家的小工具卡片云端排序（同商家全员同步） |
| PUT | `/settings/tools-order` | 保存当前商家的小工具卡片云端排序 `{order: string[]}`（传空数组恢复默认，同商家全员同步） |
| GET | `/summary/operators` | 时段操作人汇总；管理员返回全员行与各人 `dividend_rate_percent` / `dividend_rate_custom` 及全店默认比例/模式，非管理员仅返回本人一行与分红金额（彻底隐藏 `dividend_rate_percent`、`dividend_rate_custom`、`dividend_mode`、`dividend_fixed_cents` 及其他人数据） |
| GET | `/summary/account-maintenance` | 按操作人统计玩家段位位置（`account`）维护数量（v28） |
| GET | `/summary/since-last-pay` | 任意登录账号（含店员）获取「上次发薪结束 +1 秒 ～ 现在」区间 `{start, end, source, anchor_end}`（无未撤销发薪记录回落昨天 `08:00:00`；不含早晚班交接事件或他人发薪金额） |
| GET | `/settings/recharge-campaigns` | 充值活动档位列表，任意登录账号可读 |
| POST | `/settings/recharge-campaigns` | 新增档位 `{threshold_cents, bonus_cents}`，仅管理员 |
| PATCH | `/settings/recharge-campaigns/{id}` | 修改档位，仅管理员 |
| DELETE | `/settings/recharge-campaigns/{id}` | 删除档位，仅管理员；已产生的赠金流水不变 |

## 小工具 · 排队登记（店员和管理员都可用）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/queue` | `day=YYYY-MM-DD`（默认今天）；返回 `entries`（按登记先后）、`counts`（waiting/playing/done/cancelled）、`shop_name` |
| GET | `/queue/snapshot` | 生成阵容图用的同一份数据，字段与 `/queue` 一致 |
| POST | `/queue` | `{game_id, note?}`；同一天同一名字在排队中/进行中时不能重复登记（400） |
| PATCH | `/queue/{id}` | `{status}`；只允许 `waiting→playing/cancelled`、`playing→done/cancelled`，其余 400 |

状态：`waiting` 排队中、`playing` 上机中、`done` 已完成、`cancelled` 已取消。日期按 `created_at` 的自然日（东八区）过滤。

## 小工具 · 常用名单（店员和管理员都可用）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/tools/name-lists` | 全部分类及其条目（按 `sort_order` 排好） |
| POST | `/tools/name-lists` | `{name}` 新建分类，同店重名返回 400 |
| PATCH | `/tools/name-lists/{id}` | `{name}` 改名 |
| DELETE | `/tools/name-lists/{id}` | 删分类，连同条目一起删 |
| POST | `/tools/name-lists/{id}/move` | `{direction: up\|down}` 调整分类顺序 |
| POST | `/tools/name-lists/{id}/items` | `{content, note?}` 新增条目 |
| PATCH | `/tools/name-lists/{id}/items/{item_id}` | `{content?, note?}` 修改条目 |
| DELETE | `/tools/name-lists/{id}/items/{item_id}` | 删除条目 |
| POST | `/tools/name-lists/{id}/items/{item_id}/move` | `{direction}` 调整条目顺序 |

新商家会自动预置「打手 / 免茶水 / 每天up / 免押金」四类及条目。

## 小工具 · 报名名单（店员和管理员都可用）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/tools/roster` | 读取本店报名名单 `{title, extra_columns, entries}`（按 `sort_order` 排好） |
| PATCH | `/tools/roster/title` | `{title}` 修改页内标题 |
| POST | `/tools/roster/columns` | `{label}` 新增自定义列（如「积分」），重名或与内置列冲突返回 400 |
| PATCH | `/tools/roster/columns/{col_key}` | `{label}` 重命名自定义列 |
| DELETE | `/tools/roster/columns/{col_key}` | 删除自定义列，同步清理各行该列数据 |
| POST | `/tools/roster/entries` | `{game_id?, rank_text?, role_text?, extra_values?}` 新增一行 |
| PATCH | `/tools/roster/entries/{id}` | 行内编辑更新（支持更新固定三列和 `extra_values`） |
| DELETE | `/tools/roster/entries/{id}` | 删除一行并重排 `sort_order` |
| DELETE | `/tools/roster/entries` | 一键清空本店报名名单 |
| POST | `/tools/roster/sort` | `{by}` 按段位（`by="rank"`）或任意自定义列（`by=col_key`，数字优先按数值降序）排序并落库同步全店 |
| POST | `/tools/roster/poster` | 上传自定义赛事海报（≤8MB，JPG/PNG/WEBP/GIF，存 `data/roster_posters/`） |
| DELETE | `/tools/roster/poster` | 删除自定义赛事海报 |
| GET | `/tools/roster/poster` | 读取自定义赛事海报 |
| GET | `/public/roster` | 官网公开只读报名名单（关联 `PUBLIC_ROSTER_MERCHANT_NAME`，隐藏内部操作人字段） |
| GET | `/public/roster/poster` | 官网公开只读赛事海报 |

## 时间参数（重要）

`date_from` / `date_to` 同时接受三种写法，后端统一成带 `+08:00` 的闭区间：

- `2026-11-06`：当天 00:00:00 至 23:59:59
- `2026-11-06T09:30` 或 `2026-11-06 09:30`：精确到该分钟
- `2026-11-06T09:30:15`：精确到该秒

涉及接口：`/summary/operators`、`/records/*`、`/sessions`、`/salary/*`。

右边界一律补到该精度的最后一秒：`2026-11-06` → `23:59:59`，`2026-11-06T09:30` → `09:30:59`，`2026-11-06T09:30:15` → `09:30:15`（秒级原样，不再补）。汇总/报表/分红结算/发工资的前端区间选择器已精确到秒；相邻区间要从上一段结束 +1 秒开始，否则同一秒的场次会被两段都算到。

## 分红结算接口（已于 2026-12-28 下线）

> 原 `/reports/dividends/*`（`preview` / `settle` / `settlements` / `settlements/{id}/void`）因前端已全面改用「发工资（`/salary/*`）」且零调用，已于 2026-12-28 移除路由与服务代码；数据库历史表 `dividend_settlements` 与 `dividend_settlement_sessions` 仍保留只读存档。

## 发工资（仅管理员）

把某区间每人的分红加押金到其绑定的工资账户；工资额由服务端按区间重算（等于 `/summary/operators` 的 `dividend_cents`），**不触发充值活动赠金**。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/salary/preview?date_from&date_to` | 列出区间内工资>0 的操作人（需 `can_pay_salary` 管理员权限）：`amount_cents`、绑定账户 `salary_player_id`/`salary_player_game_id`、本工资日是否已发 `paid`/`paid_amount_cents`/`paid_batch_id` |
| GET | `/salary/next-window` | 「续接上次发薪」建议区间（需 `can_pay_salary` 管理员权限）：`{start, end, source, anchor_end, handover}`。`start` = 未冲销发放记录里最晚 `period_end` 的下一秒；`end` 自动识别当天早晚班交接点（回落 `08:00:00`），并附交接摘要、重叠备选切点与交接前后流水 `handover.events` |
| POST | `/salary/bind` | `{user_id, player_id\|null}`，把店员绑到一个玩家作为工资账户（需 `can_pay_salary` 管理员权限）；`player_id` 为空即解绑 |
| POST | `/salary/pay` | `{date_from, date_to, user_ids, note?}`，逐人 `add_deposit`（`apply_campaign=False`）并写 `salary_payments`（需 `can_pay_salary` 管理员权限）；每人每「工资日」只允许一条未冲销记录（DB 唯一索引），重复发返回 400；整批同事务 |
| GET | `/salary/records` | `page, page_size, status(all\|live\|voided), user_id, date_from, date_to`（门店管理员可用）；按发薪批次倒序分页返回历史记录（含每批明细 `lines`、经办人 `paid_by`、撤销信息与当前筛选汇总 `summary`） |
| POST | `/salary/void` | `{batch_id, note?}`（门店管理员可用），按批次逐笔退押金并置 `voided_at`；受退押金规则限制（余额不足或有赠金则失败），任一失败整批回滚 |
| GET | `/salary/quick-link` | 获取当前管理员的免登快捷发薪链接状态（需 `can_pay_salary`） |
| POST | `/salary/quick-link` | 生成或重置免登快捷发薪链接（需 `can_pay_salary`；重置后旧链接立即失效） |
| GET | `/salary/quick/bootstrap` | 快捷页初始化（请求头 `X-Salary-Token` 鉴权）：续接区间、交接线索与待发薪名单 |
| POST | `/salary/quick/pay` | 快捷页一键发薪并返回工资单正文（请求头 `X-Salary-Token` 鉴权） |
| GET | `/salary/quick/players` | 快捷页搜索本店玩家供绑定到账账户（请求头 `X-Salary-Token` 鉴权） |
| POST | `/salary/quick/bind` | 快捷页切换/绑定店员发薪方式或玩家账户（请求头 `X-Salary-Token` 鉴权） |

工资日 = 区间开始日（`date_from` 的 `YYYY-MM-DD`）。发薪操作（`preview/next-window/bind/pay`）需管理员且开通 `can_pay_salary`（超管在 `/platform/users/{id}` 授权）；`/salary/records` 与 `/salary/void` 对所有门店管理员开放；店员与超管返回 403。

## 频道收支（仅管理员）

全部接口校验 `require_admin`（店员与超管返回 403）并严格按 `merchant_id` 隔离：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/channel-finance` | 查询 `{config, balance, period_summary, items, total, page, page_size}`；`items` 中有效记录动态附带 `balance_before_cents` / `balance_after_cents`（按 `occurred_on ASC, id ASC` 从期初结余回放全量有效流水，已作废为 `null`）；筛选参数 `date_from, date_to (YYYY-MM-DD), kind (all\|income\|expense), status (all\|live\|voided), q, page, page_size` |
| PUT | `/channel-finance/config` | `{opening_balance_cents?, opening_note?, expense_presets?, default_expense_preset?}` 设置期初结余（支持负数/0/正数）及支出原因下拉预设与默认项（按传入字段局部更新） |
| POST | `/channel-finance/entries` | `{kind, amount_cents, occurred_on?, reason, handler_name?}` 手动记支出/其他收入 |
| PATCH | `/channel-finance/entries/{id}` | 编辑手动且未作废记录的 `occurred_on / reason / handler_name`（金额与方向锁死，发薪自动行不可编辑） |
| POST | `/channel-finance/entries/{id}/void` | `{note?}` 软作废记录；手动记录所有门店管理员可作废（不可恢复）；发薪自动收入仅开启 `can_pay_salary` 的管理员可作废（403 拦截无权限管理员），仅作废频道收入本身、不动员工工资与押金 |
| POST | `/channel-finance/entries/{id}/restore` | 恢复已作废的发薪自动收入（仅开启 `can_pay_salary` 的管理员可用，403 拦截无权限管理员）；护栏：仅限 `source=salary`、该工资日仍有未撤销发薪记录且当前无另一条有效发薪自动收入 |
| POST | `/channel-finance/entries/{id}/vouchers` | `multipart/form-data`（字段 `file`）上传凭证图片（JPG/PNG/WEBP/GIF 魔数校验，单张 ≤5MB，每条最多 5 张） |
| DELETE | `/channel-finance/vouchers/{voucher_id}` | 删除凭证图片并清理磁盘文件 |
| GET | `/channel-finance/vouchers/{voucher_id}` | 鉴权读取原图（仅本店管理员可见，不暴露公开静态链接） |

## 玩家端与玩家墙（v24）

玩家端采用独立 `typ=player` JWT（与店员端互斥），受门店 `player_portal_enabled` 开关控制；重置查询码、关闭开关或删除玩家后旧令牌立即失效：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/player-portal/login/token` | `{token}` 通过专属查询链接 token 登录，返回 `{access_token, expires_in, player}` |
| POST | `/player-portal/login/code` | `{game_id, code}` 通过游戏 ID + 6 位查询码登录（含 IP 失败频控） |
| GET | `/player-portal/me` | 获取当前登录玩家本人的余额（现金+赠金）与局数（不含内部备注/黑名单/专属茶水） |
| GET | `/player-portal/me/ledger?page&page_size` | 分页获取当前登录玩家本人的押金与扣茶水流水 |
| GET | `/player-portal/me/sessions/{session_id}/match-image` | 获取本人参与场次的战绩图/开局图（非本人参与返回 403/404） |
| GET | `/player-portal/wall?q` | 获取本店未删除非黑名单玩家 ID 热度墙（按评论数降序，返回 `max_comment_count`） |
| GET | `/player-portal/wall/{target_player_id}/comments` | 获取指定玩家的主评论与单层楼中楼回复（匿名评论隐藏真实作者） |
| POST | `/player-portal/wall/{target_player_id}/comments` | `{content, is_anonymous?, parent_id?, reply_to_player_id?}` 发表评论或楼中楼回复（≤200 字，每分钟最多 3 条） |
| DELETE | `/player-portal/comments/{comment_id}` | 玩家软删除自己发表的评论/回复（删主评论连带删子回复） |
| POST | `/player-portal/comments/{comment_id}/like` | 点赞 / 取消赞（幂等） |
| POST | `/players/{player_id}/portal-credential?reset=false` | 店员/管理员获取或生成专属链接与 6 位查询码；`reset=true` 仅管理员可用 |
| GET | `/player-wall?q` | 店员/管理员查看本店玩家墙 |
| GET | `/player-wall/{target_player_id}/comments` | 店员/管理员查看评论区（管理员返回匿名评论的 `real_author_game_id`） |
| DELETE | `/player-wall/comments/{comment_id}` | 仅门店管理员删除任意违规评论/回复（记审计日志） |
| DELETE | `/player-wall/{target_player_id}/honor-motto` | 仅门店管理员清空玩家违规荣誉宣言（记审计日志） |

## 频道签到活动（v25/v26）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/checkin/overview?q` | 店员/管理员查看活动配置、可选发奖账号、汇总统计（含已报名人数）、已报名玩家进度榜与今日达标播报列表 `today_rewards` |
| PUT | `/checkin/config` | 仅门店管理员更新 `{enabled?, reward_operator_id?, milestones?}` |
| POST | `/checkin/manual` | 仅门店管理员为已报名玩家手动打卡/补卡 `{player_id, checked_on?, note?}`（默今天，禁未来与早于报名日；合并对局打卡并自动触发达标发奖） |
| GET | `/checkin/rewards?achieved_on&page&page_size` | 店员/管理员分页查看历史自动发奖记录，支持按 `achieved_on (YYYY-MM-DD)` 筛选单日播报 |
| GET | `/public/checkin-rewards` | 官网 A2 公开签到领奖名单（不含 `player_id` 与押金余额） |
| GET | `/player-portal/me/checkin` | 玩家端获取本人签到状态（未报名返回 `enrolled: false` 引导态；已报名返回连续天数、今日状态、下一档提示与个人领奖记录） |

## 荣誉榜（v40 / v42 社区互动）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/honors/overview?period&date_from&date_to&sort&tier&q` | 店员/管理员查看本店荣誉榜（含配置、五档计数、称号榜、快讯、正式榜与定级中）；`period`: `season\|all\|month\|week\|30d\|custom`，`sort`: `score\|net_wins\|win_rate` |
| PUT | `/honors/config` | 仅门店管理员更新 `{enabled?, public_enabled?, score_name?, base_score?, win_delta?, loss_delta?, floor_enabled?, min_score?, min_games?, unicorn_min?, top_min?, middle_min?, low_min?, season_start_date?}` |
| GET | `/player-portal/me/honor?period` | 玩家端获取本人荣誉榜状态（排位分、名次、定级进度、胜负与徽章；不含 `player_id` 与押金信息） |
| GET | `/player-portal/honors?period&sort&tier&q` | 玩家端获取本店荣誉榜（受 `enabled` 控制，含称号墙 `title_leaders`、快讯 `highlights`、荣誉宣言 `honor_motto`、评论数/高赞热评与表态计数，返回 `player_id` 供互动联动；绝不含押金/备注/匿名真实作者） |
| GET | `/player-portal/honors/{target_player_id}/profile?period` | 玩家端获取某玩家荣誉档案（战绩、称号、黄金搭档/卧龙凤雏、一生宿敌/提款机、实名表态名单与热评；跨商家/已删/黑名单返回 404） |
| POST | `/player-portal/honors/{target_player_id}/react` | `{reaction_type: "worship"\|"challenge"\|"cheer"}` 实名趣味表态（每人每日同人同类型限一次，再点取消；禁给自己点） |
| PUT | `/player-portal/me/honor-motto` | `{motto}` 玩家更新或清空本人荣誉宣言（去换行压缩空白，≤20 字） |
| GET | `/public/honors?period&sort&tier&q` | 官网公开荣誉榜（受 `enabled` 与 `public_enabled` 双开关控制；展示完整游戏 ID、五档徽章、称号与快讯，严格不含 `player_id`、`honor_motto`、表态、评论及任何敏感字段） |

## 幸运抽奖（v46 / v47）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/lottery/overview` | 店员/管理员查看幸运抽奖配置、可选经办账号、8 格奖池（含权重换算概率与总/日剩余库存）与统计 |
| PUT | `/lottery/config` | 仅门店管理员更新 `{enabled?, max_draws_per_day?, reset_hour?, reward_operator_id?, show_probability?, show_winners?}`（`max_draws_per_day` 为 `null` 表示不限）；开启前必须存在 ≥1 格启用且权重 > 0 的奖品 |
| PUT | `/lottery/prizes` | 仅门店管理员原子更新全部 8 格 `{prizes: [{slot_index, name, prize_type, amount_cents, weight, enabled, stock_total, daily_limit, reset_stock_used}]}`（`prize_type`: `empty\|deposit\|custom`，不含赠金） |
| GET | `/lottery/draws?lottery_day&status&prize_type&q&page&page_size` | 店员/管理员分页查看抽奖与核销记录（含 `draw_seq` 当日第几次） |
| POST | `/lottery/draws/{draw_id}/redeem` | 仅门店管理员核销实物/自定义奖品 `{cost_cents, note?}`；`cost_cents > 0` 时同事务自动记一笔频道支出 |
| POST | `/lottery/grants` | 仅门店管理员手动赠送长期有效抽奖次数 `{player_id, count (1~100), note?}`（不受每日上限限制，仅留痕不撤回） |
| GET | `/lottery/grants?q&page&page_size` | 店员/管理员分页查看手动加次记录（含 `count / used_count / remaining_count / operator / note`） |
| GET | `/player-portal/me/lottery` | 玩家端获取本人今日对局数、已抽/剩余次数、可选每日上限、8 格奖池（按开关决定是否含概率/剩余库存）、近期现金中奖播报（仅 `prize_type=deposit` 且 `amount_cents>0`，无时间与 `player_id`）及个人完整抽奖记录 |
| POST | `/player-portal/me/lottery/draw` | 玩家执行 1 次当日抽奖（打几局抽几局，当日有效不跨天；服务端 `secrets` 随机，DB 按 `(merchant_id, player_id, lottery_day, draw_seq)` 唯一防并发重复扣次；押金型自动入账并记频道支出，不触发充值活动、不计入看板差额） |

## 约定

- 时间格式 `2026-10-30T20:04:12+08:00`，字典序即时间序。
- 日期范围参数用 `YYYY-MM-DD`，按中国时区算起止。
- 分页返回 `{items, total, page, page_size}`，`page_size` 上限 200。
- 所有写操作都记 `operator_id`；`ledger` 里还存了 `balance_before/after` 快照。
- 商家隔离：所有查询都带 `merchant_id`，跨商家访问返回 404；`/settings` 的 `shop_name` 就是商家名（存在 `merchants.name`）。
- 账号停用、角色变更、商家停用都立即生效（每次请求重新查库），不用等令牌过期。
