# 工程全景快照（Project Snapshot）
- 生成时间: 2026-03-01T18:29:02+08:00
- 项目目录: `d:\weather_super_trader`
- 扫描方式: 静态代码扫描 + 运行态检查 + 单元测试

## 1) 资产盘点
- 顶层目录: `.github`, `apps`, `configs`, `data`, `docs`, `libs`, `logs`, `reports`, `strategies`, `tests`, `trader`
- 文件总数: `135`
- Python 文件数: `57`
- Python 代码行数: `3502`（不含 `__pycache__`）

关键入口:
- `apps/trader/__main__.py`
- `apps/backtester/__main__.py`
- `apps/signer/__main__.py`

## 2) 架构快照
- `apps/trader`: 主交易服务（行情 -> 策略 -> 风控 -> 执行）
- `apps/backtester`: 回测 CLI（CSV/Parquet 驱动 + 报告输出）
- `apps/signer`: 外部签名服务（鉴权、审计、限流、签名白名单）
- `trader/strategy`: 策略接口与可插拔加载器
- `trader/risk`: RiskManager（规则引擎 + 熔断 + 热更新）
- `trader/execution`: mock/simulated/live 执行抽象
- `libs/adapters/polymarket`: Polymarket 行情/交易适配器（含重试、超时、限流、断路器）
- `libs/signer`: Trader 侧 signer 客户端封装

## 3) 运行态快照
端口监听:
- `127.0.0.1:8600` signer 服务
- `0.0.0.0:9100` trader metrics
- `0.0.0.0:5432` PostgreSQL
- `6379` 未检测到监听（Redis 未运行）

健康检查:
- `GET http://127.0.0.1:8600/healthz` -> `{"status":"ok"...}`
- `GET http://127.0.0.1:9100/metrics` -> `200`

进程发现:
- 当前存在多实例 `apps.signer` 与 `apps.trader` Python 进程（可能是重复启动）

## 4) 质量快照
测试执行:
- 命令: `python -m unittest discover -s tests -p "test_*.py" -q`
- 结果: `12 passed, 0 failed`

CI:
- 存在 `.github/workflows/ci.yml`（lint/typecheck/tests）

## 5) 可观测性快照
Prometheus 指标（已在代码中接入）:
- `orders_sent_total`
- `orders_filled_total`
- `pnl`
- `drawdown`
- `api_latency`
- `ws_disconnects`
- `risk_rejects`

日志:
- 结构化 JSON 日志
- `trace_id` 贯穿订单生命周期

## 6) 风险与缺口
- Docker 不可用: 本机未检测到 `docker` 命令
- 密钥解密占位: `apps/signer/crypto.py` 中
  - `KmsDecryptor.decrypt()` 为 `NotImplementedError`
  - `VaultTransitDecryptor.decrypt()` 为 `NotImplementedError`
- Redis 未运行: 影响依赖 Redis 的场景验证
- 无 Git 元数据: 当前目录未检测到 `.git`（无法生成分支/提交维度快照）

## 7) 关键产物
- 回测报告: `reports/backtest_report.json`
- 使用文档:
  - `docs/backtest_paper_usage.md`
  - `docs/polymarket_adapter_usage.md`
  - `docs/risk_manager_usage.md`
  - `docs/signer_protocol.md`

## 8) 快速自检步骤
1. 运行测试: `python -m unittest discover -s tests -p "test_*.py" -q`
2. 检查 signer: `curl http://127.0.0.1:8600/healthz`
3. 检查 metrics: 打开 `http://127.0.0.1:9100/metrics`
4. 检查回测报告: 查看 `reports/backtest_report.json`

---
说明: 本快照为 2026-03-01 18:29:02（UTC+8）时点状态，属于运行态“横截面”，后续状态可能变化。
