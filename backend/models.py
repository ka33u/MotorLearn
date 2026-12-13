import time

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.orm import mapped_column as col


class Base(DeclarativeBase):
    pass


def fk(table, optional=False):
    return col(ForeignKey(table + ".id", ondelete="RESTRICT"), nullable=optional, index=True)


def txt(default=""):
    return col(Text, nullable=False, default=default)


def name():
    return col(String(160), nullable=False)


def num(default=0):
    return col(Integer, nullable=False, default=default)


def flag(default=False):
    return col(Boolean, nullable=False, default=default)


def obj(default=dict):
    return col(JSON, nullable=False, default=default)


def stamp():
    return col(Float, nullable=False, default=time.time, index=True)


class Row(Base):
    __abstract__ = True
    id = col(Integer, primary_key=True)
    created = stamp()


class Department(Row):
    __tablename__ = "departments"
    name = name()
    parent = fk("departments", True)
    __table_args__ = (UniqueConstraint("name", "parent"),)


class Position(Row):
    __tablename__ = "positions"
    name = col(String(160), unique=True, nullable=False)


class Role(Row):
    __tablename__ = "roles"
    name = col(String(160), unique=True, nullable=False)
    builtin = flag()


class Permission(Row):
    __tablename__ = "permissions"
    code = col(String(60), unique=True, nullable=False)


class Grant(Row):
    __tablename__ = "role_permissions"
    role = fk("roles")
    permission = fk("permissions")
    __table_args__ = (UniqueConstraint("role", "permission"),)


class User(Row):
    __tablename__ = "users"
    login = col(String(64), unique=True, nullable=False)
    name = name()
    password = txt()
    dept = fk("departments", True)
    position = fk("positions", True)
    active = flag(True)
    target_hours = num(40)


class Membership(Row):
    __tablename__ = "user_roles"
    user = fk("users")
    role = fk("roles")
    __table_args__ = (UniqueConstraint("user", "role"),)


class Login(Row):
    __tablename__ = "sessions"
    user = fk("users")
    token = col(String(64), unique=True, nullable=False)
    expires = col(Float, nullable=False)


class Audit(Row):
    __tablename__ = "audit"
    actor = fk("users", True)
    action = col(String(80), index=True, nullable=False)
    target = txt()
    ip = txt()
    __table_args__ = (Index("login_rate", "ip", "action", "created"),)


class Setting(Row):
    __tablename__ = "settings"
    key = col(String(64), unique=True, nullable=False)
    value = txt()


class Message(Row):
    __tablename__ = "messages"
    user = fk("users")
    body = txt()
    read = flag()


class Review(Row):
    __tablename__ = "reviews"
    actor = fk("users")
    entity = name()
    ref = num()
    decision = txt()
    remark = txt()


class Folder(Row):
    __tablename__ = "folders"
    parent = fk("folders", True)
    name = name()
    owner = fk("users")


class Asset(Row):
    __tablename__ = "assets"
    owner = fk("users")
    name = name()
    folder = fk("folders", True)
    tags = txt()
    downloadable = flag()


class Upload(Row):
    __tablename__ = "uploads"
    owner = fk("users")
    asset = fk("assets", True)
    filename = name()
    digest = txt()
    size = col(Float, nullable=False)
    received = col(Float, default=0, nullable=False)
    version = fk("file_versions", True)


class FileVersion(Row):
    __tablename__ = "file_versions"
    asset = fk("assets")
    seq = num()
    filename = name()
    digest = col(String(64), index=True, nullable=False)
    size = col(Float, nullable=False)
    kind = txt()
    info = obj()
    # Media segments and course lists never need the extracted text or caption payload.
    content = col(Text, nullable=False, default="", deferred=True)
    approved = flag()
    __table_args__ = (UniqueConstraint("asset", "seq"), UniqueConstraint("asset", "digest"))


class Job(Row):
    __tablename__ = "jobs"
    version = fk("file_versions")
    status = col(String(32), nullable=False, default="queued", index=True)
    progress = num()
    attempts = num()
    updated = stamp()
    error = txt()
    __table_args__ = (
        UniqueConstraint("version"),
        CheckConstraint("progress BETWEEN 0 AND 100"),
    )


class Category(Row):
    __tablename__ = "categories"
    name = name()
    parent = fk("categories", True)


class Course(Row):
    __tablename__ = "courses"
    owner = fk("users")
    category = fk("categories", True)
    prerequisite = fk("courses", True)


class Edition(Row):
    __tablename__ = "course_versions"
    course = fk("courses")
    seq = num()
    title = name()
    intro = txt()
    status = col(String(32), default="draft", index=True, nullable=False)
    rules = obj()
    __table_args__ = (UniqueConstraint("course", "seq"),)


class Chapter(Row):
    __tablename__ = "chapters"
    edition = fk("course_versions")
    seq = num()
    title = name()
    __table_args__ = (UniqueConstraint("edition", "seq"),)


class Unit(Row):
    __tablename__ = "units"
    chapter = fk("chapters")
    title = name()
    seq = num()
    version = fk("file_versions")
    required = flag(True)
    __table_args__ = (UniqueConstraint("chapter", "seq"),)


class Progress(Row):
    __tablename__ = "progress"
    user = fk("users")
    unit = fk("units")
    seconds = col(Float, default=0, nullable=False)
    position = col(Float, default=0, nullable=False)
    covered = obj(list)
    done = flag()
    updated = stamp()
    __table_args__ = (UniqueConstraint("user", "unit"),)


class Event(Row):
    __tablename__ = "learning_events"
    progress = fk("progress")
    nonce = name()
    seconds = col(Float, nullable=False)
    __table_args__ = (UniqueConstraint("progress", "nonce"),)


class Note(Row):
    __tablename__ = "notes"
    user = fk("users")
    unit = fk("units")
    body = txt()


class Feedback(Row):
    __tablename__ = "course_feedback"
    user = fk("users")
    edition = fk("course_versions")
    favorite = flag()
    rating = num()
    __table_args__ = (UniqueConstraint("user", "edition"),)


class Plan(Row):
    __tablename__ = "plans"
    title = name()
    kind = txt()
    owner = fk("users")


class Task(Row):
    __tablename__ = "tasks"
    plan = fk("plans")
    due = col(Float, nullable=False, index=True)
    audience = obj()


class TaskCourse(Row):
    __tablename__ = "task_courses"
    task = fk("tasks")
    edition = fk("course_versions")
    __table_args__ = (UniqueConstraint("task", "edition"),)


class Enrollment(Row):
    __tablename__ = "enrollments"
    user = fk("users")
    task = fk("tasks")
    dept = fk("departments", True)
    __table_args__ = (UniqueConstraint("user", "task"),)


class Bank(Row):
    __tablename__ = "banks"
    title = name()
    owner = fk("users")


class Question(Row):
    __tablename__ = "questions"
    bank = fk("banks")
    kind = txt()
    prompt = txt()
    options = obj(list)
    answer = obj(list)
    explanation = txt()
    level = num(1)
    topic = txt()
    previous = fk("questions", True)


class Paper(Row):
    __tablename__ = "papers"
    title = name()
    owner = fk("users")
    minutes = num(30)
    passing = num(60)
    tries = num(2)
    shuffle = flag()
    draw = num()


class Item(Row):
    __tablename__ = "paper_items"
    paper = fk("papers")
    question = fk("questions")
    __table_args__ = (UniqueConstraint("paper", "question"),)


class TaskExam(Row):
    __tablename__ = "task_exams"
    task = fk("tasks")
    paper = fk("papers")
    __table_args__ = (UniqueConstraint("task", "paper"),)


class Attempt(Row):
    __tablename__ = "attempts"
    enrollment = fk("enrollments")
    paper = fk("papers")
    seq = num()
    snapshot = obj()
    deadline = col(Float, nullable=False, index=True)
    state = col(String(32), index=True, nullable=False, default="active")
    score = col(Float)
    switches = num()
    submitted = col(Float)
    __table_args__ = (UniqueConstraint("enrollment", "paper", "seq"),)


class Answer(Row):
    __tablename__ = "answers"
    attempt = fk("attempts")
    question = fk("questions")
    value = obj(list)
    points = col(Float)
    grader = fk("users", True)
    __table_args__ = (UniqueConstraint("attempt", "question"),)


class Project(Row):
    __tablename__ = "practical_projects"
    title = name()
    rubric = obj(list)
    owner = fk("users")


class Practice(Row):
    __tablename__ = "practical_assignments"
    enrollment = fk("enrollments")
    project = fk("practical_projects")
    mentor = fk("users")
    assessor = fk("users")


class Submission(Row):
    __tablename__ = "practical_submissions"
    practice = fk("practical_assignments")
    evidence = obj(list)
    status = txt("submitted")
    mentor_note = txt()


class Grade(Row):
    __tablename__ = "practical_scores"
    submission = fk("practical_submissions")
    assessor = fk("users")
    scores = obj()
    veto = flag()


class PathStage(Row):
    __tablename__ = "learning_map"
    position = fk("positions")
    level = num()
    title = name()
    requirements = obj()
    __table_args__ = (UniqueConstraint("position", "level"),)


class Skill(Row):
    __tablename__ = "skills"
    title = name()
    levels = obj(list)
    category = col(String(160), nullable=False, default="通用")
    paper = col(ForeignKey("papers.id"), nullable=True, index=True)
    project = col(ForeignKey("practical_projects.id"), nullable=True, index=True)
    edition = col(ForeignKey("course_versions.id"), nullable=True, index=True)
    owner = col(ForeignKey("users.id"), nullable=True, index=True)
    days = num(365)
    __table_args__ = (Index("skill_category_title", "category", "title", unique=True),)


class Requirement(Row):
    __tablename__ = "skill_requirements"
    position = fk("positions")
    skill = fk("skills")
    level = num()
    __table_args__ = (UniqueConstraint("position", "skill"),)


class Attainment(Row):
    __tablename__ = "skill_history"
    user = fk("users")
    skill = fk("skills")
    level = num()
    supervisor = fk("users")
    evidence = obj()


class Certificate(Row):
    __tablename__ = "certificates"
    user = fk("users")
    attainment = fk("skill_history", True)
    external = flag()
    title = name()
    serial = col(String(100), unique=True, nullable=False)
    expires = col(Float)
    issuer = txt()
    revoked = col(Float)
    reason = txt()


class Renewal(Row):
    __tablename__ = "renewals"
    certificate = fk("certificates")
    enrollment = fk("enrollments", True)
    warned = col(Float)
    expired = col(Float)
    __table_args__ = (UniqueConstraint("certificate"), UniqueConstraint("enrollment"))


class Article(Row):
    __tablename__ = "knowledge"
    owner = fk("users")
    title = name()
    version = fk("file_versions", True)
    course = fk("courses", True)
    dept = fk("departments", True)
    external_ref = txt()
    tags = txt()
    body = txt()
