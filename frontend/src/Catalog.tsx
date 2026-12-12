import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  CheckCircle2,
  ChevronRight,
  FileText,
  Headphones,
  Image,
  Paperclip,
  Play,
  Search,
  Star,
  Video,
} from "lucide-react";
import { api, Empty, run, Title, useData, type Row } from "./ui";
import "./employee.css";

const formats = {
  office: ["Office", FileText],
  pdf: ["PDF", FileText],
  text: ["文本", FileText],
  image: ["图片", Image],
  audio: ["音频", Headphones],
  video: ["视频", Video],
  archive: ["附件", Paperclip],
} as const;
const stages = ["全部", "未开始", "学习中", "已完成"];

// Media loading emits a ready event at 0 s, before the learner presses play.
function activity(unit: Row): number {
  const p = unit.progress;
  if (!p.done && !p.position && !p.seconds && !p.percent) return 0;
  return p.updated || 0;
}
function recent(c: Row): Row {
  return c.units.reduce((latest: Row, u: Row) =>
    activity(u) > activity(latest) ? u : latest,
  );
}
export const lastActivity = (course: Row) => activity(recent(course));

// Course completion counts required units only. Preserve an active reading
// position, otherwise advance in outline order and wrap around skipped units.
export function resume(c: Row, last = recent(c)): Row {
  if (c.percent === 100 || (activity(last) && !last.progress.done)) return last;
  const units: Row[] = c.units;
  const start = last.progress.done ? units.indexOf(last) + 1 : 0;
  for (let i = 0; i < units.length; i++) {
    const u = units[(i + start) % units.length];
    if (u.required && !u.progress.done) return u;
  }
  return last;
}

export function studyUrl(c: Row, unit?: Row, filters?: URLSearchParams) {
  const params = new URLSearchParams(filters);
  params.set("course", String(c.id));
  // Only pin an explicit selection. The player resolves generic links from
  // the latest server history, including changes made on another device.
  if (unit) params.set("unit", String(unit.id));
  else params.delete("unit");
  return "/learn?" + params;
}

export function planCourses(courses: Row[], tasks: Row[]) {
  const deadlines = new Map<number, number>();
  for (const task of tasks) {
    if (task.done) continue;
    for (const c of task.courses) {
      if (!c.done)
        deadlines.set(
          c.id,
          Math.min(deadlines.get(c.id) ?? Infinity, task.due),
        );
    }
  }
  return courses
    .map((course) => {
      const last = recent(course);
      const finished = course.percent === 100;
      const updated = activity(last);
      return {
        course,
        finished,
        updated,
        unit: resume(course, last),
        due: finished ? undefined : deadlines.get(course.id),
        stage: finished ? "已完成" : updated ? "学习中" : "未开始",
        action: finished ? "复习课程" : updated ? "继续学习" : "开始学习",
      };
    })
    .sort(
      (a, b) =>
        Number(a.finished) - Number(b.finished) ||
        Number(b.course.rules.compulsory) - Number(a.course.rules.compulsory) ||
        (a.due ?? Infinity) - (b.due ?? Infinity) ||
        b.updated - a.updated,
    );
}
type Plan = ReturnType<typeof planCourses>[number];

export function Deadline({ due }: { due: number }) {
  const when = new Date(due * 1000);
  const remaining = due * 1000 - Date.now();
  const fmt = when.toLocaleString("zh-CN", {
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    ...(when.getFullYear() === new Date().getFullYear()
      ? {}
      : { year: "numeric" }),
  });
  return (
    <time
      className={remaining < 86400000 ? "due-soon" : ""}
      dateTime={when.toISOString()}
    >
      {remaining < 0 ? "已逾期 · " : ""}
      {fmt} 截止
    </time>
  );
}

function clock(seconds: number) {
  return new Date(seconds * 1000)
    .toISOString()
    .slice(seconds >= 3600 ? 11 : 14, 19);
}
function unitPosition(u: Row) {
  const { position, done } = u.progress;
  const { pages, duration } = u.info;
  if (done) return "已完成";
  if (duration)
    return position
      ? clock(position) + " / " + clock(duration)
      : clock(duration);
  if (pages > 1)
    return position
      ? "第 " + position + " / " + pages + " 页"
      : "共 " + pages + " 页";
  return u.progress.updated ? "学习中" : "未开始";
}
function UnitLine({ unit }: { unit: Row }) {
  const [label, Icon] = formats[unit.kind as keyof typeof formats] || [
    "课件",
    FileText,
  ];
  return (
    <div className="course-unit">
      <small>
        <Icon /> {label} · {unitPosition(unit)}
      </small>
      <strong>{unit.title}</strong>
      {!unit.progress.done &&
        unit.progress.percent > 0 &&
        unit.info.pages > 1 && (
          <small>已读 {unit.progress.read_pages} 页</small>
        )}
      {!unit.progress.done &&
        unit.progress.percent > 0 &&
        unit.info.duration && <small>有效播放 {unit.progress.percent}%</small>}
    </div>
  );
}

export function CourseCard({
  plan,
  matches,
  filters,
}: {
  plan: Plan;
  matches?: Row[];
  filters?: URLSearchParams;
}) {
  const { course: c, due, unit, finished, action } = plan;
  const required = c.units.filter((u: Row) => u.required);
  const done = required.filter((u: Row) => u.progress.done).length;
  return (
    <article className="course-card">
      <div className="row between">
        <span className={"tag" + (c.rules.compulsory ? "" : " elective")}>
          {c.rules.compulsory ? "必修" : "选修"} · {c.rules.difficulty}
        </span>
        {due && (
          <small>
            <Deadline due={due} />
          </small>
        )}
        <button
          className="icon"
          aria-label="收藏"
          aria-pressed={c.favorite}
          title={c.favorite ? "取消收藏" : "收藏课程"}
          onClick={() =>
            run(
              () =>
                api("feedback/" + c.id, {
                  favorite: !c.favorite,
                  rating: c.rating,
                }),
              c.favorite ? "已取消收藏" : "已收藏",
            )
          }
        >
          <Star fill={c.favorite ? "#ffb73a" : "none"} />
        </button>
      </div>
      <div>
        <h2>{c.title}</h2>
        <small>
          {c.teacher} · {c.units.length} 个单元 · {c.rules.minutes} 分钟
        </small>
      </div>
      {c.intro && <p title={c.intro}>{c.intro}</p>}
      {matches && matches.length > 0 && (
        <div className="course-matches">
          <small>匹配单元 · {matches.length}</small>
          {matches.map((u) => (
            <Link key={u.id} to={studyUrl(c, u, filters)}>
              <UnitLine unit={u} />
              <ChevronRight />
            </Link>
          ))}
        </div>
      )}
      <div className="course-progress">
        <div className="row between">
          <small>
            必学单元 {done} / {required.length}
          </small>
          <b>{c.percent}%</b>
        </div>
        <progress aria-label="必学单元完成度" value={c.percent} max="100" />
      </div>
      <div className="course-target">
        <UnitLine unit={unit} />
        <Link
          to={studyUrl(c, undefined, filters)}
          className={"btn " + (finished ? "" : "primary")}
        >
          {finished ? <CheckCircle2 /> : <Play />}
          {action}
        </Link>
      </div>
    </article>
  );
}

const normalize = (text: string) => text.normalize("NFKC").trim().toLowerCase();

export function Catalog({ courses }: { courses: Row[] }) {
  const tasks = useData("tasks");
  const [initial, setLocation] = useSearchParams();
  // BrowserRouter schedules navigation in a transition. Update controlled
  // inputs synchronously so rapid typing and IME composition keep every key.
  const [params, setFilters] = useState(initial);
  function replace(next: URLSearchParams) {
    setFilters(next);
    setLocation(next, { replace: true });
  }
  const query = params.get("q") || "";
  const term = normalize(query);
  const fav = params.has("fav");
  const must = params.has("must");
  const stage = params.get("stage");
  const format = params.get("format");
  const filtered = Boolean(term || fav || must || stage || format);
  function change(key: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    replace(next);
  }
  const rows = planCourses(courses, tasks.data || []).flatMap((plan) => {
    const c = plan.course;
    if (
      (fav && !c.favorite) ||
      (must && !c.rules.compulsory) ||
      (stage && stage !== plan.stage)
    )
      return [];
    const courseHit = [c.title, c.teacher, c.rules.tags].some((t) =>
      normalize(t).includes(term),
    );
    const matches: Row[] = c.units.filter(
      (u: Row) =>
        (!format || u.kind === format) &&
        ((format && courseHit) ||
          (term &&
            [u.title, u.section].some((t) => normalize(t).includes(term)))),
    );
    if (!matches.length && (!courseHit || format)) return [];
    return [{ plan, matches }];
  });
  return (
    <>
      <Title title="课程中心" desc="未完必修课优先，同类课程按截止时间排序" />
      <div className="course-tools">
        <div className="course-search">
          <div>
            <Search />
            <input
              type="search"
              aria-label="搜索课程、单元、讲师或标签"
              placeholder="搜索课程、单元、讲师或标签"
              value={query}
              onChange={(e) => change("q", e.target.value)}
            />
          </div>
          <select
            aria-label="课件类型"
            value={format || ""}
            onChange={(e) => change("format", e.target.value)}
          >
            <option value="">全部类型</option>
            {Object.entries(formats).map(([key, [label]]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
          <button
            className={fav ? "active" : ""}
            aria-pressed={fav}
            onClick={() => change("fav", fav ? "" : "1")}
          >
            <Star />
            我的收藏
          </button>
        </div>
        <div className="row between">
          <div className="row course-stages">
            {stages.map((name, i) => {
              const key = i ? name : "";
              const selected = key === (stage || "");
              return (
                <button
                  key={name}
                  aria-pressed={selected}
                  className={selected ? "active" : ""}
                  onClick={() => change("stage", key)}
                >
                  {name}
                </button>
              );
            })}
          </div>
          <div className="row">
            <label className="check">
              <input
                type="checkbox"
                checked={must}
                onChange={() => change("must", must ? "" : "1")}
              />
              仅看必修
            </label>
            <small role="status">共 {rows.length} 门</small>
            {filtered && (
              <button
                className="link"
                onClick={() => replace(new URLSearchParams())}
              >
                清空筛选
              </button>
            )}
          </div>
        </div>
      </div>
      {rows.length ? (
        <div className="grid">
          {rows.map(({ plan, matches }) => (
            <CourseCard
              key={plan.course.id}
              plan={plan}
              matches={matches}
              filters={params}
            />
          ))}
        </div>
      ) : (
        <section>
          <Empty
            text={
              filtered
                ? "没有匹配的课程，试试其他关键词或清空筛选"
                : "收到培训指派后，课程会显示在这里"
            }
          />
        </section>
      )}
    </>
  );
}
