# LaTeX Review 文档索引

从[安装与快速上手](../README.md)开始。领域术语见 [CONTEXT.md](../CONTEXT.md)。

## 使用指南

| 任务 | 入口 |
| --- | --- |
| 配置论文项目 | [使用指南](guides/user-guide.md) · [多入口与只读项目](guides/multi-entry-projects.md) |
| 比较论文版本 | [高级差异](guides/advanced-diff.md) · [缓存与图资源](guides/cache-assets.md) · [参考文献与宏](guides/bibliography-macros.md) |
| 阅读与修改 | [本地工作台](guides/local-workbench.md) · [持续预览](guides/live-preview.md) · [报告预览](guides/report-preview.md) · [批注](guides/report-annotations-user-guide.md) |
| 检查与翻译 | [写作检查](guides/writing-check.md) · [中文翻译](guides/translation.md) |
| 编译与发布 | [编译与渲染](guides/compiled-rendering.md) · [私有发布](guides/report-upload.md) · [GitHub Actions](guides/github-actions.md) |

## 接口与开发

- [公共数据契约](reference/data-contract.md) · [报告输出](reference/report-output.md) · [批注契约](reference/report-annotations-contract.md)
- [论文规则](reference/paper-rules.md) · [智能体接口](reference/agent-tools.md)
- [完整测试与复验](development/test-runtime.md) · [批注性能](development/annotation-performance.md)
- [领域文档](agents/domain.md) · [Issue 跟踪](agents/issue-tracker.md) · [分类标签](agents/triage-labels.md)

在已安装测试依赖和 Playwright Chromium 的 macOS 环境中，从仓库根目录运行完整功能验证。此命令跳过已暂停的性能基准。

```sh
LATEX_REVIEW_REQUIRE_BROWSER=1 LATEX_REVIEW_FUNCTIONAL_ONLY=1 ./scripts/verify-macos.sh
```

## 设计与历史

- [主变更计数决策](adr/0001-count-primary-changes.md) · [常驻入口决策](adr/0002-resident-local-entry.md)
- [写作检查规格](design/writing-check/spec.md) · [实现计划](design/writing-check/plan.md) · [本地入口设计](design/local-entry-service/README.md)
- [批注规格](design/report-annotations.md) · [批注命令行工作流](design/annotation-cli-workflow-spec.md)
- [历史验收记录与原始文件恢复](archive/README.md)
