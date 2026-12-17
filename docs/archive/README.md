# 历史验收与原始文件

以下记录描述各次验收时的代码、环境和结论。复验旧提交时，请使用该提交中的脚本路径。写作检查已移除。相关命令和记录仅适用于历史版本。移除前的完整版本为 `123177e`。新生成的本地文件可放入仓库根目录的 `outputs/`。

| 主题 | 记录 |
| --- | --- |
| 已移除的写作检查 | [旧版指南](writing-check/guide.md) · [规格](writing-check/spec.md) · [计划](writing-check/plan.md) |
| 写作检查验收 | [验收记录](writing-check/acceptance.md) · [技术证据](writing-check/verification.md) · [初始基线](writing-check/baseline.md) |
| 语义审查 | [评价协议](writing-check/semantic-evaluation.md) · [真实验收](writing-check/evidence/real-semantic-acceptance.md) · [配置界面](writing-check/evidence/semantic-config-ui/README.md) |
| 阅读与保存 | [首帧定位](writing-check/evidence/reading-initial-frame/README.md) · [保存延迟](writing-check/evidence/saved-check-latency.md) |
| 本地入口 | [实施状态](local-entry-service/implementation-status.md) · [独立验收](local-entry-service/service-implementation-verification.md) · [固定地址](local-entry-service/stable-address-validation.md) · [上传兼容](local-entry-service/upload-implementation-verification.md) |
| 批注 | [改进计划](annotation-improvements-plan.md) · [性能验收](annotation-performance-acceptance.md) |
| 完整测试 | [首轮记录](test-runtime/results-42af9d9.md) · [增量分片](test-runtime/results-d120858.md) |

## 离线恢复与校验

[SHA256SUMS](SHA256SUMS) 列出 132 份原始截图、日志、压缩包和测量文件。路径保留历史提交中的大小写。各报告直接链接到该提交中的原件。

在包含提交 `a033a0f` 的仓库根目录运行以下命令。Git 会把历史文档导出到新的临时目录，保留当前工作区。

```sh
archive_dir=$(mktemp -d) &&
git archive a033a0f57a8f2391beff926e079b2c74a79d30e3 Docs | tar -xf - -C "$archive_dir" &&
cp docs/archive/SHA256SUMS "$archive_dir/" &&
(cd "$archive_dir" && shasum -a 256 -c SHA256SUMS) &&
printf '%s\n' "$archive_dir"
```
