import { useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  CalendarDays,
  ClipboardList,
  Plus,
  RefreshCw,
  Send,
  Trash2,
} from "lucide-react";
import {
  api,
  date,
  Dialog,
  Editor,
  Empty,
  Input,
  notify,
  type Row,
  Status,
  Title,
  useData,
  useMe,
} from "./ui";
import "./practice.css";

const stages = {
  assigned: "待提交",
  submitted: "待导师评价",
  reviewed: "待考评",
  rework: "返工中",
  passed: "已通过",
};
type Step = { title: string; critical: boolean };
type Project = { id: number; title: string; steps: Step[] };
type Person = { id: number; name: string };
type Submission = {
  id: number;
  created: number;
  record: string;
  note: string;
  status: Exclude<keyof typeof stages, "assigned">;
  mentor_note: string;
  grade: null | {
    scores: number[];
    total: number;
    comment: string;
    veto: boolean;
  };
};
type Item = {
  id: number;
  project: Project;
  learner: Person;
  mentor: Person;
  assessor: Person;
  due: number;
  created: number;
  status: keyof typeof stages;
  history: Submission[];
};
type Data = {
  can_assign: boolean;
  projects: Project[];
  items: Item[];
  people: (Person & { login: string; teach: boolean; assess: boolean })[];
};
const rules = "每项 0–100 分，平均分达到 80 分且所有关键项不低于 60 分才通过。";
type Close = { close: () => void };

function Template({ close }: Close) {
  const [keys, setKeys] = useState([1]),
    next = useRef(2);
  return (
    <Dialog title="新建评分模板" close={close}>
      <Editor
        label="保存模板"
        save={async (v) => {
          const steps = keys.map((k) => ({
            title: v["step" + k].trim(),
            critical: !!v["critical" + k],
          }));
          if (new Set(steps.map((s) => s.title)).size !== steps.length)
            throw new Error("同一模板中的步骤名称不能重复");
          await api("practice/projects", { title: v.title, steps });
          close();
          notify("模板已保存，可多次用于指派");
        }}
      >
        <Input
          label="实操项目名称"
          name="title"
          maxLength={150}
          placeholder="例如电机铭牌核对"
        />
        <small>按操作顺序列出步骤及评分标准。{rules}</small>
        {keys.map((k, i) => (
          <div className="practice-step-edit" key={k}>
            <Input
              name={"step" + k}
              label={"步骤 " + (i + 1)}
              maxLength={150}
              placeholder="填写操作要求和达标标准"
            />
            <label className="check">
              <input
                type="checkbox"
                name={"critical" + k}
                aria-label={"步骤 " + (i + 1) + " 设为关键项"}
              />
              关键项
            </label>
            <button
              type="button"
              className="icon"
              disabled={keys.length === 1}
              aria-label={"删除步骤 " + (i + 1)}
              onClick={() => setKeys(keys.filter((key) => key !== k))}
            >
              <Trash2 />
            </button>
          </div>
        ))}
        <button
          type="button"
          disabled={keys.length >= 20}
          onClick={() => setKeys([...keys, next.current++])}
        >
          <Plus />
          添加步骤（{keys.length}/20）
        </button>
      </Editor>
    </Dialog>
  );
}

function Steps({ project, scores }: { project: Project; scores?: number[] }) {
  return (
    <ol className="practice-steps">
      {project.steps.map((s, i) => (
        <li key={i}>
          <span>
            {s.title}{" "}
            {s.critical && <b className="practice-critical">关键项</b>}
          </span>
          {scores && (
            <strong className={s.critical && scores[i] < 60 ? "danger" : ""}>
              {scores[i]} 分
            </strong>
          )}
        </li>
      ))}
    </ol>
  );
}

function Assign({ data, close }: { data: Data } & Close) {
  const [pid, setPid] = useState(data.projects[0].id);
  const [roles, setRoles] = useState({ learner: 0, mentor: 0, assessor: 0 });
  const project = data.projects.find((p) => p.id === pid)!;
  const labels = { learner: "学员", mentor: "导师", assessor: "考评员" };
  return (
    <Dialog title="指派实操任务" close={close}>
      <Editor
        label="确认下发"
        save={async (v) => {
          const due = new Date(v.due).getTime() / 1000;
          if (due <= Date.now() / 1000)
            throw new Error("截止时间须晚于当前时间");
          await api("practice/assign", { project: pid, ...roles, due });
          close();
          notify("实操任务已下发");
        }}
      >
        <label>
          评分模板
          <select value={pid} onChange={(e) => setPid(+e.target.value)}>
            {data.projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title} · #{p.id}
              </option>
            ))}
          </select>
        </label>
        <Steps project={project} />
        <small>
          三人须各不相同。导师需有授课权限，考评员需有实操考评权限。
        </small>
        {(["learner", "mentor", "assessor"] as const).map((role) => {
          const options = data.people.filter(
            (u) =>
              role === "learner" || (role === "mentor" ? u.teach : u.assess),
          );
          return (
            <label key={role}>
              {labels[role]}
              <select
                required
                value={roles[role] || ""}
                onChange={(e) =>
                  setRoles({ ...roles, [role]: +e.target.value })
                }
              >
                <option value="">
                  {options.length ? "请选择" : "暂无符合权限的人员"}
                </option>
                {options.map((u) => (
                  <option
                    key={u.id}
                    value={u.id}
                    disabled={
                      u.id !== roles[role] &&
                      Object.values(roles).includes(u.id)
                    }
                  >
                    {u.name} · {u.login}
                  </option>
                ))}
              </select>
            </label>
          );
        })}
        <Input name="due" label="截止时间" type="datetime-local" />
      </Editor>
    </Dialog>
  );
}

function action(item: Item, { id: uid, permissions }: Row) {
  if (item.learner.id === uid) {
    if (item.status === "assigned") return "提交实操";
    if (item.status === "rework") return "重新提交";
  }
  if (
    item.mentor.id === uid &&
    item.status === "submitted" &&
    permissions.includes("teach")
  )
    return "导师评价";
  if (
    item.assessor.id === uid &&
    item.status === "reviewed" &&
    permissions.includes("assess")
  )
    return "逐项评分";
  return "";
}

function TaskInfo({ item }: { item: Item }) {
  const latest = item.history.at(-1);
  const late =
    (item.status === "assigned" || item.status === "rework"
      ? Date.now() / 1000
      : (latest?.created ?? item.created)) > item.due;
  return (
    <>
      <div className="row between">
        <span className={"tag practice-" + item.status}>
          {stages[item.status]}
        </span>
        <small className={late ? "danger" : ""}>
          <CalendarDays /> {late ? "已逾期 · " : "截止 "}
          {date(item.due)}
        </small>
      </div>
      <div className="practice-people">
        <span>学员 {item.learner.name}</span>
        <span>导师 {item.mentor.name}</span>
        <span>考评员 {item.assessor.name}</span>
      </div>
    </>
  );
}

function History({ item }: { item: Item }) {
  if (!item.history.length) return null;
  return (
    <div className="practice-history">
      <h3>提交与评价记录</h3>
      {item.history
        .map((h, i) => (
          <details key={h.id} open={i === item.history.length - 1}>
            <summary>
              第 {i + 1} 次 ·{" "}
              {h.status === "rework"
                ? h.grade
                  ? "考评退回"
                  : "导师退回"
                : stages[h.status]}{" "}
              <small>{date(h.created)}</small>
            </summary>
            <div className="practice-notes">
              <div>
                <small>现场记录</small>
                <p>{h.record}</p>
              </div>
              {h.note && (
                <div>
                  <small>补充说明</small>
                  <p>{h.note}</p>
                </div>
              )}
              {h.mentor_note && (
                <div>
                  <small>
                    导师评价 ·{" "}
                    {h.status === "rework" && !h.grade
                      ? "退回返工"
                      : "放行考评"}
                  </small>
                  <p>{h.mentor_note}</p>
                </div>
              )}
              {h.grade && (
                <>
                  <Steps project={item.project} scores={h.grade.scores} />
                  <strong
                    className={
                      h.status === "rework" ? "danger" : "practice-success"
                    }
                  >
                    平均 {h.grade.total} 分 ·{" "}
                    {h.grade.veto
                      ? "关键项未达标，一票否决"
                      : h.status === "passed"
                        ? "考评通过"
                        : "平均分未达标"}
                  </strong>
                  <div>
                    <small>考评意见</small>
                    <p>{h.grade.comment}</p>
                  </div>
                </>
              )}
            </div>
          </details>
        ))
        .reverse()}
    </div>
  );
}

function Grade({ item, close }: { item: Item } & Close) {
  const { steps } = item.project;
  const [values, setValues] = useState<string[]>(() => steps.map(() => ""));
  const scores = values.map(Number);
  const complete = values.every(
    (value, i) =>
      value !== "" &&
      Number.isInteger(scores[i]) &&
      scores[i] >= 0 &&
      scores[i] <= 100,
  );
  const mean = scores.reduce((a, b) => a + b, 0) / steps.length;
  const veto = steps.some((s, i) => s.critical && scores[i] < 60);
  return (
    <Editor
      label="提交考评"
      save={async (v) => {
        await api("practice/" + item.id + "/grade", {
          submission: item.history.at(-1)!.id,
          scores,
          comment: v.comment,
        });
        close();
        notify("已提交考评，结果已更新");
      }}
    >
      <h3>逐项评分</h3>
      <small>{rules}</small>
      {steps.map((step, i) => (
        <label className="practice-score" key={i}>
          <span>
            {i + 1}. {step.title}{" "}
            {step.critical && <b className="practice-critical">关键项</b>}
          </span>
          <input
            required
            type="number"
            min={0}
            max={100}
            step={1}
            inputMode="numeric"
            placeholder="分数"
            aria-label={step.title + " 得分"}
            value={values[i]}
            onChange={(e) =>
              setValues(values.map((v, k) => (k === i ? e.target.value : v)))
            }
          />
        </label>
      ))}
      {complete && (
        <strong
          className={veto || mean < 80 ? "danger" : "practice-success"}
          aria-live="polite"
        >
          预计平均 {+mean.toFixed(2)} 分 ·{" "}
          {veto
            ? "关键项低于 60 分，将退回返工"
            : mean < 80
              ? "平均分不足，将退回返工"
              : "符合通过条件"}
        </strong>
      )}
      <label>
        考评意见
        <textarea
          required
          name="comment"
          maxLength={2000}
          placeholder="记录评分依据和改进建议"
        />
      </label>
    </Editor>
  );
}

function Detail({ item, close }: { item: Item } & Close) {
  const me = useMe(),
    uid = me.id,
    canAct = action(item, me);
  const endpoint = "practice/" + item.id;
  return (
    <Dialog title={item.project.title} close={close}>
      <div className="practice-detail stack">
        <TaskInfo item={item} />
        <small>
          任务 #{item.id} · {date(item.created)} 下发
        </small>
        {(!canAct || uid !== item.assessor.id) &&
          !item.history.at(-1)?.grade && (
            <div>
              <h3>操作步骤与评分标准</h3>
              <Steps project={item.project} />
              <small>{rules}</small>
            </div>
          )}
        <History item={item} />
        {item.history.at(-1)?.grade && <small>{rules}</small>}
        {canAct && uid === item.learner.id && (
          <Editor
            label={canAct}
            save={async (v) => {
              await api(endpoint + "/submit", {
                record: v.record,
                note: v.note,
              });
              close();
              notify("现场记录已提交，请等待导师评价");
            }}
          >
            <label>
              现场记录
              <textarea
                name="record"
                maxLength={4000}
                required
                placeholder="写明时间、地点、操作过程和可核对的实测结果"
              />
            </label>
            <label>
              补充说明（选填）
              <textarea
                name="note"
                maxLength={2000}
                placeholder="可填写记录编号或返工改进情况"
              />
            </label>
          </Editor>
        )}
        {canAct && uid === item.mentor.id && (
          <Editor
            label="提交导师评价"
            save={async (v) => {
              await api(endpoint + "/mentor", {
                submission: item.history.at(-1)!.id,
                note: v.note,
                accept: v.decision === "accept",
              });
              close();
              notify(
                v.decision === "accept" ? "已提交考评员" : "已退回学员返工",
              );
            }}
          >
            <label>
              导师评语
              <textarea
                required
                name="note"
                maxLength={2000}
                placeholder="记录现场观察和需要改进的步骤"
              />
            </label>
            <label>
              带教结论
              <select required name="decision" defaultValue="">
                <option value="">请选择</option>
                <option value="accept">放行，提交考评</option>
                <option value="return">退回返工</option>
              </select>
            </label>
          </Editor>
        )}
        {canAct && uid === item.assessor.id && (
          <Grade item={item} close={close} />
        )}
      </div>
    </Dialog>
  );
}

const modes = ["我的实操", "导师与考评", "指派管理"] as const;
export function Practice() {
  const q = useData("practice"),
    me = useMe();
  const [params, setParams] = useSearchParams();
  const [tab, setTab] = useState<number>(),
    [form, setForm] = useState("");
  const [search, find] = useState(""),
    [status, filter] = useState("");
  if (!q.data) return <Status q={q} />;
  const data: Data = q.data;
  const mine = data.items.filter((t) => t.learner.id === me.id);
  const review = data.items.filter(
    (t) =>
      (t.mentor.id === me.id && me.permissions.includes("teach")) ||
      (t.assessor.id === me.id && me.permissions.includes("assess")),
  );
  const canReview =
    me.permissions.includes("teach") || me.permissions.includes("assess");
  const current =
    tab ?? (mine.length ? 0 : review.length ? 1 : data.can_assign ? 2 : 0);
  const groups = [mine, review, data.items];
  const list = groups[current];
  const ids = params.get("id");
  const item = data.items.find((t) => String(t.id) === ids);
  const close = () => setParams({}, { replace: true });
  const hide = () => setForm("");
  const rows = list
    .filter(
      (t) =>
        (!status || t.status === status) &&
        [
          t.project.title,
          t.learner.name,
          t.mentor.name,
          t.assessor.name,
          String(t.id),
        ].some((x) => x.toLowerCase().includes(search.trim().toLowerCase())),
    )
    .sort(
      (a, b) =>
        Number(!!action(b, me)) - Number(!!action(a, me)) || a.due - b.due,
    );
  return (
    <>
      <Title
        title="实操带教"
        desc={
          [
            "按步骤练习，提交现场记录并查看反馈。",
            "查看带教记录，完成导师评价或逐项评分。",
            "用统一的评分模板指派任务，跟进每一轮实操。",
          ][current]
        }
      >
        <button
          aria-label="刷新实操"
          className="icon"
          disabled={q.isFetching}
          onClick={() => q.refetch()}
        >
          <RefreshCw />
        </button>
        {current === 2 && data.can_assign && (
          <>
            <button onClick={() => setForm("project")}>
              <Plus />
              新建评分模板
            </button>
            <button
              className="primary"
              disabled={!data.projects.length}
              onClick={() => setForm("assign")}
            >
              <Send />
              指派任务
            </button>
          </>
        )}
      </Title>
      <section className="practice-tools">
        <div className="row practice-tabs">
          {modes.map(
            (label, i) =>
              (i === 0 || (i === 1 ? canReview : data.can_assign)) && (
                <button
                  key={i}
                  aria-pressed={i === current}
                  onClick={() => {
                    setTab(i);
                    find("");
                    filter("");
                  }}
                >
                  {label} · {groups[i].length}
                </button>
              ),
          )}
        </div>
        {!!list.length && (
          <div className="practice-filter">
            <input
              type="search"
              aria-label="搜索实操"
              placeholder="项目或姓名"
              value={search}
              onChange={(e) => find(e.target.value)}
            />
            <select
              aria-label="按实操状态筛选"
              value={status}
              onChange={(e) => filter(e.target.value)}
            >
              <option value="">全部状态</option>
              {Object.entries(stages).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </div>
        )}
        {q.error && <Status q={q} />}
        {ids && !item && (
          <div className="row between" role="alert">
            找不到任务或暂无查看权限<button onClick={close}>返回列表</button>
          </div>
        )}
      </section>
      {!rows.length ? (
        <Empty
          text={
            list.length
              ? "没有符合筛选条件的实操"
              : current === 2
                ? data.projects.length
                  ? "已有评分模板，可指派任务"
                  : "先新建评分模板，再选择学员、导师和考评员"
                : current === 1
                  ? "暂无指定给你的带教或考评任务"
                  : "暂未收到实操任务"
          }
        />
      ) : (
        <div className="grid practice-list">
          {rows.map((t) => {
            const act = action(t, me),
              grade = t.history.at(-1)?.grade;
            return (
              <article key={t.id}>
                <TaskInfo item={t} />
                <h2>{t.project.title}</h2>
                <small>
                  任务 #{t.id} · {t.project.steps.length} 个步骤 · 已提交{" "}
                  {t.history.length} 次
                </small>
                {grade && (
                  <b className={grade.veto ? "danger" : ""}>
                    平均 {grade.total} 分{grade.veto ? " · 关键项未达标" : ""}
                  </b>
                )}
                <button
                  className={act ? "primary" : ""}
                  onClick={() => setParams({ id: String(t.id) })}
                >
                  <ClipboardList />
                  {act || "查看记录"}
                </button>
              </article>
            );
          })}
        </div>
      )}
      {form === "project" && data.can_assign && <Template close={hide} />}
      {form === "assign" && data.can_assign && (
        <Assign data={data} close={hide} />
      )}
      {item && (
        <Detail
          key={item.id + "-" + item.history.length + "-" + item.status}
          item={item}
          close={close}
        />
      )}
    </>
  );
}
