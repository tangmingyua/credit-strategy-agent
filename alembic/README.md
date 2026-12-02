# 数据库迁移

策略库的表结构变更用 Alembic 管理。表定义在 `backend/credit_strategy_agent/db/models.py`。

当前修订：

- `0001_initial`：创建 `strategies` 与 `strategy_versions`（含循环外键）

不要把贷款申请样本写入这个数据库。

在仓库根目录、数据库已启动后执行：

```bash
alembic upgrade head
```
