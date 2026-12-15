# Contributing

感谢关注与贡献！本项目优先保证 **零外部运行时依赖、参数红线清晰、无需 GPU 也能运行单元测试、严守隐私与许可边界**。

## 开发环境

- Python 3.11+（运行时零第三方依赖；开发测试仅需 `pytest` 与 `ruff`）
- 建议使用虚拟环境：

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements-dev.txt
```

## 本地检查

```bash
ruff check .
python -m pytest -q
```

如修改了 `scripts/*.py` 或 `*.bat`，请额外确认：

1. 全部 `.bat` 文件保持 **CRLF (`\r\n`) + UTF-8 无 BOM**（`tests/test_repo_hygiene.py` 会自动校验）；
2. 所有请求 `127.0.0.1` 的 Python 代码均使用 `urllib.request.ProxyHandler({})` 绕开系统代理；
3. 未违反 [AGENTS.md](AGENTS.md) 中的 10 条实测工程红线（若在真实硬件上复测并更新参数，请附上可复现的测试条件与结果）。

## 代码风格

- 遵循 PEP 8，行宽 120（见 `pyproject.toml`）；
- 核心模块不引入第三方运行时依赖，保持纯 Python 标准库开箱即用；
- 公开函数补充简洁类型标注与 docstring。

## 隐私与开源合规红线

- **严禁提交**模型权重（`models/*.gguf`）、第三方二进制（`bin/llama.cpp/*`、`bin/ffmpeg/*`）、个人对话缓存（`cache/*`）、运行日志（`logs/*.log`、`logs/*.mct`、`logs/expert_profile.json`）；
- **严禁提交**个人本机绝对路径、用户名、主机名、私有代理端口、API Key、Cookie 或真实对话记录；
- 提交前确认：

```bash
git status --ignored
git ls-files
```

## Pull Request 检查清单

- [ ] `ruff check .` 通过
- [ ] `python -m pytest -q` 全绿
- [ ] `.bat` 文件保持 CRLF + UTF-8 无 BOM
- [ ] 文档链接与命令行参数同步更新
- [ ] 未夹带任何权重、二进制、缓存、日志或本机路径
