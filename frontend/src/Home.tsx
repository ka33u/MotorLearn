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
import { Link } from "react-router-dom";
import { Motor } from "./Motor";
import { CourseCard, recent } from "./Courses";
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
  const current = courses
    .filter((c) => c.percent < 100)
    .sort(
      (a, b) =>
        (recent(b).progress.updated || 0) - (recent(a).progress.updated || 0),
    )[0];
  const finished = courses.filter((c) => c.percent === 100);
  const manager = !!me.permissions.length;
  return (
    <>
      <div className="welcome">
        <div className="stack">
          <small>{me.settings.title}</small>
          <h1>你好，{me.name}</h1>
          <p>
            {waiting.length
              ? "还有 " +
                waiting.length +
                " 项培训待完成，最近一项截止于 " +
                date(waiting[0].due)
              : "目前没有待完成的培训任务。"}
          </p>
          <div className="row">
            {current ? (
              <Link className="btn" to={"/learn?course=" + current.id}>
                继续学习
                <ArrowRight />
              </Link>
            ) : (
              <Link className="btn" to="/learn">
                浏览课程
                <ArrowRight />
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
      <Stats
        items={[
          ["累计有效学习", span(learning.data.seconds), Clock3],
          ["已完成课程", finished.length, BookOpenCheck, "#0f9c88"],
          ["待完成培训", waiting.length, ListChecks, "#da8c2c"],
          ["学习笔记", learning.data.notes.length, NotebookPen, "#8261de"],
        ]}
      />
      <div className="dashboard">
        <section>
          <div className="row between">
            <h2>{current ? "继续学习" : "最新课程"}</h2>
            <Link className="link" to="/learn">
              课程中心
              <ChevronRight />
            </Link>
          </div>
          {current || courses[0] ? (
            <CourseCard course={current || courses[0]} />
          ) : (
            <Empty text="收到培训指派后，课程会显示在这里" />
          )}
        </section>
        <section>
          <div className="row between">
            <h2>培训日程</h2>
            <Link to="/tasks" className="link">
              全部任务
              <ChevronRight />
            </Link>
          </div>
          {waiting.length ? (
            waiting.slice(0, 4).map((t) => (
              <Link key={t.id} to="/tasks" className="entry">
                <CalendarDays />
                <div>
                  {t.title}
                  <br />
                  <small>
                    {date(t.due)} 截止 · {t.exams.length} 场考试
                  </small>
                </div>
                <ChevronRight />
              </Link>
            ))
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
      <Title
        title="学习档案"
        desc={me.name + " · " + me.login + " · " + me.roleNames.join("、")}
      />
      <Stats
        items={[
          ["累计有效学习", span(learning.data.seconds), Clock3],
          ["年度目标", me.target_hours + " 小时", GraduationCap],
          ["培训经历", all.length, CalendarDays],
          ["考试记录", exams.length, FileCheck2],
        ]}
      />
      <h2>课程记录</h2>
      <Table
        rows={courses}
        cols={{
          课程: "title",
          版本: (r) => "V" + r.seq,
          进度: (r) => r.percent + "%",
          最近学习: (r) =>
            recent(r).progress.updated
              ? date(recent(r).progress.updated)
              : "尚未开始",
          操作: (r) => (
            <Link className="link" to={"/learn?course=" + r.id}>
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
