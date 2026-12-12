import { Link } from "react-router-dom";
import { practiceStatus } from "./PracticeStatus";
import { useState } from "react";
import { Download, Plus } from "lucide-react";
import {
  api,
  Checks,
  Dialog,
  Editor,
  Input,
  notify,
  run,
  Select,
  span,
  Status,
  Table,
  Title,
  useData,
  useMe,
  type Row,
  date,
} from "./ui";
function Assign({ close, org }: { close: () => void; org: Row }) {
  const q = useData("courses"),
    p = useData("bank");
  const format = (r: Row) => ({ ...r, title: r.title + " · V" + r.seq });
  if (!q.data || !p.data)
    return (
      <>
        <Status q={q} />
        <Status q={p} />
      </>
    );
  return (
    <Editor
      label="确认下发"
      save={async (v) => {
        const ids = (k: string) => (v[k + "[]"] || []).map(Number);
        if (
          !confirm(
            v.everyone
              ? "确认指派给全部在职人员？"
              : "确认向所选对象下发任务？",
          )
        )
          return;
        const data = await api("tasks", {
          title: v.title,
          kind: v.kind,
          due: new Date(v.due).getTime() / 1000,
          courses: ids("courses"),
          papers: ids("papers"),
          everyone: !!v.everyone,
          users: ids("users"),
          positions: ids("positions"),
          departments: ids("departments"),
        });
        close();
        notify("已指派给 " + data.count + " 人");
      }}
    >
      <Input name="title" label="培训名称" />
      <div className="two">
        <label>
          培训类型
          <select name="kind">
            {[
              "专项培训",
              "新员工培训",
              "转岗培训",
              "年度计划",
              "月度计划",
              "新产品培训",
              "新工艺培训",
              "质量改进",
              "周期复训",
            ].map((t) => (
              <option key={t}>{t}</option>
            ))}
          </select>
        </label>
        <Input name="due" type="datetime-local" label="截止时间" />
      </div>
      <Checks
        title="已发布课程"
        name="courses"
        options={q.data.courses
          .filter((r: Row) => r.status === "published")
          .map(format)}
      />
      <Checks title="关联试卷" name="papers" options={p.data.papers} />
      <h3>培训对象</h3>
      <small>按所选范围合并去重，部门自动包含下属班组。</small>
      <label className="check">
        <input type="checkbox" name="everyone" />
        全体在职员工
      </label>
      <Checks title="指定部门" name="departments" options={org.departments} />
      <Checks title="指定岗位" name="positions" options={org.positions} />
      <Checks
        title="指定员工"
        name="users"
        options={org.users
          .filter((u: Row) => u.active)
          .map((u: Row) => ({ ...u, name: u.name + " · " + u.login }))}
      />
    </Editor>
  );
}
export function Stats({ items }: { items: Row[] }) {
  return (
    <div className="stats">
      {items.map(([name, value, Icon, color]: any) => (
        <article className="metric" key={name}>
          <div className="row between">
            <small>{name}</small>
            {Icon && <Icon size={20} color={color || "var(--blue)"} />}
          </div>
          <strong>{value}</strong>
        </article>
      ))}
    </div>
  );
}
export function Indicators({ rows }: { rows: Row[] }) {
  const all = rows.length,
    exams = rows
      .flatMap((r) => r.exams.flatMap((e: Row) => e.history))
      .filter((a) => a.state === "graded");
  const rate = (a: Row[]) =>
    a.length
      ? Math.round(
          (100 * a.filter((r) => r.done || r.passed).length) / a.length,
        ) + "%"
      : "—";
  return (
    <Stats
      items={[
        ["培训人次", all],
        ["培训完成率", rate(rows)],
        ["逾期人次", rows.filter((r) => r.overdue).length],
        ["考试通过率", rate(exams)],
      ]}
    />
  );
}
export function Reports() {
  const me = useMe(),
    assign = me.permissions.includes("assign"),
    org = useData("org"),
    [params, filter] = useState(""),
    [open, set] = useState(false),
    [detail, view] = useState<Row>();
  const q = useData("report?" + params);
  if (!org.data) return <Status q={org} />;
  return (
    <>
      <Title title="培训管理" desc="按指派时间与人员范围查看完成情况">
        <a className="btn" href={"/api/report?" + params + "&excel=true"}>
          <Download />
          导出 Excel
        </a>
        {assign && (
          <Link className="btn" to="/practice">
            实操带教
          </Link>
        )}
        {assign && (
          <button onClick={() => set(true)} className="primary">
            <Plus />
            下发培训
          </button>
        )}
      </Title>
      <section>
        <form
          className="filters"
          onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget),
              p = new URLSearchParams();
            f.forEach((v, k) => {
              if (v)
                p.set(
                  k,
                  ["start", "end"].includes(k)
                    ? String(
                        new Date(String(v) + "T00:00").getTime() / 1000 +
                          (k === "end" ? 86400 : 0),
                      )
                    : String(v),
                );
            });
            filter(p.toString());
          }}
        >
          <Select
            name="dept"
            label="部门"
            options={org.data.departments}
            optional
          />
          <Select
            name="position"
            label="岗位"
            options={org.data.positions}
            optional
          />
          <Select
            name="person"
            label="员工"
            options={org.data.users}
            optional
          />
          <Input label="起始日期" type="date" name="start" required={false} />
          <Input label="结束日期" type="date" name="end" required={false} />
          <button>查询</button>
        </form>
      </section>
      {q.data ? (
        <>
          <Indicators rows={q.data} />
          <Table
            rows={q.data}
            cols={{
              培训任务: "title",
              工号: "login",
              姓名: "name",
              部门: "dept",
              岗位: "position",
              截止: (r) => date(r.due),
              状态: (r) => (
                <span className={r.overdue ? "danger" : "tag"}>
                  {r.done ? "已完成" : r.overdue ? "已逾期" : "进行中"}
                </span>
              ),
              操作: (r) => (
                <div className="row">
                  <button onClick={() => view(r)}>明细</button>
                  {assign && r.can_reopen && (
                    <button
                      onClick={() =>
                        confirm(
                          `为 ${r.name} 重新开放本阶段考试？若次数已用完，追加 1 次。若剩余不足 7 天，延至 7 天后。保留原成绩。`,
                        ) &&
                        run(
                          () => api("paths/" + r.id + "/reopen", {}),
                          "已重新开放考试并通知员工",
                        )
                      }
                    >
                      开放补考
                    </button>
                  )}
                  {assign && !r.done && (
                    <button
                      onClick={() =>
                        confirm("提醒本任务全部未完成人员？") &&
                        run(
                          () => api("tasks/" + r.task + "/remind", {}),
                          "已发送站内提醒",
                        )
                      }
                    >
                      催办
                    </button>
                  )}
                </div>
              ),
            }}
          />
        </>
      ) : (
        <Status q={q} />
      )}
      {open && (
        <Dialog title="下发培训" close={() => set(false)}>
          <Assign close={() => set(false)} org={org.data} />
        </Dialog>
      )}
      {detail && (
        <Dialog
          title={detail.title + " · " + detail.name}
          close={() => view(undefined)}
        >
          <div className="stack">
            {detail.practice ? (
              <p>实操进度　{practiceStatus(detail.practice)}</p>
            ) : (
              <small>关联课程累计学习 {span(detail.seconds)}</small>
            )}
            {detail.courses.map((c: Row) => (
              <p key={c.id}>
                {c.title}　{c.done ? "已完成" : "未完成"}
              </p>
            ))}
            {detail.exams.map((p: Row) => (
              <p key={p.id}>
                {p.title}　
                {p.history
                  .map((a: Row) =>
                    a.score === null ? "未出分" : a.score + " 分",
                  )
                  .join("、") || "未作答"}
              </p>
            ))}
          </div>
        </Dialog>
      )}
    </>
  );
}
