import hashlib
import os
import secrets
import time
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .db import db
from .models import (
    Audit,
    Department,
    Grant,
    Login,
    Membership,
    Message,
    Permission,
    Role,
    Setting,
    User,
)

router = APIRouter(prefix="/api")
DB = Annotated[Session, Depends(db, scope="function")]
hasher = PasswordHasher()
dummy = hasher.hash(secrets.token_urlsafe(36))
Label = Annotated[str, Field(min_length=1, max_length=150)]


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def require(condition, detail="没有操作权限", code=403):
    if not condition:
        raise HTTPException(code, detail)


def get(s, model, pk, lock=False):
    row = s.get(model, pk, with_for_update=lock)
    require(row is not None, "记录不存在", 404)
    return row


def add(s, model, **kwargs):
    row = model(**kwargs)
    s.add(row)
    s.flush()
    return row


def fields(row, *keys):
    return {key: getattr(row, key) for key in ("id", "created", *keys)}


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def audit(s, user, action, target="", ip=""):
    s.add(Audit(actor=user.id if user else None, action=action, target=str(target), ip=ip))


def permissions(s, user):
    return set(
        s.scalars(
            select(Permission.code)
            .join(Grant, Permission.id == Grant.permission)
            .join(Membership, Grant.role == Membership.role)
            .where(Membership.user == user.id)
        )
    )


def current(request: Request, s: DB):
    token = request.cookies.get("ml", "")
    user = s.scalar(
        select(User)
        .join(Login, User.id == Login.user)
        .where(Login.token == digest(token), Login.expires > time.time(), User.active)
    )
    require(user, "请登录或重新登录", 401)
    user.perms = permissions(s, user)
    user.session = digest(token)
    return user


Actor = Annotated[User, Depends(current, scope="function")]


def allow(u, *codes):
    require(u.perms.intersection(codes))


def subtree(s, parents):
    ids = set(parents)
    edges = s.execute(select(Department.id, Department.parent)).all()
    while True:
        prior = len(ids)
        ids.update(child for child, parent in edges if parent in ids)
        if prior == len(ids):
            return ids


def profile(s, u):
    roles = s.scalars(
        select(Role).join(Membership, Role.id == Membership.role).where(Membership.user == u.id)
    ).all()
    return {
        **fields(u, "login", "name", "dept", "position", "active", "target_hours"),
        "roles": [r.id for r in roles],
        "roleNames": [r.name for r in roles],
    }


class Credentials(BaseModel):
    login: Annotated[str, Field(min_length=1, max_length=64)]
    password: Annotated[str, Field(min_length=1, max_length=256)]


@router.post("/login")
def login(s: DB, body: Credentials, request: Request, response: Response):
    ip = (
        request.headers.get("x-forwarded-for", "").split(",")[-1].strip()
        if os.getenv("TRUST_PROXY") == "true"
        else ""
    ) or request.client.host
    account = body.login.strip()
    recent = (
        select(func.count())
        .select_from(Audit)
        .where(Audit.action == "登录失败", Audit.created > time.time() - 300)
    )
    require(
        s.scalar(recent.where(Audit.ip == ip)) < 25
        and s.scalar(recent.where(Audit.target == account)) < 6,
        "尝试过多，请五分钟后重试",
        429,
    )
    u = s.scalar(select(User).where(User.login == account))
    try:
        valid = hasher.verify(u.password if u else dummy, body.password)
    except VerificationError:
        valid = False
    if not (valid and u and u.active):
        audit(s, None, "登录失败", account, ip)
        return JSONResponse({"detail": "工号或密码错误，或账号已停用"}, status_code=401)
    token = secrets.token_urlsafe(40)
    s.execute(delete(Login).where(Login.expires < time.time()))
    add(s, Login, user=u.id, token=digest(token), expires=time.time() + 43200)
    response.set_cookie(
        "ml",
        token,
        httponly=True,
        samesite="strict",
        secure=os.getenv("COOKIE_SECURE") == "true",
        max_age=43200,
    )
    audit(s, u, "登录", u.login, ip)
    return {"id": u.id}


@router.post("/logout")
def logout(s: DB, u: Actor, response: Response):
    s.execute(delete(Login).where(Login.token == u.session))
    response.delete_cookie("ml")
    audit(s, u, "退出")


class Password(BaseModel):
    old: str = Field(max_length=256)
    new: str = Field(min_length=10, max_length=256)


@router.post("/password")
def change_password(s: DB, u: Actor, body: Password):
    try:
        hasher.verify(u.password, body.old)
    except VerificationError:
        raise HTTPException(403, "原密码有误") from None
    u.password = hasher.hash(body.new)
    s.execute(delete(Login).where(Login.user == u.id, Login.token != u.session))
    audit(s, u, "本人修改密码")


@router.get("/me")
def me(s: DB, u: Actor):
    return {
        **profile(s, u),
        "permissions": sorted(u.perms),
        "settings": dict(s.execute(select(Setting.key, Setting.value)).all()),
        "messages": [
            fields(m, "body", "read")
            for m in s.scalars(
                select(Message).where(Message.user == u.id).order_by(Message.id.desc()).limit(50)
            )
        ],
    }


@router.post("/read")
def read(s: DB, u: Actor):
    for m in s.scalars(select(Message).where(Message.user == u.id, ~Message.read)):
        m.read = True
