# 木材采购等级词典检索接口与数据

按结构字段匹配型号，筛选超湿或超预算批次，综合强度、含水与采购成本。

## 请求与回复

`POST /api/grades/resolve` 传入 `query`、整数 Unix 秒 `at`、可选 `request_id`、`limit`、`revision`、`previous` 和 `options`。`grade` 选择查询区，示例用 `interior`。`options.yard_order_profile` 可加边界条件。`ply_class_filter` 只能选择发布配置登记的来源。完整可运行请求在 `sample_data/request.json`。

输出结果包含判定时刻、发布版、当前生效版、状态、候选脱落原因与结果凭据。每个 `material_grade` 都指向明确的行版本。业务测量字段可随记录携带 `moisture_pct`、`sheet_gauge_mm`、`bend_grade_mpa`、`yard_wait_minutes`。额外计算值 `moisture_margin_pct` 的单位是 `percentage points`，并注明规则版本和参与计算的观察批次。

搜索尽量使用发布版与请求时刻确定的输入。相同请求标识携带不同内容或跨当前版本重放时返回 409。分页游标随目录版本失效。问答引用以 Unicode 字符位置切取原文。

## 续查链（previous）

质检员没查完的采购单通过请求里的 `previous` 接上一张已发回执续查，用于给出后续可订批次清单。续查不依赖目录里的排序位置：每张回执的 `continuation.seen_material_grades` 保存该链累计已发的批次键，续查在当前发布版的完整有序候选上剔除这些键，再按本次 `limit` 取窗口。因此目录补入同规格新货、旧货降价改变排序后，已发批次不会重复计入，刚入册的补货仍能在后续页到达。

- 续查在请求时刻的最新发布版上重算。新版目录撤下（`remove`）或永久撤回（`ban`）的板材不在当前快照中，续页不会放行；即使回滚目录，`ban` 依然有效。
- 续查回执不发放位置型 `next_page` 游标（固定为 `null`），统一用 `previous` + 新的 `request_id` 翻页；同一请求同时携带 `previous` 与 `options.page` 返回 422 `continuation-page-conflict`。
- `continuation` 还回传 `previous_request`、`issued_this_receipt`、`remaining_ordered` 与 `exhausted`，`exhausted` 为真表示当前版本下没有更多可订批次。
- 续查只能由原采购账号发起：服务端按回执的主体（subject 与角色）校验，找不到原单返回 404 `unknown-receipt`，换账号持原单号续查返回 403 `continuation-denied`。
- 重试（同 `request_id`、同请求体、同发布头）返回首次持久化的同一张回执，不会重复计入采购单；复用 `request_id` 但偷换 `previous` 等输入按 409 `decision-id-in-use` 拒绝。

## 发布与查询状态

持久化采用SQLite WAL 增量链和逐记录倒排变更。`base` 控制预期版本，`operation_id` 使写入可重试。`upsert` 写入完整行，`remove` 从目录中撤下，`ban` 是不可由回滚恢复的撤销。`settings` 是合并进版本配置的完整顶层字段集合。普通有效窗口统一使用左闭右开区间。`POST /api/rollbacks` 需要 `base`、`to` 与 `operation_id`，回滚生成新版本。

`GET /healthz` 返回就绪状态和版本。`GET /routes` 返回已启用接口。读取请求须用 `application/json`，变更通过环境变量配置的操作员凭据授权。成功为 200，校验错误包含 `error` 与 `message`，过期游标和状态冲突为 409。
