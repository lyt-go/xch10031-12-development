"""Durable module records; a write transaction holds its snapshot through validation."""

from contextlib import closing, contextmanager
from contextvars import ContextVar
import json
import os
from pathlib import Path
import sqlite3

from app.seed import APPROVAL_LEDGER_SEED, SEED_ROWS

# 审批台账存独立表：不计入 18 个业务模块的总览，但和业务模块同库同事务。
LEDGER_NAMES = set(APPROVAL_LEDGER_SEED)
_TABLE_FOR = {name: "ledger" for name in LEDGER_NAMES}


class Store:
    def __init__(self):
        self.path = Path(os.environ.get("WORKBENCH_DB", "runtime/workbench.sqlite3"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.active = ContextVar("workbench_transaction", default=None)
        with closing(self.connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS modules (name TEXT PRIMARY KEY, records TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS ledger (name TEXT PRIMARY KEY, records TEXT NOT NULL)"
            )
            db.executemany(
                "INSERT OR IGNORE INTO modules VALUES (?,?)",
                [
                    (name, json.dumps(rows, ensure_ascii=False))
                    for name, rows in SEED_ROWS.items()
                ],
            )
            db.executemany(
                "INSERT OR IGNORE INTO ledger VALUES (?,?)",
                [
                    (name, json.dumps(rows, ensure_ascii=False))
                    for name, rows in APPROVAL_LEDGER_SEED.items()
                ],
            )

    def connect(self):
        return sqlite3.connect(self.path, timeout=10)

    @staticmethod
    def _table(module):
        return _TABLE_FOR.get(module, "modules")

    @contextmanager
    def edit(self, *modules):
        """一个写事务可以同时锁定多个业务模块和审批台账，校验与写入彼此一致。

        被锁定的记录列表直接由调用方持有并原地修改；改动在事务提交时落库。
        """
        names = list(modules)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            records = {name: self.read(db, name) for name in names}
            token = self.active.set((db, records))
            buffers = {name: records[name] for name in names}
            try:
                yield buffers
                for name, recs in records.items():
                    db.execute(
                        f"UPDATE {self._table(name)} SET records=? WHERE name=?",
                        (json.dumps(recs, ensure_ascii=False), name),
                    )
            finally:
                self.active.reset(token)

    @staticmethod
    def read(db, module):
        row = db.execute(
            f"SELECT records FROM {Store._table(module)} WHERE name=?", (module,)
        ).fetchone()
        return json.loads(row[0]) if row else []

    def module_names(self):
        return sorted(SEED_ROWS)

    def rows(self, module):
        active = self.active.get()
        if active:
            db, records = active
            if module in records:
                return records[module]
            return self.read(db, module)
        with closing(self.connect()) as db:
            return self.read(db, module)

    def find(self, module, entry_id):
        return next((row for row in self.rows(module) if row["id"] == entry_id), None)

    def overview(self):
        with closing(self.connect()) as db:
            modules = []
            for key, encoded in db.execute(
                "SELECT name, records FROM modules ORDER BY name"
            ):
                rows = json.loads(encoded)
                modules.append(
                    dict(
                        name=key,
                        created=len(rows),
                        pending=sum(bool(r.get("pending")) for r in rows),
                        abnormal=sum(bool(r.get("abnormal")) for r in rows),
                    )
                )
        cards = [{"label": "业务模块", "value": len(modules)}]
        for field, label in [
            ("created", "记录总数"),
            ("pending", "待处理"),
            ("abnormal", "异常量"),
        ]:
            cards.append({"label": label, "value": sum(row[field] for row in modules)})
        return {"cards": cards, "modules": modules}


store = Store()
