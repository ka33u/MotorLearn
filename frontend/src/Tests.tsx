import { practiceStatus, practiceUrl } from "./PracticeStatus";
import { Link } from "react-router-dom";
import { Excel } from "./Excel";
import { useEffect, useRef, useState } from "react";
import { Plus, Timer } from "lucide-react";
import {
  api,
  Checks,
  Dialog,
  Editor,
  Empty,
  Input,
  notify,
  qc,
  run,
  Status,
  Table,
  Title,
  useData,
  type Row,
  date,
} from "./ui";
const kinds = ["单选", "多选", "判断", "填空", "简答", "计算", "案例分析"];
const split = (text: string) =>
  text
    .split("\n")
    .map((s) => s.trim())
    .filter(Boolean);
export function Bank() {
  const q = useData("bank"),
    [mode, set] = useState(""),
    [kind, type] = useState(kinds[0]),
    [prev, edit] = useState<Row>(),
    [tab, choose] = useState("试题"),
    [filter, search] = useState("");
  if (!q.data) return <Status q={q} />;
  const { papers, questions } = q.data;
  const close = () => {
    set("");
    type(kinds[0]);
    edit(undefined);
    search("");
  };
  async function question(v: Row) {
    await api("questions", {
      ...v,
      kind,
      level: +v.level,
      options: split(v.options || ""),
      answer: split(v.answer || ""),
      previous: prev?.id,
    });
    close();
    choose("试题");
  }
  async function paper(v: Row) {
    await api("papers", {
      title: v.title,
      minutes: +v.minutes,
      passing: +v.passing,
      tries: +v.tries,
      draw: +v.draw,
      shuffle: !!v.shuffle,
      questions: (v["questions[]"] || []).map(Number),
    });
    close();
    choose("试卷");
  }
  return (
    <>
      <Title title="题库与试卷" desc="试题按版本保存，组卷后按题目等权计分">
        {tab === "试题" && <Excel kind="questions" />}
        <button onClick={() => set("新增试题")}>
          <Plus />
          新增试题
        </button>
        <button className="primary" onClick={() => set("创建试卷")}>
          创建试卷
        </button>
      </Title>
      <div className="tabs">
        {["试题", "试卷"].map((t) => (
          <button
            key={t}
            onClick={() => choose(t)}
            className={t === tab ? "active" : ""}
          >
            {t}
          </button>
        ))}
      </div>
      {tab === "试题" ? (
        <Table
          rows={questions}
          cols={{
            题库: "bank",
            题干: "prompt",
            题型: "kind",
            知识点: "topic",
            难度: "level",
            答案: (r) => r.answer.join("、") || "人工评分",
            操作: (r) => (
              <button
                onClick={() => {
                  edit(r);
                  type(r.kind);
                  set("创建试题新版本");
                }}
              >
                新版本
              </button>
            ),
          }}
        />
      ) : (
        <Table
          rows={papers}
          cols={{
            试卷: "title",
            时限: (r) => r.minutes + " 分钟",
            及格分数: "passing",
            允许次数: "tries",
            组卷: (r) => (r.draw ? "随机 " + r.draw + " 题" : "固定试卷"),
            乱序: (r) => (r.shuffle ? "是" : "否"),
          }}
        />
      )}
      {mode && (
        <Dialog title={mode} close={close}>
          {mode !== "创建试卷" ? (
            <Editor save={question}>
              <div className="two">
                <Input
                  label="题库名称"
                  name="bank"
                  defaultValue={prev?.bank || "通用题库"}
                />
                <label>
                  题型
                  <select value={kind} onChange={(e) => type(e.target.value)}>
                    {kinds.map((k) => (
                      <option key={k}>{k}</option>
                    ))}
                  </select>
                </label>
              </div>
              <label>
                题干
                <textarea name="prompt" required defaultValue={prev?.prompt} />
              </label>
              {["单选", "多选"].includes(kind) && (
                <label>
                  选项，每行一项
                  <textarea
                    name="options"
                    required
                    defaultValue={prev?.options.join("\n")}
                  />
                </label>
              )}
              {kind === "判断" ? (
                <label>
                  正确答案
                  <select name="answer" defaultValue={prev?.answer[0]}>
                    <option>正确</option>
                    <option>错误</option>
                  </select>
                </label>
              ) : (
                <label>
                  {kinds.indexOf(kind) > 3
                    ? "参考答案（可选）"
                    : "正确答案，填写选项原文，多选每行一项"}
                  <textarea
                    required={kinds.indexOf(kind) <= 3}
                    name="answer"
                    defaultValue={prev?.answer.join("\n")}
                  />
                </label>
              )}
              <div className="two">
                <Input
                  label="知识点"
                  name="topic"
                  defaultValue={prev?.topic}
                  required={false}
                />
                <Input
                  label="难度 1 至 5"
                  name="level"
                  type="number"
                  min={1}
                  max={5}
                  defaultValue={prev?.level || 1}
                />
              </div>
              <Input
                label="答案解析"
                name="explanation"
                required={false}
                defaultValue={prev?.explanation}
              />
            </Editor>
          ) : (
            <Editor save={paper}>
              <Input label="试卷名称" name="title" />
              <div className="two">
                <Input
                  label="时限（分钟）"
                  name="minutes"
                  type="number"
                  min="1"
                  defaultValue={30}
                />
                <Input
                  label="及格分数"
                  name="passing"
                  type="number"
                  defaultValue={60}
                />
                <Input
                  label="允许次数"
                  name="tries"
                  type="number"
                  defaultValue={2}
                />
                <Input
                  label="随机抽题数（0 为全选）"
                  name="draw"
                  type="number"
                  defaultValue={0}
                />
              </div>
              <label className="check">
                <input name="shuffle" type="checkbox" />
                打乱题目和选项顺序
              </label>
              <input
                placeholder="按题型、知识点、难度筛选"
                value={filter}
                onChange={(e) => search(e.target.value)}
              />
              <Checks
                name="questions"
                title="备选题目（筛选后重新勾选）"
                options={questions
                  .filter((q: Row) =>
                    (q.kind + q.topic + q.level + q.prompt).includes(filter),
                  )
                  .map((q: Row) => ({
                    id: q.id,
                    name: q.kind + " · " + q.prompt,
                  }))}
              />
            </Editor>
          )}
        </Dialog>
      )}
    </>
  );
}
export function Grading() {
  const q = useData("grading"),
    [a, select] = useState<Row>();
  if (!q.data) return <Status q={q} />;
  return (
    <>
      <Title
        title="人工阅卷"
        desc="每题按百分制评分，提交后按题数折算总分。不能批阅本人答卷。"
      />
      <Table
        rows={q.data}
        empty="暂无待批阅答卷"
        cols={{
          试卷: "title",
          员工: "employee",
          提交时间: (r) => date(r.submitted),
          切屏次数: "switches",
          操作: (r) => <button onClick={() => select(r)}>批阅</button>,
        }}
      />
      {a && (
        <Dialog title={"批阅 · " + a.employee} close={() => select(undefined)}>
          <Editor
            label="提交评分"
            save={async (v) => {
              if (!confirm("确认提交评分？")) return;
              await api("grading/" + a.id, { points: v });
              select(undefined);
            }}
          >
            {a.questions
              .filter((r: Row) => r.points === null)
              .map((r: Row) => (
                <article key={r.id}>
                  <h3>{r.prompt}</h3>
                  <p>{r.value}</p>
                  <small>参考答案　{r.answer.join("、") || "无"}</small>
                  <Input
                    label="单题得分"
                    type="number"
                    min="0"
                    max="100"
                    name={String(r.id)}
                  />
                </article>
              ))}
          </Editor>
        </Dialog>
      )}
    </>
  );
}
export function Exam({ initial, close }: { initial: Row; close: () => void }) {
  const delta = useRef(initial.now - Date.now() / 1000),
    [left, seconds] = useState(Math.ceil(initial.deadline - initial.now));
  const [values, change] = useState<Record<number, string[]>>(
    Object.fromEntries(initial.questions.map((r: Row) => [r.id, r.value])),
  );
  const latest = useRef(values),
    [message, set] = useState("答卷将自动保存"),
    finished = useRef(false),
    queue = useRef(Promise.resolve());
  function send(submit = false, switched = false) {
    const data = latest.current;
    queue.current = queue.current.then(async () => {
      if (finished.current) return;
      try {
        const a = await api(
          "attempts/" + initial.id + "/" + (submit ? "submit" : "save"),
          { values: data, switched },
        );
        if (a.state !== "active") {
          finished.current = true;
          notify(
            a.state === "grading"
              ? "已交卷，等待人工阅卷"
              : "已交卷，得分 " + a.score,
          );
          await qc.invalidateQueries();
          close();
        } else set("已自动保存 · " + new Date().toLocaleTimeString());
      } catch (e: any) {
        set("保存失败 · " + e.message);
      }
    });
  }
  useEffect(() => {
    const timer = setInterval(() => {
      const t = Math.max(
        0,
        Math.ceil(initial.deadline - Date.now() / 1000 - delta.current),
      );
      seconds(t);
      if (!t) send(true);
    }, 1000);
    const hide = () => {
      if (document.hidden) send(false, true);
    };
    document.addEventListener("visibilitychange", hide);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", hide);
    };
  }, []);
  function update(id: number, next: string[]) {
    latest.current = { ...latest.current, [id]: next };
    change(latest.current);
  }
  useEffect(() => {
    const timer = setTimeout(() => send(), 350);
    return () => clearTimeout(timer);
  }, [values]);
  return (
    <>
      <Title title={initial.title} desc={message}>
        <span className="tag">
          <Timer size={16} />
          {Math.floor(left / 60)} 分 {left % 60} 秒
        </span>
        <button
          onClick={() => {
            send();
            void queue.current.then(close);
          }}
        >
          保存退出
        </button>
      </Title>
      {initial.questions.map((r: Row, i: number) => (
        <article key={r.id}>
          <h3>
            {i + 1}. [{r.kind}] {r.prompt}
          </h3>
          {["判断", "单选", "多选"].includes(r.kind) ? (
            r.options.map((o: string) => (
              <label className="check" key={o}>
                <input
                  type={r.kind === "多选" ? "checkbox" : "radio"}
                  name={"q" + r.id}
                  checked={values[r.id].includes(o)}
                  onChange={(e) =>
                    update(
                      r.id,
                      r.kind === "多选"
                        ? e.target.checked
                          ? [...values[r.id], o]
                          : values[r.id].filter((v) => v !== o)
                        : [o],
                    )
                  }
                />
                {o}
              </label>
            ))
          ) : (
            <textarea
              placeholder="请输入答案"
              value={values[r.id][0] || ""}
              onChange={(e) => update(r.id, [e.target.value])}
            />
          )}
        </article>
      ))}
      <button
        className="primary"
        onClick={() => confirm("提交后不可修改，确认交卷？") && send(true)}
      >
        提交试卷
      </button>
    </>
  );
}
export function Tasks() {
  const q = useData("tasks"),
    [exam, start] = useState<Row>();
  useEffect(() => {
    if (q.data && /^#task-\d+$/.test(location.hash))
      document
        .getElementById(location.hash.slice(1))
        ?.scrollIntoView({ block: "center" });
  }, [q.data]);
  if (!q.data) return <Status q={q} />;
  if (exam)
    return (
      <Exam
        initial={exam}
        close={() => {
          start(undefined);
          void q.refetch();
        }}
      />
    );
  return (
    <>
      <Title
        title="培训任务"
        desc="完成任务内全部课程后，可参加关联考试。退出考试后计时继续。"
      />
      {!q.data.length && (
        <section>
          <Empty text="暂无已指派的培训" />
        </section>
      )}
      {q.data.map((t: Row) => (
        <section key={t.id} id={"task-" + t.id}>
          <div className="row between">
            <h2>{t.title}</h2>
            <span className={t.overdue ? "danger" : "tag"}>
              {t.done ? "已完成" : t.overdue ? "已逾期" : "进行中"}
            </span>
          </div>
          <small>
            {t.kind} · 截止 {date(t.due)}
          </small>
          {t.practice && (
            <div className="row between">
              <span>{practiceStatus(t.practice)}</span>
              <Link className="link" to={practiceUrl(t.practice)}>
                {t.practice.status === "assigned"
                  ? "提交实操记录"
                  : t.practice.status === "rework"
                    ? "查看反馈并返工"
                    : "查看实操详情"}
              </Link>
            </div>
          )}
          {t.courses.map((c: Row) => (
            <div key={c.id} className="row between">
              <span>课程　{c.title}</span>
              {c.status === "published" ? (
                <a className="link" href={"/learn?course=" + c.id}>
                  {c.done ? "已完成 · 复习" : "进入学习"}
                </a>
              ) : (
                <small>已下架</small>
              )}
            </div>
          ))}
          {t.exams.map((p: Row) => {
            const last = p.history.at(-1),
              pending = last?.state === "grading",
              active = last?.state === "active";
            return (
              <article key={p.id}>
                <div className="row between">
                  <b>考试　{p.title}</b>
                  <button
                    className="primary"
                    disabled={
                      !t.learned ||
                      p.passed ||
                      pending ||
                      (!active && p.history.length >= p.tries) ||
                      t.overdue
                    }
                    onClick={() => {
                      if (active || confirm("开始考试并立即计时？"))
                        void run(
                          async () =>
                            start(await api("start/" + t.id + "/" + p.id, {})),
                          "",
                        );
                    }}
                  >
                    {p.passed
                      ? "已通过"
                      : pending
                        ? "待阅卷"
                        : active
                          ? "继续答题"
                          : !t.learned
                            ? "请先完成课程"
                            : p.history.length
                              ? "参加补考"
                              : "开始考试"}
                  </button>
                </div>
                <small>
                  {p.minutes} 分钟 · {p.passing} 分及格 · 已用{" "}
                  {p.history.length} / {p.tries} 次
                </small>
                {p.history.map((a: Row) => (
                  <p key={a.id}>
                    第 {a.seq} 次　
                    {a.score === null
                      ? a.state === "active"
                        ? "答题中"
                        : "待人工阅卷"
                      : a.score + " 分"}
                    　<small>{date(a.created)}</small>
                  </p>
                ))}
              </article>
            );
          })}
        </section>
      ))}
    </>
  );
}
