## 变更说明

<!-- 这个 PR 做了什么、为什么 -->

## 文档影响（MUST 勾选）

- [ ] 接口 / 配置 / 不变量变更已同步 `tools/docs/` 对应文档（架构 → `BackDoc-01-Arch.md`，模块契约 → `BackDoc-ModuleContracts.md`）
- [ ] 新增 / 重命名 / 归档文档已登记 `tools/docs/README.md` 索引
- [ ] 未手改生成物（`openapi.baseline.json` 由根仓 `make contract-baseline` 生成）
- [ ] 计划项变化已同步到根仓 `plan.md`；已完成项已记入根仓 `CHANGELOG.md`
- [ ] 本 PR 不涉及文档变更

## 验证

- [ ] 后端检查全绿：pytest / mypy / black / flake8（契约变更已重生成基线并通过 `make contract-check`）
- [ ] 文档变更已过根仓 `make check`（死链 / 元数据 / doc-facts）
