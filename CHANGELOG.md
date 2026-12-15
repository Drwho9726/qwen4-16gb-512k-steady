# Changelog

所有重要变更记录在此文件。格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循语义化版本。

## [0.1.0] - 2026-12-15

### Added

- 自适应显存/内存调度启动器 `scripts/smart_launch.py`：支持 32K–256K 上下文规划（默认 200K / 3 槽并行）、MoE 动态热点专家缓存配比、用户习惯路由轨迹分析（`--profile`）与开机预热，零外部 Python 依赖。
- 透明缓存与蜂群代理网关 `scripts/cache_proxy.py`：
  - OpenAI `/v1/chat/completions`、`/v1/responses` 与 Anthropic `/v1/messages` 全协议兼容，提供 `/v1/models` 增强元数据与 `/agent/config` 配置端点；
  - `SwarmHTTPServer`（TCP backlog 256、`TCP_NODELAY`）与 `SlotPool` 多槽亲和调度、64 有界 FIFO 队列、SSE 保活心跳、HTTP 429 `Retry-After` 背压；
  - 确定性请求 Single-Flight 合流（`HIT-RESPONSE-COALESCED`）、全历史 `assistant` 边界回溯、持久化最瘦共享根别名、模糊前缀分桶 LCP、MCP 工具列表规范排序、同会话链式祖父快照前置回收；
  - 动态图像/视频协议归一与 FFmpeg 长视频溢出保护；
  - `/cache/stats` HTML 监控看板与 JSON 统计接口。
- 10 GiB 热度 × 时间衰减磁盘缓存管理器 `scripts/cache_manager.py`（TTL、最大寿命、指数半衰期衰减、容量水位淘汰与持久化 `prefix_aliases`）。
- 配套工具与一键脚本：`一键启动服务.bat`、`一键关闭服务.bat`、`scripts/start_1~4*.bat`、`scripts/check_system.ps1`、`scripts/download_model.py`、`scripts/inspect_gguf_header.py`、`scripts/smoke_test.py`、`scripts/tune_benchmark.py`、`scripts/wait_health.py`。
- 完整中文与英文文档（`README.md`、`README_EN.md`、`AGENTS.md`、`CLAUDE.md`、`docs/`）与零硬件依赖单元测试套件（`tests/`）及 GitHub Actions CI。

### Notes

- 本仓库不打包第三方模型权重、`llama.cpp` / CUDA 二进制与 `FFmpeg` 可执行文件，也不含任何个人缓存或运行日志。
