import { useEffect, useState, useRef } from "react";
import { useSearchParams } from "react-router-dom";
import {
  Plus,
  BookOpen,
  CheckCircle2,
  Play,
  Star,
  ArrowUp,
  ArrowDown,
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
  qc,
  run,
  Select,
  span,
  Status,
  Table,
  Title,
  useData,
  useMe,
  type Row,
} from "./ui";
import { Viewer } from "./Viewer";
const state: Row = {
  draft: "草稿",
  pending: "待审核",
  published: "已发布",
  offline: "已下架",
  archived: "已归档",
};
const blank = () => ({
  title: "",
  units: [{ version: 0, title: "", required: true }],
});
function Builder({
  initial,
  options,
  categories,
  close,
}: {
  initial: Row;
  options: Row[];
  categories: Row[];
  close: () => void;
}) {
  const [sections, change] = useState<Row[]>(() => {
    const map = new Map();
    for (const u of initial.units || []) {
      if (!map.has(u.chapter))
        map.set(u.chapter, { title: u.section, units: [] });
      map.get(u.chapter).units.push({
        version: u.version,
        title: u.title,
        required: u.required,
      });
    }
    return map.size ? [...map.values()] : [blank()];
  });
  const rules = initial.rules || {};
  const update = () => change([...sections]);
  const move = (arr: Row[], index: number, delta: number) => {
    const [item] = arr.splice(index, 1);
    if (delta) arr.splice(index + delta, 0, item);
    update();
  };
  const actions = (arr: Row[], index: number) => (
    <div className="row">
      <button
        type="button"
        className="icon"
        aria-label="上移"
        disabled={!index}
        onClick={() => move(arr, index, -1)}
      >
        <ArrowUp />
      </button>
      <button
        type="button"
        className="icon"
        aria-label="下移"
        disabled={index === arr.length - 1}
        onClick={() => move(arr, index, 1)}
      >
        <ArrowDown />
      </button>
      <button
        type="button"
        className="icon"
        aria-label="移除"
        disabled={arr.length === 1}
        onClick={() => move(arr, index, 0)}
      >
        <Trash2 />
      </button>
    </div>
  );
  return (
    <section>
      <div className="row between">
        <h2>{initial.course ? "创建新版本" : "新建课程"}</h2>
        <button onClick={close}>取消</button>
      </div>
      <Editor
        label="保存草稿"
        save={async (v) => {
          await api("courses", {
            course: initial.course,
            category: +v.category || null,
            title: v.title,
            intro: v.intro,
            chapters: sections,
            rules: {
              seconds: +v.seconds,
              video: +v.video,
              document: +v.document,
              minutes: +v.minutes,
              tags: v.tags,
              difficulty: v.difficulty,
              compulsory: !!v.compulsory,
            },
          });
          close();
        }}
      >
        <div className="two">
          <Input label="课程名称" name="title" defaultValue={initial.title} />
          <Select
            name="category"
            label="课程分类"
            options={categories}
            optional
            value={initial.category}
          />
        </div>
        <label>
          课程简介
          <textarea name="intro" defaultValue={initial.intro} />
        </label>
        <div className="stats">
          <Input
            label="预计时长（分钟）"
            name="minutes"
            type="number"
            min="1"
            defaultValue={rules.minutes ?? 30}
          />
          <label>
            难度
            <select name="difficulty" defaultValue={rules.difficulty}>
              <option>入门</option>
              <option>进阶</option>
              <option>高级</option>
            </select>
          </label>
          <Input
            label="标签"
            required={false}
            name="tags"
            defaultValue={rules.tags}
          />
          <label className="check">
            <input
              type="checkbox"
              name="compulsory"
              defaultChecked={rules.compulsory ?? true}
            />
            必修课程
          </label>
        </div>
        <div className="stats">
          <Input
            label="单元最低有效秒数"
            name="seconds"
            type="number"
            min="0"
            defaultValue={rules.seconds ?? 0}
          />
          <Input
            label="音视频观看比例 %"
            name="video"
            type="number"
            min="1"
            max="100"
            defaultValue={rules.video ?? 90}
          />
          <Input
            label="文档阅读比例 %"
            name="document"
            type="number"
            min="1"
            max="100"
            defaultValue={rules.document ?? 100}
          />
        </div>
        <h2>章节编排</h2>
        {!options.length && (
          <p className="danger">请先在课件资源库上传并审核课件。</p>
        )}
        {sections.map((ch, i) => (
          <article key={i}>
            <div className="row between">
              <b>章节 {i + 1}</b>
              {actions(sections, i)}
            </div>
            <input
              required
              placeholder="章节名称"
              value={ch.title}
              onChange={(e) => {
                ch.title = e.target.value;
                update();
              }}
            />
            {ch.units.map((unit: Row, j: number) => (
              <div className="unitline" key={j}>
                <select
                  required
                  aria-label="选择课件"
                  value={unit.version || ""}
                  onChange={(e) => {
                    unit.version = +e.target.value;
                    unit.title =
                      options.find((o) => o.id === unit.version)?.name || "";
                    update();
                  }}
                >
                  <option value="">选择已审核课件</option>
                  {options.map((o) => (
                    <option value={o.id} key={o.id}>
                      {o.name} · V{o.seq}
                    </option>
                  ))}
                </select>
                <input
                  required
                  placeholder="学习单元名称"
                  value={unit.title}
                  onChange={(e) => {
                    unit.title = e.target.value;
                    update();
                  }}
                />
                <label className="check">
                  <input
                    type="checkbox"
                    checked={unit.required}
                    onChange={(e) => {
                      unit.required = e.target.checked;
                      update();
                    }}
                  />
                  必学
                </label>
                {actions(ch.units, j)}
              </div>
            ))}
            <button
              type="button"
              onClick={() => {
                ch.units.push(blank().units[0]);
                update();
              }}
            >
              添加学习单元
            </button>
          </article>
        ))}
        <button type="button" onClick={() => change([...sections, blank()])}>
          <Plus />
          添加章节
        </button>
      </Editor>
    </section>
  );
}
export function Courses() {
  const me = useMe(),
    teach = me.permissions.includes("teach"),
    review = me.permissions.includes("review");
  const q = useData("courses"),
    assets = useData(teach ? "assets" : ""),
    [edit, show] = useState<Row>(),
    [peek, view] = useState<Row>(),
    [category, add] = useState(false);
  if (!q.data) return <Status q={q} />;
  const { courses, categories } = q.data;
  function action(r: Row, code: string, label: string) {
    return (
      <button
        onClick={() =>
          confirm("确认" + label + "《" + r.title + "》？") &&
          run(() => api("courses/" + r.id + "/" + code, {}), "操作成功")
        }
      >
        {label}
      </button>
    );
  }
  if (edit)
    return (
      <Builder
        initial={edit}
        close={() => show(undefined)}
        options={assets.data?.files.filter((r: Row) => r.approved) || []}
        categories={categories}
      />
    );
  return (
    <>
      <Title title="课程管理" desc="课程按版本发布，保留已指派的历史版本">
        {teach && (
          <>
            <button onClick={() => add(true)}>新增分类</button>
            <button className="primary" onClick={() => show({})}>
              <Plus />
              新建课程
            </button>
          </>
        )}
      </Title>
      <Table
        rows={courses}
        cols={{
          课程名称: "title",
          版本: (r) => "V" + r.seq,
          讲师: "teacher",
          单元数: (r) => r.units.length,
          状态: (r) => <span className="tag">{state[r.status]}</span>,
          操作: (r) => (
            <div className="row">
              <button onClick={() => view(r)}>详情</button>
              {teach && r.owner === me.id && (
                <>
                  <button onClick={() => show(r)}>新版本</button>
                  <button
                    onClick={() =>
                      show({
                        ...r,
                        course: undefined,
                        title: r.title + " 副本",
                      })
                    }
                  >
                    复制
                  </button>
                  {r.status === "draft" && action(r, "submit", "提交审核")}
                </>
              )}
              {review && r.status === "pending" && (
                <>
                  {action(r, "publish", "审核发布")}
                  {action(r, "reject", "退回")}
                </>
              )}
              {review &&
                r.status === "published" &&
                action(r, "retire", "下架")}
              {review && r.status === "offline" && action(r, "archive", "归档")}
            </div>
          ),
        }}
      />
      {peek && (
        <Dialog title={peek.title} close={() => view(undefined)}>
          <div className="stack">
            <p>{peek.intro}</p>
            <small>
              {peek.rules.minutes} 分钟 · {peek.rules.difficulty} ·{" "}
              {peek.rules.tags}
            </small>
            {peek.units.map((u: Row) => (
              <details key={u.id}>
                <summary>
                  {u.section} / {u.title} · {u.required ? "必学" : "选学"}
                </summary>
                <Viewer id={u.version} />
              </details>
            ))}
          </div>
        </Dialog>
      )}
      {category && (
        <Dialog title="新增分类" close={() => add(false)}>
          <Editor
            save={async (v) => {
              await api("categories", { ...v, parent: +v.parent || null });
              add(false);
            }}
          >
            <Input label="分类名称" name="name" />
            <Select
              label="上级分类"
              options={categories}
              name="parent"
              optional
            />
          </Editor>
        </Dialog>
      )}
    </>
  );
}
export function recent(c: Row) {
  return [...c.units].sort(
    (a, b) => (b.progress.updated || 0) - (a.progress.updated || 0),
  )[0];
}
export function CourseCard({ course: c }: { course: Row }) {
  return (
    <article>
      <div className="row between">
        <span className="tag">
          {c.rules.compulsory ? "必修" : "选修"} · {c.rules.difficulty}
        </span>
        <button
          className="icon"
          aria-label="收藏"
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
      <h2>{c.title}</h2>
      <small>
        {c.teacher} · {c.units.length} 个单元 · {c.rules.minutes} 分钟
      </small>
      <p>{c.intro}</p>
      <progress value={c.percent} max="100" />
      <div className="row between">
        <small>已完成 {c.percent}%</small>
        <a href={"/learn?course=" + c.id} className="btn primary">
          <Play />
          {c.percent === 100
            ? "复习课程"
            : recent(c).progress.updated
              ? "继续学习"
              : "开始学习"}
        </a>
      </div>
    </article>
  );
}
function Player({
  course: c,
  unit: u,
  notes,
  choose,
}: {
  course: Row;
  unit: Row;
  notes: Row[];
  choose: (id: number) => void;
}) {
  const cursor = useRef({
      position: u.progress.position || 0,
      ready: false,
      playing: false,
    }),
    [state, set] = useState(u.progress),
    [text, change] = useState("");
  const type = ["audio", "video"].includes(u.kind),
    path = "units/" + u.id + "/";
  const active = useRef(false);
  async function beat(mode: string) {
    const pos = cursor.current;
    if (!pos.ready || active.current) return;
    active.current = true;
    try {
      const out = await api(path + "heartbeat", {
        nonce: crypto.randomUUID(),
        position: pos.position,
        mode,
      });
      set(out);
      if (mode === "finish") {
        await qc.invalidateQueries({ queryKey: ["learning"] });
        if (out.done) notify("单元已完成");
        else notify("尚未满足有效时长或阅读比例要求", true);
      }
    } catch (e: any) {
      notify(e.message, true);
    } finally {
      active.current = false;
    }
  }
  useEffect(() => {
    let started = false;
    let previous = cursor.current.position;
    const tick = () => {
      if (!cursor.current.ready || document.hidden) return;
      if (!started) {
        void beat("start");
        started = true;
      } else
        void beat(
          type &&
            !cursor.current.playing &&
            previous === cursor.current.position
            ? "pause"
            : "tick",
        );
      previous = cursor.current.position;
    };
    let last = 0;
    const timer = setInterval(() => {
      if (!started || Date.now() - last > 3000) {
        tick();
        last = Date.now();
      }
    }, 200);
    const visibility = () => {
      if (document.hidden) {
        void beat("pause");
        started = false;
      } else tick();
    };
    document.addEventListener("visibilitychange", visibility);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", visibility);
      if (started) void beat("tick");
    };
  }, []);
  return (
    <div className="study">
      <section>
        <h2>{u.title}</h2>
        <Viewer
          id={u.version}
          start={u.progress.position || 0}
          cursor={cursor}
        />
        <div className="row between">
          <small>
            有效学习 {span(state.seconds || 0)} · 最低 {c.rules.seconds} 秒 ·{" "}
            {type ? "播放" : "阅读"} {state.percent ?? "—"}% / 要求{" "}
            {type ? c.rules.video : c.rules.document}%
          </small>
          <button
            className="primary"
            onClick={() => beat("finish")}
            disabled={state.done}
          >
            {state.done ? "已完成" : "完成本单元"}
          </button>
        </div>
      </section>
      <section className="outline">
        <h2>课程目录 · {c.percent}%</h2>
        {c.units.map((v: Row, i: number) => (
          <div key={v.id}>
            {c.units[i - 1]?.chapter !== v.chapter && <h3>{v.section}</h3>}
            <button
              className={v.id === u.id ? "active" : ""}
              onClick={() => choose(v.id)}
            >
              {v.progress.done ? <CheckCircle2 /> : <BookOpen />}
              {v.title}
              {!v.required && " · 选学"}
            </button>
          </div>
        ))}
        <label>
          课程评价
          <select
            value={c.rating}
            onChange={(e) =>
              run(() =>
                api("feedback/" + c.id, {
                  favorite: c.favorite,
                  rating: +e.target.value,
                }),
              )
            }
          >
            {[0, 1, 2, 3, 4, 5].map((i) => (
              <option value={i} key={i}>
                {i ? i + " 星" : "未评价"}
              </option>
            ))}
          </select>
        </label>
      </section>
      <section>
        <h2>我的笔记</h2>
        <textarea
          placeholder="写下本单元的学习要点…"
          value={text}
          onChange={(e) => change(e.target.value)}
        />
        <button
          disabled={!text.trim()}
          onClick={async () => {
            if (await run(() => api(path + "notes", { body: text })))
              change("");
          }}
        >
          保存笔记
        </button>
        {notes
          .filter((n) => n.unit === u.id)
          .map((n) => (
            <p key={n.id}>
              {n.body}
              <br />
              <small>{date(n.created)}</small>
            </p>
          ))}
      </section>
    </div>
  );
}
export function Learn() {
  const q = useData("learning"),
    [params, set] = useSearchParams(),
    [filter, search] = useState(""),
    [fav, only] = useState(false);
  if (!q.data) return <Status q={q} />;
  const courses: Row[] = q.data.courses;
  const c = courses.find((c) => c.id === Number(params.get("course")));
  if (c) {
    const u =
      c.units.find((i: Row) => i.id === Number(params.get("unit"))) ||
      recent(c);
    return (
      <>
        <Title title={c.title} desc={c.teacher + " · V" + c.seq}>
          <button onClick={() => set({})}>返回课程中心</button>
        </Title>
        <Player
          key={u.id}
          course={c}
          unit={u}
          notes={q.data.notes}
          choose={(id) => set({ course: String(c.id), unit: String(id) })}
        />
      </>
    );
  }
  const rows = courses.filter(
    (c) =>
      (!fav || c.favorite) &&
      (c.title + c.teacher + c.rules.tags).includes(filter),
  );
  return (
    <>
      <Title title="课程中心" desc="查看已指派的课程，学习进度自动同步" />
      <div className="row">
        <input
          style={{ width: "min(60%,360px)" }}
          placeholder="搜索课程、讲师或标签"
          value={filter}
          onChange={(e) => search(e.target.value)}
        />
        <button className={fav ? "active" : ""} onClick={() => only(!fav)}>
          <Star />
          我的收藏
        </button>
      </div>
      {rows.length ? (
        <div className="grid">
          {rows.map((c) => (
            <CourseCard key={c.id} course={c} />
          ))}
        </div>
      ) : (
        <section>
          <Empty text="暂无匹配课程，请留意培训通知" />
        </section>
      )}
    </>
  );
}
