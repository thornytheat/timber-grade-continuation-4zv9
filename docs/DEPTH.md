# 木材采购等级词典检索业务模块和回归

- 领域为 AI/ML - 搜索与推荐。
- 板材采购质检员由木材材种与等级别名记录生成消解等级歧义的采购核验条目。
- 状态路径为 板材词典版 → 等级检索 → 批次含水采样 → 采购核验条目。

## 功能模块

| 模块 | 工作内容 | 入口 | 核心文件 | 测试 |
| --- | --- | --- | --- | --- |
| M1 等级发布簿 | 等级发布簿 | `/api/grades/resolve` | `src/timber_grades/grade_revisions/contracts.py` `src/timber_grades/grade_revisions/index_storage.py` `src/timber_grades/grade_revisions/service.py` | `tests/test_grade_revisions.py` |
| M2 材种拼写纠正 | 材种拼写纠正 | `/api/grades/resolve` | `src/timber_grades/species_spellings/contracts.py` `src/timber_grades/species_spellings/formulation.py` `src/timber_grades/species_spellings/service.py` | `tests/test_species_spellings.py` |
| M3 等级结构索引 | 等级结构索引 | `/api/grades/resolve` | `src/timber_grades/mill_grade_index/contracts.py` `src/timber_grades/mill_grade_index/matching.py` `src/timber_grades/mill_grade_index/service.py` | `tests/test_mill_grade_index.py` |
| M4 等级与规格核验 | 等级与规格核验 | `/api/grades/resolve` | `src/timber_grades/strength_standards/contracts.py` `src/timber_grades/strength_standards/conditions.py` `src/timber_grades/strength_standards/service.py` | `tests/test_strength_standards.py` |
| M5 含水批次特征 | 含水批次特征 | `/api/grades/resolve` | `src/timber_grades/moisture_readings/contracts.py` `src/timber_grades/moisture_readings/observations.py` `src/timber_grades/moisture_readings/service.py` | `tests/test_moisture_readings.py` |
| M6 选材权衡 | 选材权衡 | `/api/grades/resolve` | `src/timber_grades/lot_tradeoffs/contracts.py` `src/timber_grades/lot_tradeoffs/selection.py` `src/timber_grades/lot_tradeoffs/service.py` | `tests/test_lot_tradeoffs.py` |
| M7 等级核验清单 | 等级核验清单 | `/api/grades/resolve` | `src/timber_grades/verified_grades/contracts.py` `src/timber_grades/verified_grades/receipt.py` `src/timber_grades/verified_grades/service.py` | `tests/test_verified_grades.py` |

## 边界条件与证据

| 类型 | 触发 | 影响 | 处理 | 处理位置 | 测试 |
| --- | --- | --- | --- | --- | --- |
| TRAP-54 | 发布版本与倒排错配 | 变更后历史版误用新倒排 | 按历史版本读取索引并验证回滚 | `src/timber_grades/grade_revisions/index_storage.py` | `tests/test_grade_revisions.py::TestReleaseLedger::test_release_restores_previous_postings` |
| TRAP-45 | Unicode 展开偏移 | 用归一化字符位置切原文 | 保留原始字符区间 | `src/timber_grades/species_spellings/formulation.py` | `tests/test_species_spellings.py::TestQueryIntake::test_offsets_point_back_to_original_input` |
| TRAP-53 | 批次内输入顺序变化 | 同一个检索被同批其他记录影响 | 按独立查询评分并确定性打破并列 | `src/timber_grades/mill_grade_index/matching.py` | `tests/test_mill_grade_index.py::TestRetrieval::test_permuting_visible_records_keeps_same_order` |
| TRAP-44 | 异常行污染候选 | 无效时钟越过资格筛选 | 逐条掩码和记录原因 | `src/timber_grades/strength_standards/conditions.py` | `tests/test_strength_standards.py::TestEligibility::test_malformed_dates_are_masked_independently` |
| TRAP-42 | 观察数据发生在请求以后 | 未来记录抬高线上值 | 观测和接收时间同时对齐 | `src/timber_grades/moisture_readings/observations.py` | `tests/test_moisture_readings.py::TestOperationalSignals::test_invalid_source_clock_is_excluded` |
| TRAP-32 | 无效排序数值 | NaN 破坏顺序和 JSON | 在排序前拦截非有限值 | `src/timber_grades/lot_tradeoffs/selection.py` | `tests/test_lot_tradeoffs.py::TestLiveSelection::test_irrelevant_numeric_outlier_does_not_propagate` |
| TRAP-19 | 异常发布中的业务前置条件 | 按正常流程继续下发项目 | 输出领域兜底或对应经核验的备用估算 | `src/timber_grades/verified_grades/receipt.py` | `tests/test_verified_grades.py::TestIssuedResult::test_malformed_input_yields_an_auditable_fallback` |
| TRAP-12 | 目录补货改价后排序漂移 | 位置翻页漏发新货或把已查批次排到已查位置 | 续查按累计已发批次键集合在当前版本全量排序上剔除，而非按位置偏移 | `src/timber_grades/verified_grades/continuation.py` `src/timber_grades/portal.py` | `tests/test_continuation.py::TestInspectionContinuation::test_restock_and_repricing_reorder_catalog_but_continuation_stays_correct` |
| TRAP-13 | 跨账号持原单续查 | 越权拉走他人采购单的后续批次 | 续查回执按 subject 与角色主体校验，账号不符返回 403，原单缺失返回 404 | `src/timber_grades/grade_revisions/service.py` | `tests/test_continuation.py::TestInspectionContinuation::test_a_different_purchasing_account_cannot_continue_another_accounts_receipt` |
