import { useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  BadgeCheck,
  BookOpen,
  CheckCircle2,
  CircleAlert,
  Grid2X2,
  ListChecks,
  Plus,
  RefreshCw,
  Search,
  Users,
} from "lucide-react";
import {
  api,
  date,
  Dialog,
  Editor,
  Empty,
  Input,
  notify,
  Select,
  Status,
  Table,
  Title,
  useData,
  type Row,
} from "./ui";
import { Stats } from "./Reports";
import "./skill-admin.css";

type Choice = { id: number; name: string };
type Skill = {
  id: number;
  title: string;
  category: string;
  levels: string[];
  days: number;
  paper: number;
  project: number;
  edition: number | null;
  paper_name: string;
  project_name: string;
};
type Item = {
  skill: number;
  actual: number;
  target: number;
  gap: number;
  status: string;
  expires: number | null;
};
type Person = {
  id: number;
  name: string;
  login: string;
  dept: number | null;
  department: string;
  position: number | null;
  position_name: string;
  met: number;
  required: number;
  qualified: boolean | null;
  can_sign: boolean;
  items: Item[];
};
type Data = {
  can_manage: boolean;
  can_sign: boolean;
  levels: string[];
  departments: Choice[];
  positions: Choice[];
  papers: Choice[];
  projects: Choice[];
  courses: Choice[];
  skills: Skill[];
  people: Person[];
  certificates: Row[];
  requirements: { position: number; skill: number; level: number }[];
  reserves: { position: number; name: string; total: number; backup: number }[];
};
type PersonData = {
  person: Person;
  skills: Skill[];
  certificates: Row[];
  checks: Row[];
  history: Row[];
};
type Close = { close: () => void };
type Inspect = (id: number, skill?: number) => void;
const certStatus: Record<string, string> = {
  valid: "有效",
  soon: "即将到期",
  expired: "已到期",
  revoked: "已作废",
  replaced: "已换发",
  none: "未认证",
};
const nameFor = (items: Choice[], id: number | null) =>
  items.find((r) => r.id === id)?.name || "—";
const levelsFor = (skill: Skill) =>
  skill.levels.map((s, i) => ({ id: i, name: i + " 级 · " + s }));
const day = (utc: number) =>
  new Date(utc * 1000 + 8 * 3600000).toISOString().slice(0, 10);
function CertBadge({ status }: { status: string }) {
  return (
    <strong
      className={
        status === "valid"
          ? "sa-ok"
          : status === "soon"
            ? "sa-warn"
            : status === "expired" || status === "revoked"
              ? "danger"
              : ""
      }
    >
      {certStatus[status] || "—"}
    </strong>
  );
}
function PersonInfo({ person: p }: { person: Person }) {
  return (
    <div>
      <b>{p.name}</b> · {p.login}
      <p>
        <small>
          {p.department || "未设置部门"} · {p.position_name || "未设置岗位"}
        </small>
      </p>
    </div>
  );
}
function Matrix({ data, inspect }: { data: Data; inspect: Inspect }) {
  const [dept, setDept] = useState(""),
    [pos, setPos] = useState(""),
    [text, setText] = useState(""),
    [scope, setScope] = useState(""),
    [index, setIndex] = useState(0);
  const { people, skills } = data;
  const filtered = people.filter(
    (p) =>
      (!dept || p.dept === +dept) &&
      (!pos || p.position === +pos) &&
      (p.name + " " + p.login)
        .toLowerCase()
        .includes(text.trim().toLowerCase()) &&
      (!scope ||
        (scope === "gap"
          ? p.qualified === false
          : scope === "met"
            ? p.qualified === true
            : p.qualified == null)),
  );
  const pageSize = 12;
  const pages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const page = Math.min(index, pages - 1);
  const scored = filtered.filter((r) => r.required > 0);
  const qualified = scored.filter((r) => r.qualified).length;
  const rate = scored.length
    ? Math.round((100 * qualified) / scored.length) + "%"
    : "—";
  const gaps = scored.reduce((n, r) => n + r.required - r.met, 0);
  if (!skills.length)
    return (
      <section>
        <h2>建立岗位技能矩阵</h2>
        <small>
          {data.can_manage
            ? "先添加一项技能，再设置各岗位要求的等级。"
            : "尚未配置技能，请联系培训管理员。"}
        </small>
        {data.can_manage && (
          <div className="grid">
            <div className="sa-note">
              <strong>1 · 准备考核</strong>
              <small>每项技能需关联一张理论试卷和一份实操评分模板。</small>
              <div className="row">
                <Link className="link" to="/bank">
                  题库与试卷
                  <ArrowRight />
                </Link>
                <Link className="link" to="/practice">
                  实操带教
                  <ArrowRight />
                </Link>
              </div>
            </div>
            <div className="sa-note">
              <strong>2 · 明确岗位要求</strong>
              <small>
                设置技能等级与有效期。为各岗位选择最低要求，系统会据此计算技能缺口。
              </small>
            </div>
            <div className="sa-note">
              <strong>3 · 主管签核</strong>
              <small>
                员工通过两项考核后，主管结合实际工作表现评定等级，签核后生成内部证书。
              </small>
            </div>
          </div>
        )}
      </section>
    );
  return (
    <>
      <div className="sa-filters">
        <div className="search">
          <Search />
          <input
            aria-label="搜索姓名或工号"
            placeholder="搜索姓名或工号"
            value={text}
            onChange={(e) => {
              setText(e.target.value);
              setIndex(0);
            }}
          />
        </div>
        <select
          aria-label="筛选部门"
          value={dept}
          onChange={(e) => {
            setDept(e.target.value);
            setIndex(0);
          }}
        >
          <option value="">全部部门</option>
          {data.departments.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </select>
        <select
          aria-label="筛选岗位"
          value={pos}
          onChange={(e) => {
            setPos(e.target.value);
            setIndex(0);
          }}
        >
          <option value="">全部岗位</option>
          {data.positions.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </select>
        <select
          aria-label="筛选达标状态"
          value={scope}
          onChange={(e) => {
            setScope(e.target.value);
            setIndex(0);
          }}
        >
          <option value="">全部状态</option>
          <option value="gap">有缺口</option>
          <option value="met">已达标</option>
          <option value="none">未设要求</option>
        </select>
      </div>
      <Stats
        items={[
          ["筛选人数", filtered.length, Users],
          ["岗位达标率", rate, BadgeCheck, "var(--green)"],
          [
            "存在缺口人数",
            scored.length - qualified,
            CircleAlert,
            "var(--sa-warn)",
          ],
          ["缺口项次", gaps, ListChecks, "var(--sa-warn)"],
        ]}
      />
      <section>
        <div className="row between">
          <h2>员工技能</h2>
          <div className="row">
            <small>实际等级 / 岗位要求</small>
            <small className="sa-ok">● 达标</small>
            <small className="sa-warn">● 有缺口</small>
            <small>— 无要求</small>
          </div>
        </div>
        <small>
          <span className="sa-mobile">左右滑动查看更多技能。</span>
          选择姓名或等级查看考核与签核记录。达标率仅统计已设岗位要求的员工，每人每项缺口计一次。
        </small>
        {!filtered.length ? (
          <Empty text="没有匹配的在职员工" />
        ) : (
          <div
            className="scroll sa-grid"
            role="region"
            aria-label="员工技能矩阵"
            tabIndex={0}
          >
            <table>
              <thead>
                <tr>
                  <th>员工 / 工号</th>
                  <th>岗位与部门</th>
                  <th>达标项</th>
                  {skills.map((s) => (
                    <th
                      key={s.id}
                      title={s.levels
                        .map((v, i) => i + " 级 · " + v)
                        .join("\n")}
                    >
                      <span>
                        {s.title}
                        <small>{s.category}</small>
                      </span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {filtered
                  .slice(page * pageSize, (page + 1) * pageSize)
                  .map((p) => {
                    const map = new Map(p.items.map((x) => [x.skill, x]));
                    return (
                      <tr key={p.id}>
                        <td>
                          <button
                            className="link"
                            onClick={() => inspect(p.id)}
                          >
                            {p.name}
                          </button>
                          <small>{p.login}</small>
                          <small className="sa-mobile">
                            {p.required
                              ? "达标 " + p.met + " / " + p.required
                              : "未设要求"}
                          </small>
                        </td>
                        <td>
                          {p.position_name || "—"}
                          <br />
                          <small>{p.department || "—"}</small>
                        </td>
                        <td>
                          {p.required ? (
                            <strong
                              className={p.qualified ? "sa-ok" : "sa-warn"}
                            >
                              {p.met} / {p.required}
                            </strong>
                          ) : (
                            <small>未设要求</small>
                          )}
                        </td>
                        {skills.map((s) => {
                          const it = map.get(s.id);
                          const actual = it?.actual || 0,
                            target = it?.target || 0;
                          const note =
                            s.title +
                            " · " +
                            actual +
                            " 级 · " +
                            s.levels[actual] +
                            (target ? " · 要求 " + target + " 级" : "") +
                            (it?.gap ? " · 差 " + it.gap + " 级" : "");
                          return (
                            <td key={s.id}>
                              <button
                                title={note}
                                aria-label={p.name + " · " + note}
                                className={
                                  "sa-mark " +
                                  (target
                                    ? it?.gap
                                      ? "sa-warn"
                                      : "sa-ok"
                                    : "")
                                }
                                onClick={() => inspect(p.id, s.id)}
                              >
                                <b>{actual}</b> / {target || "—"}
                                {target ? (
                                  it?.gap ? (
                                    <CircleAlert />
                                  ) : (
                                    <CheckCircle2 />
                                  )
                                ) : null}
                              </button>
                            </td>
                          );
                        })}
                      </tr>
                    );
                  })}
              </tbody>
            </table>
          </div>
        )}
        {pages > 1 && (
          <div className="row end">
            <button disabled={!page} onClick={() => setIndex(page - 1)}>
              上一页
            </button>
            {page + 1} / {pages}
            <button
              disabled={page + 1 >= pages}
              onClick={() => setIndex(page + 1)}
            >
              下一页
            </button>
          </div>
        )}
      </section>
    </>
  );
}

function NewSkill({ data, close }: { data: Data } & Close) {
  const [levels, setLevels] = useState(data.levels);
  return (
    <Dialog title="新增技能" close={close}>
      <div className="sa-detail">
        {!data.papers.length || !data.projects.length ? (
          <div className="sa-note">
            <strong>请先准备考核内容</strong>
            {!data.papers.length && (
              <Link className="link" to="/bank">
                创建理论试卷
                <ArrowRight />
              </Link>
            )}
            {!data.projects.length && (
              <Link className="link" to="/practice">
                创建实操评分模板
                <ArrowRight />
              </Link>
            )}
          </div>
        ) : (
          <Editor
            label="保存技能"
            save={async (v) => {
              const labels = levels.map((t) => t.trim());
              if (
                labels.some((t) => !t) ||
                new Set(labels).size !== labels.length
              )
                throw new Error("各级名称不能为空或重复");
              await api("skills/catalog", {
                title: v.title.trim(),
                category: v.category.trim(),
                levels: labels,
                days: +v.days,
                paper: +v.paper,
                project: +v.project,
                edition: +v.edition || null,
              });
              close();
              notify("技能已保存，可设置岗位要求");
            }}
          >
            <div className="two">
              <Input
                label="技能名称"
                name="title"
                maxLength={150}
                placeholder="例如 读懂电机铭牌"
              />
              <Input
                label="技能分类"
                name="category"
                maxLength={150}
                placeholder="例如 电气基础"
                list="sa-categories"
              />
              <datalist id="sa-categories">
                {Array.from(new Set(data.skills.map((s) => s.category))).map(
                  (c) => (
                    <option key={c} value={c} />
                  ),
                )}
              </datalist>
            </div>
            <Select name="paper" label="理论试卷" options={data.papers} />
            <Select
              name="project"
              label="实操评分模板"
              options={data.projects}
            />
            <div className="two">
              <Input
                name="days"
                type="number"
                label="证书有效期（天）"
                min={1}
                max={3650}
                defaultValue={365}
              />
              <Select
                name="edition"
                label="复训课程（选填）"
                optional
                options={data.courses}
              />
            </div>
            <div className="sa-levels">
              <strong>技能等级</strong>
              <small>从低到高排列。0 级表示尚未获得认证，无法签发证书。</small>
              {levels.map((value, i) => (
                <label key={i}>
                  {i} 级
                  <input
                    required
                    maxLength={50}
                    value={value}
                    onChange={(e) =>
                      setLevels(
                        levels.map((v, j) => (i === j ? e.target.value : v)),
                      )
                    }
                  />
                </label>
              ))}
              <div className="row">
                <button
                  type="button"
                  disabled={levels.length >= 10}
                  onClick={() => setLevels([...levels, ""])}
                >
                  增加一级
                </button>
                <button
                  type="button"
                  disabled={levels.length <= 2}
                  onClick={() => setLevels(levels.slice(0, -1))}
                >
                  移除最高级
                </button>
              </div>
            </div>
          </Editor>
        )}
      </div>
    </Dialog>
  );
}

function Requirements({
  data,
  edit,
}: {
  data: Data;
  edit: (position: number, skill: number) => void;
}) {
  const eligible = data.reserves.filter((r) =>
    data.requirements.some((q) => q.position === r.position),
  );
  return (
    <>
      <section>
        <h2>岗位人员储备</h2>
        <small>
          统计权限范围内满足该岗位全部技能要求的在职员工。跨岗储备包括非本岗位的达标人员，含未分配岗位者。
        </small>
        {eligible.length ? (
          <div className="grid">
            {eligible.map((r) => (
              <div className="sa-note" key={r.position}>
                <strong>{r.name}</strong>
                <div className="row between">
                  <span>满足要求 {r.total} 人</span>
                  <span className="sa-ok">跨岗储备 {r.backup} 人</span>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <Empty text="暂未设置岗位技能要求" />
        )}
      </section>
      <Table
        rows={data.requirements.map((r) => ({
          ...r,
          name: nameFor(data.positions, r.position),
          title: data.skills.find((s) => s.id === r.skill)?.title,
        }))}
        cols={{
          岗位: "name",
          技能: "title",
          最低等级: (r) =>
            r.level +
            " 级 · " +
            data.skills.find((s) => s.id === r.skill)?.levels[r.level],
          ...(data.can_manage
            ? {
                操作: (r: Row) => (
                  <button onClick={() => edit(r.position, r.skill)}>
                    调整要求
                  </button>
                ),
              }
            : {}),
        }}
        empty="设置要求后可查看技能差距"
      />
    </>
  );
}

function RequirementEditor({
  data,
  initial,
  close,
}: { data: Data; initial: Row } & Close) {
  const [position, pickPos] = useState(initial.position || "");
  const [skillId, pickSkill] = useState(initial.skill || "");
  const skill = data.skills.find((s) => s.id === +skillId);
  const current = data.requirements.find(
    (r) => r.position === +position && r.skill === +skillId,
  )?.level;
  return (
    <Dialog title="设置岗位要求" close={close}>
      {!data.positions.length || !data.skills.length ? (
        <p>请先创建岗位和技能。</p>
      ) : (
        <Editor
          label="保存要求"
          save={async (v) => {
            if (
              !+v.level &&
              !confirm("确认取消这项岗位要求？已有证书将继续保留。")
            )
              return;
            await api("skills/requirements", {
              position: +position,
              skill: +skillId,
              level: +v.level,
            });
            close();
            notify(+v.level ? "岗位要求已保存" : "已取消岗位要求");
          }}
        >
          <label>
            岗位
            <select
              name="position"
              required
              value={position}
              onChange={(e) => pickPos(e.target.value)}
            >
              <option value="">请选择</option>
              {data.positions.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            技能
            <select
              name="skill"
              required
              value={skillId}
              onChange={(e) => pickSkill(e.target.value)}
            >
              <option value="">请选择</option>
              {data.skills.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.title} · {s.category}
                </option>
              ))}
            </select>
          </label>
          <Select
            key={position + "-" + skillId}
            name="level"
            label="最低等级"
            value={current}
            options={
              skill
                ? [
                    ...levelsFor(skill).slice(1),
                    ...(current ? [{ id: 0, name: "取消这项要求" }] : []),
                  ]
                : []
            }
          />
          <small>签核后证书仍在有效期内，且等级达到要求，才计为达标。</small>
        </Editor>
      )}
    </Dialog>
  );
}

function Evidence({
  count,
  name,
  score,
}: {
  count: number | null;
  name: string;
  score: number | null;
}) {
  return (
    <div className="sa-note">
      <small>
        {name}
        {count != null && " · 记录 #" + count}
      </small>
      <strong>{score == null ? "暂无可用成绩" : score + " 分"}</strong>
    </div>
  );
}

function Employee({
  user,
  initialSkill,
  close,
}: { user: number; initialSkill?: number } & Close) {
  const q = useData("skills/people/" + user);
  const [selected, pick] = useState(initialSkill);
  const data: PersonData = q.data;
  if (!data || q.error)
    return (
      <Dialog title="员工技能详情" close={close}>
        <Status q={q} />
      </Dialog>
    );
  const { person, checks, skills, history, certificates } = data;
  const chosen =
    selected ??
    checks.find((c) => c.eligible)?.skill ??
    person.items.find((it) => it.gap)?.skill ??
    skills[0]?.id;
  const skill = skills.find((s) => s.id === chosen);
  const check = checks.find((c) => c.skill === chosen);
  const current = person.items.find((it) => it.skill === chosen);
  const records = history.filter((r) => r.skill === chosen);
  const certs = certificates.filter((r) => r.skill === chosen && !r.external);
  return (
    <Dialog title="员工技能详情" close={close}>
      <div className="sa-detail stack">
        <PersonInfo person={person} />
        <label>
          查看技能
          <select
            name="skill"
            value={chosen}
            onChange={(e) => pick(+e.target.value)}
          >
            {skills.map((s) => (
              <option key={s.id} value={s.id}>
                {s.title} · {s.category}
              </option>
            ))}
          </select>
        </label>
        {skill && (
          <>
            <div className="sa-note">
              <div className="row between">
                <b>
                  当前 {current?.actual || 0} 级 ·{" "}
                  {skill.levels[current?.actual || 0]}
                </b>
                <CertBadge status={current?.status || "none"} />
              </div>
              {current?.target ? (
                <span>
                  岗位要求 {current.target} 级 · {skill.levels[current.target]}{" "}
                  <b className={current.gap ? "sa-warn" : "sa-ok"}>
                    {current.gap ? "差 " + current.gap + " 级" : "已达标"}
                  </b>
                </span>
              ) : (
                <small>本岗位未要求这项技能</small>
              )}
            </div>
            <div className="two">
              <Evidence
                name={"理论 · " + skill.paper_name}
                count={check?.attempt}
                score={check?.theory}
              />
              <Evidence
                name={"实操 · " + skill.project_name}
                count={check?.submission}
                score={check?.practice}
              />
            </div>
            {check?.eligible && person.can_sign ? (
              <Decision
                key={[
                  chosen,
                  check.previous,
                  check.attempt,
                  check.submission,
                ].join("-")}
                person={person}
                skill={skill}
                check={check}
                close={close}
              />
            ) : (
              <div className="sa-note">
                <strong>暂不可签核</strong>
                <small>
                  {!person.can_sign
                    ? (check?.reason ? check.reason + "。" : "") +
                      "仅有权限的主管可签核他人技能。"
                    : check?.reason || "请先完成理论考试和实操考核。"}
                </small>
              </div>
            )}
            <div className="sa-list">
              <h3>签核记录 · {records.length}</h3>
              {records.map((r) => (
                <div key={r.id}>
                  <div className="row between">
                    <strong className={r.approved ? "sa-ok" : "sa-warn"}>
                      {r.approved
                        ? "评定为 " + r.level + " 级"
                        : "已退回" +
                          (r.requested ? " · 拟评 " + r.requested + " 级" : "")}
                    </strong>
                    <small>
                      {date(r.created)} · {r.supervisor}
                    </small>
                  </div>
                  <small>
                    理论 {r.theory} 分 · 实操 {r.practice} 分
                  </small>
                  <p>工作观察　{r.observation}</p>
                  <p>主管评价　{r.comment}</p>
                </div>
              ))}
            </div>
            {!!certs.length && (
              <div className="sa-list">
                <h3>内部证书 · {certs.length}</h3>
                {certs.map((c) => (
                  <div key={c.id}>
                    <div className="row between">
                      <b>{c.serial}</b>
                      <CertBadge status={c.status} />
                    </div>
                    <small>
                      {c.level} 级
                      {c.expires ? " · " + date(c.expires) + " 到期" : ""}
                    </small>
                    {c.reason && <p>作废原因　{c.reason}</p>}
                  </div>
                ))}
              </div>
            )}
          </>
        )}
      </div>
    </Dialog>
  );
}

function Decision({
  person,
  skill,
  check,
  close,
}: { person: Person; skill: Skill; check: Row } & Close) {
  const [approve, choose] = useState(true);
  const current = person.items.find((x) => x.skill === skill.id);
  return (
    <Editor
      label={approve ? "签核并发证" : "退回评定"}
      save={async (v) => {
        const label = approve
          ? "向 " +
            person.name +
            " 签发《" +
            skill.title +
            "》" +
            v.level +
            " 级内部证书，有效 " +
            skill.days +
            " 天"
          : "退回 " + person.name + " 的《" + skill.title + "》技能评定";
        if (!confirm("确认" + label + "？")) return;
        await api("skills/decide", {
          user: person.id,
          skill: skill.id,
          level: +v.level,
          approve,
          observation: v.observation.trim(),
          comment: v.comment.trim(),
          attempt: check.attempt,
          submission: check.submission,
          previous: check.previous,
        });
        close();
        notify(approve ? "已签核并发放内部证书" : "已退回评定");
      }}
    >
      <h3>主管签核</h3>
      <div className="two">
        <label>
          评定结论
          <select
            name="approve"
            value={String(approve)}
            onChange={(e) => choose(e.target.value === "true")}
          >
            <option value="true">签核通过</option>
            <option value="false">退回</option>
          </select>
        </label>
        <Select
          label={approve ? "评定等级" : "拟评等级"}
          name="level"
          options={levelsFor(skill).slice(1)}
        />
      </div>
      <label>
        工作观察
        <textarea
          name="observation"
          required
          maxLength={1000}
          placeholder="记录现场任务、操作过程和独立完成情况"
          rows={2}
        />
      </label>
      <label>
        主管评价
        <textarea
          name="comment"
          required
          maxLength={1000}
          placeholder={
            approve ? "说明评定依据和适用范围" : "说明退回原因和改进要求"
          }
          rows={2}
        />
      </label>
      {approve && (
        <small>
          证书有效期 {skill.days} 天。
          {current?.actual
            ? "新证书将替代原有的 " + current.actual + " 级证书。"
            : ""}
          再次认证需取得新的理论和实操成绩。
        </small>
      )}
    </Editor>
  );
}

function External({
  data,
  close,
  complete,
}: { data: Data; complete: () => void } & Close) {
  return (
    <Dialog title="登记外部证书" close={close}>
      <div className="sa-detail">
        <Editor
          label="确认登记"
          save={async (v) => {
            const expires = Date.parse(v.expires + "T23:59:59+08:00") / 1000;
            if (!Number.isFinite(expires) || expires <= Date.now() / 1000)
              throw new Error("请选择尚未过期的日期");
            await api("skills/external", {
              user: +v.user,
              title: v.title.trim(),
              issuer: v.issuer.trim(),
              serial: v.serial.trim(),
              expires,
            });
            complete();
            notify("外部证书已登记");
          }}
        >
          <small>
            核实证件原件后登记。外部证书到期会提醒持证人，登记记录不改变内部技能等级。
          </small>
          <Select
            name="user"
            label="持证人"
            options={data.people.map((p) => ({
              id: p.id,
              name: p.name + " · " + p.login,
            }))}
          />
          <Input name="title" label="证书名称" maxLength={150} />
          <Input name="issuer" label="发证机构" maxLength={150} />
          <Input name="serial" label="证书编号" maxLength={100} />
          <Input
            name="expires"
            label="有效期至（北京时间）"
            type="date"
            min={day(Date.now() / 1000)}
            max="2099-12-31"
          />
        </Editor>
      </div>
    </Dialog>
  );
}

function Revoke({ cert, close }: { cert: Row } & Close) {
  return (
    <Dialog title="作废证书" close={close}>
      <Editor
        label="确认作废"
        save={async (v) => {
          await api("skills/certificates/" + cert.id + "/revoke", {
            reason: v.reason.trim(),
          });
          close();
          notify("证书已作废");
        }}
      >
        <div className="sa-note">
          <b>
            {cert.name} · {cert.title}
          </b>
          <small>{cert.serial}</small>
        </div>
        <p className="danger">
          作废后无法恢复。
          {cert.external
            ? "记录将保留在外部资质台账。"
            : "该证书不再计入技能等级，原有旧证书也不会恢复。"}
        </p>
        <label>
          作废原因
          <textarea name="reason" required maxLength={1000} />
        </label>
      </Editor>
    </Dialog>
  );
}

function Ledger({
  data,
  external,
  setExternal,
  revoke,
  inspect,
}: {
  data: Data;
  external: boolean;
  setExternal: (v: boolean) => void;
  revoke: (c: Row) => void;
  inspect: Inspect;
}) {
  const [status, filter] = useState("");
  const group = data.certificates.filter((c) => c.external === external);
  const filtered = group.filter((c) => !status || status === c.status);
  return (
    <>
      <div className="row between">
        <div className="row">
          {["内部技能证书", "外部资质证书"].map((label, i) => (
            <button
              key={label}
              aria-pressed={external === !!i}
              className={external === !!i ? "active" : ""}
              onClick={() => {
                setExternal(!!i);
                filter("");
              }}
            >
              {label}
            </button>
          ))}
        </div>
        <div>
          <select
            value={status}
            onChange={(e) => filter(e.target.value)}
            aria-label="证书状态"
          >
            <option value="">全部状态</option>
            {Object.keys(certStatus)
              .filter((s) => s !== "none" && (!external || s !== "replaced"))
              .map((s) => (
                <option key={s} value={s}>
                  {certStatus[s]} · {group.filter((c) => c.status === s).length}
                </option>
              ))}
          </select>
        </div>
      </div>
      <small>
        {external
          ? "外部资质独立登记，仅发送到期提醒。"
          : "系统定时检查有效期。内部证书到期后自动安排理论复训，实操需重新指派，再由主管重新签核。"}
      </small>
      <Table
        key={String(external) + status}
        rows={filtered}
        cols={{
          持证人: (r) =>
            !external && data.people.some((p) => p.id === r.user) ? (
              <button className="link" onClick={() => inspect(r.user, r.skill)}>
                {r.name}
              </button>
            ) : (
              r.name
            ),
          证书: (r) => (
            <>
              <b>{r.title}</b>
              {r.level != null && " · " + r.level + " 级"}
              <br />
              <small>{r.serial}</small>
            </>
          ),
          发证机构: "issuer",
          到期日期: (r) => (r.expires ? day(r.expires) : "—"),
          状态: (r) => (
            <>
              <CertBadge status={r.status} />
              {r.reason && <div className="sa-reason">{r.reason}</div>}
            </>
          ),
          ...(!external
            ? {
                复训: (r: Row) =>
                  r.enrollment ? "已指派 #" + r.enrollment : "—",
              }
            : {}),
          ...(data.can_manage
            ? {
                操作: (r: Row) =>
                  ["valid", "soon"].includes(r.status) && (
                    <button onClick={() => revoke(r)}>作废</button>
                  ),
              }
            : {}),
        }}
        empty={external ? "暂无匹配的外部资质" : "暂无匹配的内部技能证书"}
      />
    </>
  );
}

const views = [
  ["技能矩阵", Grid2X2],
  ["岗位要求", ListChecks],
  ["技能配置", BookOpen],
  ["证书台账", BadgeCheck],
] as const;
export function SkillAdmin() {
  const q = useData("skills/manage");
  const [tab, view] = useState(0),
    [modal, show] = useState<Row>(),
    [external, setExternal] = useState(false);
  const data: Data = q.data;
  const close = () => show(undefined);
  const inspect: Inspect = (user, skill) =>
    show({ type: "employee", user, skill });
  if (!data || q.error) return <Status q={q} />;
  const setup = () => show({ type: "skill" });
  return (
    <div className="sa-area">
      <Title
        title="技能矩阵与认证"
        desc="按岗位核对技能差距，跟踪员工认证与证书有效期"
      >
        {data.can_manage && (
          <>
            {(tab === 2 || (tab === 0 && !data.skills.length)) && (
              <button className="primary" onClick={setup}>
                <Plus />
                新增技能
              </button>
            )}
            {(tab === 1 || (tab === 0 && data.skills.length > 0)) && (
              <button
                className="primary"
                onClick={() => show({ type: "rule" })}
              >
                <Plus />
                设置岗位要求
              </button>
            )}
            {tab === 3 && (
              <>
                <button onClick={() => show({ type: "sweep" })}>
                  <RefreshCw />
                  检查到期
                </button>
                <button
                  className="primary"
                  disabled={!data.people.length}
                  onClick={() => show({ type: "external" })}
                >
                  <Plus />
                  登记外部证书
                </button>
              </>
            )}
          </>
        )}
      </Title>
      <div className="tabs" aria-label="技能管理视图">
        {views.map(([label, Icon], i) => (
          <button key={label} aria-pressed={tab === i} onClick={() => view(i)}>
            <Icon />
            {label}
          </button>
        ))}
      </div>
      {tab === 0 && <Matrix data={data} inspect={inspect} />}
      {tab === 1 && (
        <Requirements
          data={data}
          edit={(position, skill) => show({ type: "rule", position, skill })}
        />
      )}
      {tab === 2 && (
        <Table
          rows={data.skills}
          cols={{
            技能名称: "title",
            分类: "category",
            等级: (r) => (
              <details>
                <summary>0 至 {r.levels.length - 1} 级</summary>
                {r.levels.map((label: string, n: number) => (
                  <p key={n}>
                    {n} 级 · {label}
                  </p>
                ))}
              </details>
            ),
            理论试卷: "paper_name",
            实操评分模板: "project_name",
            有效期: (r) => r.days + " 天",
            复训课程: (r) =>
              r.edition
                ? data.courses.find((c) => c.id === r.edition)?.name ||
                  "已关联 #" + r.edition
                : "—",
          }}
          empty="暂无技能，请先创建理论试卷和实操评分模板"
        />
      )}
      {tab === 3 && (
        <Ledger
          key={data.certificates.length}
          data={data}
          external={external}
          setExternal={setExternal}
          revoke={(cert) => show({ type: "revoke", cert })}
          inspect={inspect}
        />
      )}
      {modal?.type === "employee" && (
        <Employee user={modal.user} initialSkill={modal.skill} close={close} />
      )}
      {data.can_manage && (
        <>
          {modal?.type === "rule" && (
            <RequirementEditor initial={modal} data={data} close={close} />
          )}
          {modal?.type === "skill" && <NewSkill data={data} close={close} />}
          {modal?.type === "external" && (
            <External
              data={data}
              close={close}
              complete={() => {
                setExternal(true);
                close();
              }}
            />
          )}
          {modal?.type === "revoke" && (
            <Revoke cert={modal.cert} close={close} />
          )}
          {modal?.type === "sweep" && (
            <Dialog title="检查到期证书" close={close}>
              <Editor
                label="立即检查"
                save={async () => {
                  const r = await api("skills/sweep", {});
                  show({ type: "result", ...r });
                }}
              >
                <p>
                  立即发送到期提醒，并为到期的内部证书创建复训任务。已处理的记录不会重复下发。
                </p>
              </Editor>
            </Dialog>
          )}
          {modal?.type === "result" && (
            <Dialog title="到期检查完成" close={close}>
              <div className="sa-note">
                <b>新增复训任务 {modal.assigned} 项</b>
                <span>
                  临期提醒 {modal.warned} 条 · 到期提醒 {modal.expired} 条
                </span>
              </div>
            </Dialog>
          )}
        </>
      )}
    </div>
  );
}
