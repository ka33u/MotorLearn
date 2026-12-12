import { useState } from "react";
import { Link } from "react-router-dom";
import {
  ChevronRight,
  Check,
  LockKeyhole,
  Flag,
  Plus,
  ClipboardList,
  Route,
  CircleCheck,
  GraduationCap,
  ArrowRight,
  CalendarDays,
} from "lucide-react";
import {
  api,
  Checks,
  Dialog,
  Editor,
  Input,
  Select,
  Empty,
  Status,
  Title,
  useData,
  useMe,
  date,
  notify,
  type Row,
} from "./ui";
import "./paths.css";

function Summary({ data, small = false }: { data: Row; small?: boolean }) {
  const done = data.stages.filter((s: Row) => s.status === "done").length;
  const stage = data.stages.find((s: Row) => s.status === "active");
  const pct = Math.round((100 * done) / data.stages.length);
  return (
    <div className={"journey-summary" + (small ? " compact" : "")}>
      <div
        className="journey-ring"
        style={{
          background: `conic-gradient(var(--green) ${pct}%, var(--line) 0)`,
        }}
      >
        <b>{pct}%</b>
      </div>
      <div className="journey-focus">
        <small>
          {data.position} · 已完成 {done} / {data.stages.length} 个阶段
        </small>
        <strong>
          {stage
            ? `L${stage.level} · ${stage.title}`
            : done === data.stages.length
              ? "全部学习阶段已完成"
              : "等待课程更新"}
        </strong>
        {!small && (
          <p>阶段进度按必学课程和阶段考试计算，技能等级由企业另行评定。</p>
        )}
      </div>
      {small && <ChevronRight />}
    </div>
  );
}
export function JourneyLink() {
  const { data } = useData("paths");
  if (!data?.stages.length) return null;
  return (
    <Link
      className="journey-jump"
      to="/path"
      aria-label={"岗位学习地图 · " + data.position}
    >
      <Summary data={data} small />
    </Link>
  );
}
function Timeline({
  stages,
  setup = false,
}: {
  stages: Row[];
  setup?: boolean;
}) {
  return (
    <ol className="journey">
      {stages.map((stage) => {
        const done = !setup && stage.status === "done";
        const locked = !setup && stage.status === "locked";
        const label = done ? "已完成" : locked ? "待解锁" : "学习中";
        const n = stage.courses.filter((c: Row) => c.done).length;
        return (
          <li
            key={stage.id}
            className={done ? "finished" : locked ? "locked" : ""}
          >
            <div className="journey-node">
              {done ? <Check /> : locked ? <LockKeyhole /> : <Flag />}
            </div>
            <section>
              <div className="row between">
                <h2>
                  L{stage.level} · {stage.title}
                </h2>
                <span className="tag">
                  {setup ? `限期 ${stage.days} 天` : label}
                </span>
              </div>
              {stage.goal && <p className="journey-goal">{stage.goal}</p>}
              {!setup && (
                <div className="row journey-meta">
                  <small>
                    <GraduationCap />
                    课程 {n} / {stage.courses.length}
                  </small>
                  {!done && (
                    <small>
                      <CalendarDays />
                      {stage.due
                        ? `截止 ${date(stage.due)}`
                        : `解锁后 ${stage.days} 天`}
                    </small>
                  )}
                </div>
              )}
              <div className="journey-lessons">
                {stage.courses.map((c: Row, i: number) => {
                  const body = (
                    <>
                      <span>
                        {c.done ? (
                          <CircleCheck />
                        ) : (
                          <b>{String(i + 1).padStart(2, "0")}</b>
                        )}
                        {c.title} <small>V{c.seq}</small>
                      </span>
                      {!c.online ? (
                        <small className="danger">课程已下架</small>
                      ) : !locked && !setup ? (
                        <small>
                          {c.done ? "复习" : "进入课程"}
                          <ChevronRight />
                        </small>
                      ) : null}
                    </>
                  );
                  return c.online && !locked && !setup ? (
                    <Link
                      className="journey-item"
                      key={i}
                      to={"/learn?course=" + c.id}
                    >
                      {body}
                    </Link>
                  ) : (
                    <div className="journey-item" key={i}>
                      {body}
                    </div>
                  );
                })}
                {stage.paper && (
                  <div className="journey-item">
                    <span>
                      <ClipboardList />
                      阶段考试 · {stage.paper}
                    </span>
                    {!setup &&
                      !locked &&
                      (stage.passed ? (
                        <small>已通过</small>
                      ) : n === stage.courses.length ? (
                        <Link
                          to={"/tasks#task-" + stage.enrollment}
                          className="link"
                        >
                          参加考试
                          <ArrowRight />
                        </Link>
                      ) : (
                        <small>完成课程后开放</small>
                      ))}
                  </div>
                )}
              </div>
              {locked && (
                <small>
                  {stage.courses.some((c: Row) => !c.online)
                    ? "部分课程已下架，请联系培训管理员。"
                    : "完成前一阶段后自动解锁。"}
                </small>
              )}
            </section>
          </li>
        );
      })}
    </ol>
  );
}
export function MyPath() {
  const q = useData("paths");
  const can = useMe().permissions.includes("assign");
  if (!q.data) return <Status q={q} />;
  return (
    <>
      <Title
        title="岗位学习地图"
        desc="按岗位安排学习顺序，达到要求后自动解锁下一阶段"
      >
        {can && (
          <Link className="btn" to="/paths">
            <Route />
            配置学习地图
          </Link>
        )}
      </Title>
      {q.data.stages.length ? (
        <>
          <Summary data={q.data} />
          <Timeline stages={q.data.stages} />
        </>
      ) : (
        <section>
          <Empty
            text={
              q.data.position
                ? q.data.position + " 暂未设置学习阶段"
                : "分配岗位后即可查看对应学习路线"
            }
          />
        </section>
      )}
    </>
  );
}
export function PathAdmin() {
  const [position, pick] = useState("");
  const [open, edit] = useState(false);
  const q = useData("paths/setup" + (position ? "?position=" + position : ""));
  if (!q.data) return <Status q={q} />;
  const { positions, courses, papers, count, stages, position: name } = q.data;
  const level = stages.length + 1;
  const used = new Set(
    stages.flatMap((s: Row) => s.courses.map((c: Row) => c.id)),
  );
  const choices = courses.filter((c: Row) => !used.has(c.id));
  return (
    <>
      <Title
        title="岗位学习地图"
        desc="先选择岗位，再按晋级顺序添加学习阶段。新入职或转入该岗位的员工将自动匹配。"
      />
      <section className="journey-config">
        <label>
          设置岗位
          <select value={position} onChange={(e) => pick(e.target.value)}>
            <option value="">请选择岗位</option>
            {positions.map((p: Row) => (
              <option value={p.id} key={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
        {position && (
          <small>
            {count} 名在职员工 · {stages.length} 个阶段
          </small>
        )}
        {position && level <= 20 && (
          <button
            className="primary"
            disabled={!choices.length}
            onClick={() => edit(true)}
          >
            <Plus />
            添加 L{level} 阶段
          </button>
        )}
      </section>
      {!positions.length ? (
        <section>
          <Empty text="请先在组织与人员中创建岗位" />
        </section>
      ) : !position ? (
        <section>
          <Empty text="选择岗位后可查看课程顺序和考核要求" />
        </section>
      ) : (
        <>
          {!choices.length && <p>暂无新课程可选，请先在课程管理中发布课程。</p>}
          {stages.length ? (
            <Timeline stages={stages} setup />
          ) : (
            <section>
              <Empty text="从第一阶段开始，添加本岗位的必学课程。" />
            </section>
          )}
        </>
      )}
      {open && (
        <Dialog
          title={name + " · L" + level + " 阶段"}
          close={() => edit(false)}
        >
          <Editor
            label="发布学习阶段"
            save={async (v) => {
              const result = await api("paths", {
                position: +position,
                level,
                title: v.title,
                goal: v.goal,
                days: +v.days,
                courses: (v["courses[]"] || []).map(Number),
                paper: +v.paper || null,
              });
              edit(false);
              notify(`阶段已发布，新增 ${result.assigned} 项学习任务`);
            }}
          >
            <Input
              label="阶段名称"
              name="title"
              maxLength={150}
              placeholder="例如  助理工程师"
            />
            <label>
              能力目标（选填）
              <textarea
                name="goal"
                rows={2}
                maxLength={500}
                placeholder="完成本阶段后，员工应能独立完成哪些工作？"
              />
            </label>
            <Input
              label="解锁后完成天数"
              name="days"
              type="number"
              min={1}
              max={365}
              defaultValue={30}
            />
            <Checks
              title="必学课程（至少一门）"
              name="courses"
              options={choices}
            />
            <Select
              label="阶段考试（选填）"
              name="paper"
              options={papers}
              optional
            />
            <small>
              发布后将为该岗位已达前置条件的在职员工自动下发任务，后续新增员工也将匹配。已发布阶段保留原课程版本，暂不支持修改。
            </small>
          </Editor>
        </Dialog>
      )}
    </>
  );
}
