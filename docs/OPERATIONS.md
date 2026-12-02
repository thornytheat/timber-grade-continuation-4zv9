# 木材采购等级词典检索运行演练

当板材采购质检员验证一次变更时，先用命令行运行 `PYTHONPATH=src python3 -m timber_grades demo`，核对初始回执和异常回执的 `release` 与 `state`。正常请求为 `birhc plywood`。检验证明不全或额定强度无法解析时，建议复核厂标。

随后启动容器并调用 `/api/grades/resolve`。用样例请求确认当前版本和 `material_grade`，再用管理员凭据发布 `sample_data/amendment.json`。正常场景返回 `grade-verified`。样例事故后预期状态为 `check-mill-label`，恢复请求预期为 `grade-verified`。

完成时，检查正常与事故状态的原因和观测版本都能对账。重新启动同一数据目录，确认服务继续读取最后版本。遇到 409 时先读取 `/healthz`，审查操作的版本与标识再决定重试。
