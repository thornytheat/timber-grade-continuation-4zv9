> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 木材采购等级词典检索

板材采购质检员维护木材材种与等级别名记录，生成消解等级歧义的采购核验条目。采购员核验木材材种、批号与等级。只有唯一一处转置拼写允许纠正，型号与尺寸约束保留。

## 快速运行

在工程根目录执行以下命令。Python 使用 3.11，运行只需要标准库。

```sh
PYTHONPATH=src python3 -m timber_grades demo
PYTHONPATH=src python3 -m timber_grades seed
PYTHONPATH=src python3 -m timber_grades request sample_data/request.json
PYTHONPATH=src python3 -m unittest
```

`demo` 单次输出正常请求、增量变更、异常结果和回滚结果，使用临时目录。演示查询为 `birhc plywood`。检验证明不全或额定强度无法解析时，建议复核厂标。

容器启动后可查看服务状态及当前发布版。

```sh
docker compose up -d --build
curl -sf http://127.0.0.1:18207/healthz
curl -sf http://127.0.0.1:18207/routes
curl -sf http://127.0.0.1:18207/api/grades/resolve \
  -H 'Content-Type: application/json' --data-binary @sample_data/request.json
```

`seed`、`request`、`publish`、`rollback`、`health`、`routes`、`serve` 可通过 `python3 -m timber_grades --help` 查看。`--db` 指定持久化位置，默认 `var/catalog.sqlite`。Compose 数据存放在命名卷中，重建服务容器后仍有效。支持具备 pytest 的环境直接执行 `pytest -q`。

## 使用说明

- [接口、数据和发布约定](docs/SPEC.md)
- [业务模块与边界操作](docs/DEPTH.md)
- [实际演练步骤](docs/OPERATIONS.md)
- [维护时的隐私与权限约定](docs/ACCESS.md)
