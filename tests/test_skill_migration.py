"""Exercise the 0001 → 0002 → 0001 path with duplicate legacy skill names."""

import os
import sqlite3
import subprocess
import sys


def test_skill_migration_round_trip(tmp_path):
    db = tmp_path / "legacy.db"
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{db}", STORAGE=str(tmp_path))

    def migrate(*args):
        subprocess.run([sys.executable, "-m", "alembic", *args], env=env, check=True, timeout=30)

    migrate("upgrade", "0001")
    rows = [(11, "核对工单", '["未培训","入门"]'), (23, "核对工单", '["未培训","熟练"]')]
    with sqlite3.connect(db) as conn:
        conn.executemany("insert into skills(id,title,levels,created) values (?,?,?,1)", rows)
        conn.execute("insert into positions(id,name,created) values (1,'测试岗位',1)")
        conn.execute("insert into skill_requirements(position,skill,level,created) values (1,23,1,1)")
    for action, version in [("upgrade", "0002"), ("downgrade", "0001"), ("upgrade", "0002")]:
        migrate(action, version)
        with sqlite3.connect(db) as conn:
            assert conn.execute("select id,title,levels from skills order by id").fetchall() == rows
            assert conn.execute("select skill from skill_requirements").fetchall() == [(23,)]
            assert conn.execute("pragma foreign_key_check").fetchall() == []
            if version == "0002":
                assert conn.execute("select category from skills order by id").fetchall() == [
                    ("通用",),
                    ("历史分类 · 23",),
                ]
    migrate("check")
