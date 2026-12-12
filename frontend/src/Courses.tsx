import { Catalog, resume } from "./Catalog";
import { useEffect, useState } from "react";
import { useLocation, useSearchParams } from "react-router-dom";
import {
  Plus,
  BookOpen,
  Bookmark,
  CheckCircle2,
  ArrowUp,
  ArrowDown,
  Trash2,
} from "lucide-react";
import {
  api,
  date,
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
} from "./ui";
import { useProgress } from "./useProgress";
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
    [expanded, expand] = useState<number>(),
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
        <Dialog
          title={peek.title}
          close={() => {
            view(undefined);
            expand(undefined);
          }}
        >
          <div className="stack">
            <p>{peek.intro}</p>
            <small>
              {peek.rules.minutes} 分钟 · {peek.rules.difficulty} ·{" "}
              {peek.rules.tags}
            </small>
            {peek.units.map((u: Row) => (
              <details
                key={u.id}
                open={expanded === u.id}
                onToggle={(e) => {
                  if (e.currentTarget.open) expand(u.id);
                  else
                    expand((previous) =>
                      previous === u.id ? undefined : previous,
                    );
                }}
              >
                <summary>
                  {u.section} / {u.title} · {u.required ? "必学" : "选学"}
                </summary>
                {expanded === u.id && <Viewer id={u.version} />}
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
  const [params] = useSearchParams();
  const at = Number(params.get("at"));
  const duration = u.info.duration;
  const start =
    params.has("at") &&
    Number.isFinite(at) &&
    (duration
      ? at >= 0 && at < duration
      : Number.isInteger(at) && at >= 1 && at <= u.info.pages)
      ? at
      : undefined;
  const { cursor, state, submitting, unsaved, available, beat, media } =
    useProgress(u, start);
  const [text, change] = useState("");
  const path = "units/" + u.id + "/";
  const index = c.units.findIndex((v: Row) => v.id === u.id);
  const threshold = media ? c.rules.video : c.rules.document;
  const seconds = Math.ceil(
    Math.max(0, c.rules.seconds - (state.seconds || 0)),
  );
  const pages = u.info.pages || 1;
  const missing = state.next_unread && state.next_unread < state.position;
  const attachment = u.kind === "archive";
  return (
    <div className="study">
      <section>
        <h2>{u.title}</h2>
        <Viewer
          id={u.version}
          start={start ?? u.progress.position ?? 0}
          find={params.has("at") ? params.get("q")?.trim() : undefined}
          cursor={cursor}
        />
        {unsaved && (
          <div className="row danger" role="alert">
            进度尚未同步，请保持页面打开
            <button onClick={() => beat("start")}>重新同步</button>
          </div>
        )}
        {!attachment && (
          <div className="row between reading-summary">
            <div>
              <b>
                {media
                  ? "已播放"
                  : pages > 1
                    ? "已读 " +
                      (state.read_pages || 0) +
                      " / " +
                      pages +
                      " 页 ·"
                    : "已阅读"}{" "}
                {state.percent ?? 0}%
              </b>
              <progress
                aria-label="本单元学习进度"
                max={100}
                value={state.percent || 0}
              />
              <small>
                要求 {threshold}% · 有效学习 {span(state.seconds || 0)}
                {seconds > 0 && !state.done ? " · 还需 " + span(seconds) : ""}
              </small>
            </div>
            {!state.done && missing && (
              <button onClick={() => cursor.current.seek?.(state.next_unread)}>
                补读第 {state.next_unread} 页
              </button>
            )}
            <button
              className="primary"
              onClick={() => {
                if (!cursor.current.ready) notify("请等课件加载完成", true);
                else beat("finish");
              }}
              disabled={state.done || submitting || !available}
            >
              {state.done ? "已完成" : submitting ? "保存中…" : "完成本单元"}
            </button>
          </div>
        )}
        {c.units.length > 1 && (
          <div className="row between unit-move">
            <button
              disabled={!index}
              onClick={() => choose(c.units[index - 1].id)}
            >
              上一单元
            </button>
            <small>
              {index + 1} / {c.units.length} 单元
            </small>
            <button
              className={state.done ? "primary" : ""}
              disabled={index + 1 === c.units.length}
              onClick={() => choose(c.units[index + 1].id)}
            >
              下一单元
            </button>
          </div>
        )}
      </section>
      <section className="outline">
        <h2>课程目录 · {c.percent}%</h2>
        {c.units.map((v: Row, i: number) => (
          <div key={v.id}>
            {c.units[i - 1]?.chapter !== v.chapter && <h3>{v.section}</h3>}
            <button
              aria-current={v.id === u.id ? "step" : undefined}
              className={v.id === u.id ? "active" : ""}
              onClick={() => choose(v.id)}
            >
              {(u.id === v.id ? state.done : v.progress.done) ? (
                <CheckCircle2 />
              ) : (
                <BookOpen />
              )}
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
        <div className="row">
          <button
            disabled={!text.trim()}
            onClick={async () => {
              if (await run(() => api(path + "notes", { body: text })))
                change("");
            }}
          >
            保存笔记
          </button>
          {(media || ["pdf", "office"].includes(u.kind)) && (
            <button
              disabled={!available}
              onClick={async () => {
                const at = cursor.current.position;
                if (!cursor.current.ready)
                  return notify("请等待课件加载完成", true);
                if (
                  await run(
                    () => api(path + "bookmarks", { at, body: text }),
                    "已存入我的笔记",
                  )
                )
                  change("");
              }}
            >
              <Bookmark />
              {media ? "标记当前时间" : "标记当前页"}
            </button>
          )}
        </div>
        {notes
          .filter((n) => n.unit === u.id)
          .map((n) => (
            <div className="unit-note" key={n.id}>
              {n.at != null && (
                <button
                  onClick={() => {
                    if (!cursor.current.seek)
                      return notify("请等课件加载完成", true);
                    cursor.current.seek(n.at);
                    document
                      .querySelector(".study")
                      ?.scrollIntoView({ block: "start" });
                  }}
                >
                  <Bookmark />
                  {media ? "回到 " + n.at + " 秒" : "回到第 " + n.at + " 页"}
                </button>
              )}
              <p>
                {n.at == null ? n.body : n.body.split("\n").slice(1).join("\n")}
              </p>
              <div className="row between">
                <small>{date(n.created)}</small>
                <button
                  aria-label="删除这条笔记"
                  onClick={() =>
                    confirm("删除这条笔记及其书签？") &&
                    run(
                      () => api("notes/" + n.id, undefined, "DELETE"),
                      "已删除笔记",
                    )
                  }
                >
                  <Trash2 />
                </button>
              </div>
            </div>
          ))}
      </section>
    </div>
  );
}
export function Learn() {
  const [params] = useSearchParams();
  const route = useLocation();
  return (
    <LearningRoute
      key={params.get("course") || route.state?.search || "catalog"}
    />
  );
}
function LearningRoute() {
  const q = useData("learning"),
    [params, set] = useSearchParams();
  const courseId = Number(params.get("course"));
  const c = q.data?.courses.find((r: Row) => r.id === courseId);
  const unit = c?.units.find((r: Row) => r.id === Number(params.get("unit")));
  useEffect(() => {
    if (c && !unit && q.isFetchedAfterMount && !q.error) {
      const next = new URLSearchParams(params);
      next.set("unit", String(resume(c).id));
      set(next, { replace: true });
    }
  }, [q.isFetchedAfterMount, q.error, c, unit, params, set]);
  if (q.error) return <Status q={q} />;
  if (!q.data || !q.isFetchedAfterMount || (c && !unit))
    return <small role="status">正在同步学习进度…</small>;
  if (!c) return <Catalog courses={q.data.courses} />;
  const listParams = new URLSearchParams(params);
  listParams.delete("course");
  listParams.delete("unit");
  listParams.delete("at");
  return (
    <>
      <Title title={c.title} desc={c.teacher + " · V" + c.seq}>
        <button onClick={() => set(listParams)}>返回课程中心</button>
      </Title>
      <Player
        key={unit.id + "-" + params.get("at")}
        course={c}
        unit={unit}
        notes={q.data.notes}
        choose={(id) => {
          const next = new URLSearchParams(params);
          next.set("unit", String(id));
          next.delete("at");
          set(next);
          window.scrollTo(0, 0);
        }}
      />
    </>
  );
}
