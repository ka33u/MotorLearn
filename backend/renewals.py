"""Certificate reminders and retraining, independent of HTTP authentication."""

import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, func, or_, select, update

from .models import (
    Attainment,
    Audit,
    Certificate,
    Edition,
    Enrollment,
    Message,
    Plan,
    Renewal,
    Skill,
    Task,
    TaskCourse,
    TaskExam,
    User,
)

DAY = 86400
WINDOW = 30 * DAY
COMPANY_TIME = timezone(timedelta(hours=8))


def warning_start(certificate):
    """External validity is measured from registration when no issue date is available."""
    if certificate.expires is None:
        return None
    return max(
        certificate.created,
        certificate.expires - min(WINDOW, (certificate.expires - certificate.created) / 4),
    )


def _pending(now):
    # Include revoked certificates, exclude rejected applications that never issued one.
    latest = (
        select(func.max(Attainment.id))
        .join(Certificate, Certificate.attainment == Attainment.id)
        .where(~Certificate.external, Certificate.user == Attainment.user)
        .group_by(Attainment.user, Attainment.skill)
        .correlate(None)
    )
    return (
        select(Certificate, Renewal, Skill)
        .outerjoin(Renewal, Renewal.certificate == Certificate.id)
        .outerjoin(Attainment, Attainment.id == Certificate.attainment)
        .outerjoin(Skill, Skill.id == Attainment.skill)
        .where(
            Certificate.revoked.is_(None),
            Certificate.expires <= now + WINDOW,
            Renewal.expired.is_(None),
            or_(Certificate.expires <= now, Renewal.warned.is_(None)),
            or_(
                Certificate.external,
                and_(
                    Attainment.user == Certificate.user,
                    Attainment.id.in_(latest),
                    Attainment.level > 0,
                ),
            ),
        )
    )


def _retrain(s, user, skill, cert, now):
    """A new enrollment carries no prior attempts, even for the same paper."""
    plan = Plan(title=f"复训 · {skill.title}"[:160], kind="技能复训", owner=skill.owner)
    s.add(plan)
    s.flush()
    task = Task(
        plan=plan.id,
        due=now + 30 * DAY,
        audience={"renewal_certificate": cert.id, "renewal_skill": skill.id},
    )
    s.add(task)
    s.flush()
    if skill.edition:
        edition = s.get(Edition, skill.edition, with_for_update=True)
        if edition and edition.status == "published":
            s.add(TaskCourse(task=task.id, edition=edition.id))
    s.add(TaskExam(task=task.id, paper=skill.paper))
    enrollment = Enrollment(task=task.id, user=user.id, dept=user.dept)
    s.add(enrollment)
    s.flush()
    s.add(Audit(action="自动下发技能复训", target=f"证书 {cert.id} / 任务 {task.id}"))
    s.add(
        Message(
            user=skill.owner,
            body=f"《{skill.title}》已下发理论复训，请在培训管理中查看并安排新实操及主管复核。",
        )
    )
    return enrollment.id


def run_due(s, now=None):
    """Process due certificates in the caller's transaction. Safe to retry after rollback."""
    now = time.time() if now is None else now
    counts = {"warned": 0, "expired": 0, "assigned": 0}
    if s.get_bind().dialect.name == "sqlite":
        # SQLite ignores FOR UPDATE. Reserve the writer slot before checking reminder markers.
        s.execute(update(Certificate).where(False).values(created=Certificate.created))
    pending = _pending(now)
    # Lock holders in a consistent order, then re-query under a fresh READ COMMITTED snapshot.
    # A concurrent scan may have created the Renewal row during the lock wait.
    holders = {
        u.id: u
        for u in s.execute(
            select(User.id, User.dept)
            .where(User.active, User.id.in_(pending.with_only_columns(Certificate.user)))
            .order_by(User.id)
            .with_for_update(key_share=True)
        )
    }
    if not holders:
        return counts
    rows = s.execute(
        pending.where(Certificate.user.in_(list(holders)))
        .order_by(Certificate.id)
        .with_for_update(of=Certificate)
        .execution_options(populate_existing=True)
    )
    for cert, reminder, skill in rows:
        if cert.expires > now and now < warning_start(cert):
            continue
        user = holders[cert.user]
        if not reminder:
            reminder = Renewal(certificate=cert.id)
            s.add(reminder)
        label = ("外部资质" if cert.external else "内部证书") + f"《{cert.title}》"
        if cert.expires > now:
            reminder.warned = now
            counts["warned"] += 1
            when = datetime.fromtimestamp(cert.expires, COMPANY_TIME).strftime("%Y-%m-%d %H:%M")
            text = f"{label}将于 {when} 到期，请提前安排续期。"
            action = "证书临期提醒"
        else:
            reminder.expired = now
            counts["expired"] += 1
            action = "证书到期提醒"
            text = f"{label}已到期，请联系培训管理员办理续期。"
            if not cert.external and skill and skill.paper and skill.owner:
                reminder.enrollment = _retrain(s, user, skill, cert, now)
                counts["assigned"] += 1
                text = (
                    f"{label}已到期，请在 30 天内完成培训任务中的理论复训，另需通过新实操和主管复核。"
                )
        s.add(Message(user=user.id, body=text))
        s.add(Audit(action=action, target=f"证书 {cert.id} / 员工 {user.id}"))
    s.flush()
    return counts
