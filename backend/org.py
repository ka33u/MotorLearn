from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import delete, select

from .auth import (
    DB,
    Actor,
    Form,
    Label,
    add,
    allow,
    audit,
    fields,
    get,
    hasher,
    profile,
    require,
    subtree,
)
from .models import (
    Audit,
    Department,
    Grant,
    Login,
    Membership,
    Permission,
    Position,
    Role,
    Setting,
    User,
)
from .paths import advance

router = APIRouter(prefix="/api")


@router.get("/org")
def org(s: DB, u: Actor):
    allow(u, "org", "assign", "dept", "report")
    full = bool({"org", "assign", "report"} & u.perms)
    scope = subtree(s, [u.dept]) if u.dept else set()
    people = select(User).order_by(User.id)
    depts = select(Department).order_by(Department.id)
    if not full:
        people = people.where(User.dept.in_(scope))
        depts = depts.where(Department.id.in_(scope))
    data = {
        "users": [profile(s, p) for p in s.scalars(people)],
        "departments": [fields(d, "name", "parent") for d in s.scalars(depts)],
        "positions": [fields(p, "name") for p in s.scalars(select(Position))],
    }
    if "org" in u.perms:
        data["roles"] = [
            {
                **fields(r, "name", "builtin"),
                "permissions": list(
                    s.scalars(
                        select(Permission.code)
                        .join(Grant, Grant.permission == Permission.id)
                        .where(Grant.role == r.id)
                    )
                ),
            }
            for r in s.scalars(select(Role).order_by(Role.id))
        ]
    return data


class Named(Form):
    name: Label


class Dept(Named):
    parent: int | None = None


@router.post("/departments")
def department(s: DB, u: Actor, body: Dept):
    allow(u, "org")
    if body.parent is not None:
        get(s, Department, body.parent)
    require(not s.scalar(select(Department.id).filter_by(**body.model_dump())), "部门已存在", 409)
    row = add(s, Department, **body.model_dump())
    audit(s, u, "新增部门", row.id)
    return {"id": row.id}


@router.post("/positions")
def position(s: DB, u: Actor, body: Named):
    allow(u, "org")
    row = add(s, Position, name=body.name)
    audit(s, u, "新增岗位", row.id)
    return {"id": row.id}


class Custom(Named):
    permissions: list[str]


@router.post("/roles")
def role(s: DB, u: Actor, body: Custom):
    allow(u, "org")
    require(set(body.permissions) <= u.perms)
    row = add(s, Role, name=body.name)
    for code in set(body.permissions):
        add(
            s,
            Grant,
            role=row.id,
            permission=s.scalar(select(Permission.id).where(Permission.code == code)),
        )
    audit(s, u, "新增角色", row.id)
    return {"id": row.id}


class Employee(Named):
    login: str = Field(pattern=r"^[a-zA-Z0-9_.-]{1,64}$")
    password: str = Field(default="", max_length=256)
    dept: int
    position: int
    roles: list[int] = Field(min_length=1)
    active: bool = True
    target_hours: int = Field(default=40, ge=0, le=8760)


@router.post("/users")
@router.put("/users/{uid}")
def employee(s: DB, u: Actor, body: Employee, uid: int | None = None):
    allow(u, "org")
    require(uid != u.id, "不能在此修改本人", 409)
    get(s, Department, body.dept)
    get(s, Position, body.position, True)
    data = body.model_dump(exclude={"roles", "password"})
    if body.password or not uid:
        require(len(body.password) >= 10, "密码须至少 10 位", 422)
        data["password"] = hasher.hash(body.password)
    if uid:
        row = get(s, User, uid, True)
        for key, value in data.items():
            setattr(row, key, value)
        s.execute(delete(Membership).where(Membership.user == uid))
        s.execute(delete(Login).where(Login.user == uid))
    else:
        row = add(s, User, **data)
    for rid in set(body.roles):
        get(s, Role, rid)
        add(s, Membership, user=row.id, role=rid)
    advance(s, row)
    audit(s, u, "变更员工" if uid else "新增员工", row.id)
    return {"id": row.id}


class Settings(Form):
    title: Label
    notice: str = Field(max_length=1000)


@router.post("/settings")
def settings(s: DB, u: Actor, body: Settings):
    allow(u, "settings")
    for k, v in body.model_dump().items():
        s.scalar(select(Setting).where(Setting.key == k)).value = v
    audit(s, u, "更新系统设置")


@router.get("/audit")
def logs(s: DB, u: Actor):
    allow(u, "audit")
    return [
        fields(a, "actor", "action", "target", "ip")
        for a in s.scalars(select(Audit).order_by(Audit.id.desc()).limit(500))
    ]
