# 测试依赖

测试用 FastAPI `TestClient`，需要 `pytest` 与 `httpx`（不在运行期 requirements 中）：

```bash
.venv/bin/pip install pytest httpx
.venv/bin/python -m pytest tests -q
```
