import os

from sqlalchemy import select

from .auth import add, hasher
from .db import Session
from .models import Grant, Membership, Permission, Role, Setting, User

roles = {
    "超级管理员": "org settings audit teach review assign grade report dept assess",
    "培训管理员": "teach review assign grade report",
    "部门负责人": "dept",
    "内部讲师": "teach",
    "实操考评员": "assess",
    "普通员工": "",
}


def seed():
    with Session.begin() as s:
        if s.scalar(select(User.id).limit(1)):
            return
        pwd = os.environ["BOOTSTRAP_PASSWORD"]
        if len(pwd) < 12:
            raise ValueError("初始化口令至少 12 位")
        user = add(
            s,
            User,
            login=os.getenv("BOOTSTRAP_LOGIN", "admin"),
            name="系统管理员",
            password=hasher.hash(pwd),
        )
        perms = {code: add(s, Permission, code=code) for code in roles["超级管理员"].split()}
        for name, codes in roles.items():
            role = add(s, Role, name=name, builtin=True)
            for code in codes.split():
                add(s, Grant, role=role.id, permission=perms[code].id)
            if name == "超级管理员":
                add(s, Membership, user=user.id, role=role.id)
        add(s, Setting, key="title", value="企业学习培训中心")
        add(s, Setting, key="notice", value="")


if __name__ == "__main__":
    seed()
