import { JourneyLink } from "./Paths";
import { practiceStatus, practiceUrl } from "./PracticeStatus";
import {
  ArrowRight,
  BookOpenCheck,
  CalendarDays,
  Clock3,
  FileCheck2,
  FileStack,
  Users,
  NotebookPen,
  GraduationCap,
  BellRing,
  ListChecks,
  ChevronRight,
} from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { SkillProfile, SkillLink } from "./SkillProfile";
import { Motor } from "./Motor";
import {
  CourseCard,
  Deadline,
  planCourses,
  lastActivity,
  studyUrl,
} from "./Catalog";
import { Stats, Indicators } from "./Reports";
import {
  date,
  Empty,
  span,
  Status,
  Table,
  Title,
  useData,
  useMe,
  type Row,
} from "./ui";
function useStudy() {
  const learning = useData("learning"),
    tasks = useData("tasks");
  const courses: Row[] = learning.data?.courses || [],
    all: Row[] = tasks.data || [];
  const exams: Row[] = all.flatMap((t) =>
    t.exams.flatMap((p: Row) =>
      p.history.map((a: Row) => ({ ...a, task: t.title })),
    ),
  );
  return { learning, tasks, courses, all, exams };
}
export function Home() {
  const me = useMe(),
    { learning, tasks, courses, all } = useStudy();
  if (!learning.data || !tasks.data)
    return (
      <>
        <Status q={learning} />
        <Status q={tasks} />
      </>
    );
  const waiting = all.filter((t) => !t.done).sort((a, b) => a.due - b.due);
  const due = waiting.filter((t) => t.due * 1000 < Date.now() + 86400000);
  const week: Row[] = learning.data.week || [];
  const high = Math.max(...week.map((day) => day.seconds), 1);
  const total = week.reduce((sum, day) => sum + day.seconds, 0);
  const plans = planCourses(courses, all);
  const current = plans.find((p) => !p.finished);
  const finished = plans.filter((p) => p.finished);
  const focus = current || finished[0];
  const inProgress = plans
    .filter((p) => !p.finished && p.updated)
    .sort((a, b) => b.updated - a.updated)[0];
  const manager = !!me.permissions.length;
  return (
    <>
      <div className="welcome learner-welcome">
        <div className="stack">
          <small>{me.settings.title}</small>
          <h1>你好，{me.name}</h1>
          {current ? (
            <div className="learner-next">
              <strong>
                {current.course.rules.compulsory ? "必修" : "选修"} ·{" "}
                {current.course.title}
              </strong>
              <p>
                {current.unit.title}
                {current.due && (
                  <>
                    {" "}
                    · <Deadline due={current.due} />
                  </>
                )}
              </p>
            </div>
          ) : (
            <p>
              {waiting.length
                ? "还有待完成的培训，请查看任务详情。"
                : "目前没有待完成的培训任务。"}
            </p>
          )}
          <div className="row">
            <Link
              className="btn"
              to={
                current
                  ? studyUrl(current.course)
                  : waiting.length
                    ? "/tasks"
                    : "/learn"
              }
            >
              {current
                ? current.action
                : waiting.length
                  ? "查看任务"
                  : "浏览课程"}
              <ArrowRight />
            </Link>
            {current && waiting.length > 0 && (
              <Link to="/tasks">
                {waiting.length} 项待办
                <ChevronRight />
              </Link>
            )}
            {manager && (
              <Link to="/admin">
                进入管理端
                <ChevronRight />
              </Link>
            )}
          </div>
        </div>
        <Motor />
      </div>
      <JourneyLink />
      <SkillLink />
      {(all.length > 0 || total > 0) && (
        <section className="week-study">
          <div>
            <small>近 7 天有效学习</small>
            <h2>{span(total)}</h2>
            <small>
              已学习 {week.filter((d) => d.seconds > 0).length} 天 · 北京时间
            </small>
          </div>
          <div className="week-bars" aria-label="近七天学习时长">
            {week.map((d, i) => (
              <div
                key={d.day}
                title={d.day + " · " + span(d.seconds)}
                aria-label={d.day + " 有效学习 " + span(d.seconds)}
              >
                <div>
                  <i
                    style={{
                      height: d.seconds
                        ? Math.max(7, (d.seconds * 100) / high) + "%"
                        : "0",
                    }}
                  />
                </div>
                <small>{i === 6 ? "今天" : d.day}</small>
              </div>
            ))}
          </div>
          <Link to="/tasks">
            <div>
              <b>
                {due.length
                  ? due.length + " 项临近截止或已逾期"
                  : "查看培训任务"}
              </b>
              <small>
                {due.length
                  ? due[0].title
                  : "尚有 " + waiting.length + " 项待完成"}
              </small>
            </div>
            <ChevronRight />
          </Link>
        </section>
      )}
      <Stats
        items={[
          ["累计有效学习", span(learning.data.seconds), Clock3],
          ["已完成课程", finished.length, BookOpenCheck, "#0f9c88"],
          ["待完成培训", waiting.length, ListChecks, "#da8c2c"],
          ["学习笔记", learning.data.notes.length, NotebookPen, "#8261de"],
        ]}
      />
      <div className="dashboard learner-dashboard">
        <section>
          <div className="row between">
            <h2>{current ? "学习安排" : "课程回顾"}</h2>
            <Link className="link" to="/learn">
              课程中心
              <ChevronRight />
            </Link>
          </div>
          {focus ? (
            <CourseCard plan={focus} />
          ) : (
            <Empty text="收到培训指派后，课程会显示在这里" />
          )}
          {inProgress && inProgress !== current && (
            <Link
              className="entry learner-last"
              to={studyUrl(inProgress.course)}
            >
              <BookOpenCheck />
              <div>
                <small>继续上次学习</small>
                {inProgress.course.title} · {inProgress.unit.title}
              </div>
              <ChevronRight />
            </Link>
          )}
        </section>
        <section>
          <div className="row between">
            <h2>培训待办</h2>
            <Link to="/tasks" className="link">
              全部任务
              <ChevronRight />
            </Link>
          </div>
          {waiting.length ? (
            waiting.slice(0, 4).map((t) => {
              const next = plans.find(
                (p) =>
                  !p.finished &&
                  t.courses.some((c: Row) => c.id === p.course.id),
              );
              const exams = t.exams.filter((e: Row) => !e.passed).length;
              return (
                <Link
                  key={t.id}
                  to={
                    t.practice
                      ? practiceUrl(t.practice)
                      : next
                        ? studyUrl(next.course)
                        : "/tasks"
                  }
                  className="entry"
                >
                  <CalendarDays />
                  <div>
                    <b>{t.title}</b>
                    <small>
                      <Deadline due={t.due} />
                    </small>
                    {next ? (
                      <span>
                        {next.action} · {next.course.title}
                      </span>
                    ) : (
                      <span>
                        {t.practice
                          ? practiceStatus(t.practice)
                          : t.learned && exams
                            ? exams + " 场考试待通过"
                            : "查看任务详情"}
                      </span>
                    )}
                  </div>
                  <ChevronRight />
                </Link>
              );
            })
          ) : (
            <Empty text="暂无待办" />
          )}
        </section>
      </div>
      <section>
        <h2>通知与公告</h2>
        {me.settings.notice && <p>{me.settings.notice}</p>}
        {me.messages.slice(0, 3).map((m: Row) => (
          <div className="row" key={m.id}>
            <BellRing size={16} />
            <span>{m.body}</span>
            <small>{date(m.created)}</small>
          </div>
        ))}
        {!me.settings.notice && !me.messages.length && (
          <small>暂无培训通知</small>
        )}
      </section>
    </>
  );
}
export function Profile() {
  const [params] = useSearchParams();
  const skills = params.get("tab") === "skills";
  const me = useMe();
  if (skills && params.has("certificate")) return <SkillProfile />;
  return (
    <>
      <Title
        title="学习档案"
        desc={me.name + " · " + me.login + " · " + me.roleNames.join("、")}
      />
      <nav className="row record-tabs" aria-label="档案类型">
        <Link aria-current={!skills ? "page" : undefined} to="/profile">
          学习记录
        </Link>
        <Link
          aria-current={skills ? "page" : undefined}
          to="/profile?tab=skills"
        >
          技能与证书
        </Link>
      </nav>
      {skills ? <SkillProfile /> : <LearningRecord />}
    </>
  );
}
function LearningRecord() {
  const me = useMe(),
    { learning, tasks, courses, all, exams } = useStudy();
  if (!learning.data || !tasks.data)
    return (
      <>
        <Status q={learning} />
        <Status q={tasks} />
      </>
    );
  return (
    <>
      <Stats
        items={[
          ["累计有效学习", span(learning.data.seconds), Clock3],
          ["年度目标", me.target_hours + " 小时", GraduationCap],
          ["培训经历", all.length, CalendarDays],
          ["考试记录", exams.length, FileCheck2],
        ]}
      />
      <JourneyLink />
      <h2>课程记录</h2>
      <Table
        rows={courses}
        cols={{
          课程: "title",
          版本: (r) => "V" + r.seq,
          进度: (r) => r.percent + "%",
          最近学习: (r) => {
            const when = lastActivity(r);
            return when ? date(when) : "尚未开始";
          },
          操作: (r) => (
            <Link className="link" to={studyUrl(r)}>
              进入课程
            </Link>
          ),
        }}
      />
      <h2>考试历史</h2>
      <Table
        rows={exams}
        cols={{
          培训: "task",
          试卷: "title",
          次数: "seq",
          开考时间: (r) => date(r.created),
          得分: (r) => r.score ?? "—",
          结果: (r) =>
            r.state === "active"
              ? "答题中"
              : r.state === "grading"
                ? "待阅卷"
                : r.passed
                  ? "通过"
                  : "未通过",
        }}
      />
      {all.some((t) => t.practice) && (
        <>
          <h2>实操记录</h2>
          <Table
            rows={all.filter((t) => t.practice)}
            cols={{
              项目: "title",
              指派时间: (r) => date(r.created),
              本轮结果: (r) => practiceStatus(r.practice),
              历次记录: (r) => (
                <Link className="link" to={practiceUrl(r.practice)}>
                  查看带教与复评
                </Link>
              ),
            }}
          />
        </>
      )}
      <h2>个人笔记</h2>
      <Table
        rows={learning.data.notes}
        cols={{
          单元: "title",
          日期: (r) => date(r.created),
          笔记: (r) => <p style={{ whiteSpace: "pre-wrap" }}>{r.body}</p>,
        }}
      />
    </>
  );
}
export function Admin() {
  const me = useMe(),
    has = (...codes: string[]) => codes.some((k) => me.permissions.includes(k));
  const report = useData(has("report", "dept", "assign") ? "report" : ""),
    files = useData(has("teach", "review") ? "assets" : "", 10000),
    courses = useData(has("teach", "review") ? "courses" : ""),
    grading = useData(has("grade") ? "grading" : ""),
    org = useData(has("org", "assign", "dept", "report") ? "org" : ""),
    health = useData("health", 30000);
  const rows: Row[] = report.data || [],
    departments = Array.from(new Set(rows.map((r) => r.dept)));
  const work = [
    {
      name: "待审核课程",
      path: "/courses",
      count: courses.data?.courses.filter((r: Row) => r.status === "pending")
        .length,
      icon: BookOpenCheck,
    },
    {
      name: "待批阅试卷",
      path: "/grading",
      count: grading.data?.length,
      icon: FileCheck2,
    },
    {
      name: "转换队列",
      path: "/resources",
      count: files.data?.files.filter((r: Row) =>
        ["running", "queued"].includes(r.state),
      ).length,
      icon: FileStack,
    },
    {
      name: "转换失败",
      path: "/resources",
      count: files.data?.files.filter((r: Row) => r.state === "failed").length,
      icon: FileStack,
    },
    {
      name: "在职员工",
      path: "/org",
      count: has("org")
        ? org.data?.users.filter((u: Row) => u.active).length
        : undefined,
      icon: Users,
    },
  ];
  const links = [
    ["org", "组织与人员", "建立部门与员工", "/org"],
    ["teach", "课件资源库", "上传培训资料", "/resources"],
    ["teach", "课程管理", "编排与提审", "/courses"],
    ["teach", "题库与试卷", "创建测验", "/bank"],
    ["assign", "培训管理", "指派任务", "/reports"],
  ].filter(([code]) => has(code));
  return (
    <>
      <Title
        title="管理概览"
        desc={
          me.settings.title +
          " · " +
          (has("report") ? "全公司" : me.roleNames.join("、"))
        }
      >
        <span className="tag">
          {health.data?.ok
            ? "API 与数据库正常"
            : health.error
              ? "服务异常"
              : "检查服务中"}
        </span>
      </Title>
      {[report, files, courses, grading, org].map(
        (q, i) => q.error && <Status q={q} key={i} />,
      )}
      {report.data && <Indicators rows={rows} />}
      {links.length > 0 && (
        <section>
          <h2>培训工作流</h2>
          <div className="shortcuts">
            {links.map(([, name, desc, path], i) => (
              <Link key={path} to={path}>
                <span>{String(i + 1).padStart(2, "0")}</span>
                <div>
                  {name}
                  <small>{desc}</small>
                </div>
                <ChevronRight />
              </Link>
            ))}
          </div>
        </section>
      )}
      <div className="dashboard">
        {report.data && (
          <section>
            <div className="row between">
              <h2>部门培训完成率</h2>
              <Link className="link" to="/reports">
                查看明细
                <ChevronRight />
              </Link>
            </div>
            {departments.length ? (
              departments.map((dept) => {
                const group = rows.filter((r) => r.dept === dept),
                  pct = Math.round(
                    (100 * group.filter((r) => r.done).length) / group.length,
                  );
                return (
                  <div className="stack" key={dept}>
                    <div className="row between">
                      <b>{dept}</b>
                      <small>
                        {group.length} 人次 · {pct}%
                      </small>
                    </div>
                    <progress max={100} value={pct} />
                  </div>
                );
              })
            ) : (
              <Empty text="指派首个培训任务后即可查看部门进度" />
            )}
          </section>
        )}
        <section>
          <h2>待办与资源</h2>
          {work.map(
            ({ path, name, count, icon: Icon }) =>
              count !== undefined && (
                <Link to={path} className="entry" key={name}>
                  <Icon />
                  {name}
                  <div className="spacer" />
                  <b>{count}</b>
                  <ChevronRight />
                </Link>
              ),
          )}
          {!work.some((r) => r.count !== undefined) && (
            <small>暂无可见待办</small>
          )}
        </section>
      </div>
    </>
  );
}
