import { Link, useSearchParams } from "react-router-dom";
import {
  ArrowLeft,
  Award,
  BadgeCheck,
  BookOpenCheck,
  ChevronRight,
  ClipboardCheck,
  Printer,
  ScrollText,
} from "lucide-react";
import { Empty, Status, date, useData, useMe, type Row } from "./ui";
import "./skill-profile.css";

const url = "/profile?tab=skills";
const labels: Record<string, string> = {
  valid: "有效",
  soon: "即将到期",
  expired: "已到期",
  replaced: "已换发",
  revoked: "已作废",
};
const valid = (c: Row) => c.status === "valid" || c.status === "soon";
const beijing = new Intl.DateTimeFormat("zh-CN", {
  year: "numeric",
  month: "long",
  day: "numeric",
  timeZone: "Asia/Shanghai",
});
const day = (n: number) => beijing.format(n * 1000);
function State({ entry }: { entry: Row }) {
  return (
    <span className={"cert-state " + entry.status}>{labels[entry.status]}</span>
  );
}

export function SkillLink() {
  const q = useData("skills/mine", 60000);
  if (!q.data) return null;
  const { person: p, certificates: list } = q.data;
  if (!p.required && !list.length) return null;
  const warning = list.filter(
    (c: Row) => c.status === "soon" || c.status === "expired",
  ).length;
  return (
    <Link to={url} className="skills-entry">
      <span className="skills-symbol">
        <Award />
      </span>
      <div>
        <b>技能与证书</b>
        <small>
          {p.required
            ? "岗位达标 " + p.met + " / " + p.required + " 项 · "
            : ""}
          有效证书 {list.filter(valid).length} 张
        </small>
      </div>
      {warning > 0 && (
        <span className="cert-state soon">{warning} 张临期或到期</span>
      )}
      <ChevronRight />
    </Link>
  );
}

function Diploma({ data, entry }: { data: Row; entry: Row }) {
  const me = useMe();
  const k = data.skills.find((s: Row) => s.id === entry.skill);
  const signed = data.history.find((h: Row) => h.id === entry.attainment);
  const ready = valid(entry);
  return (
    <>
      <div className="row between diploma-actions">
        <Link className="link" to={url}>
          <ArrowLeft />
          返回技能与证书
        </Link>
        {ready && (
          <button className="primary" onClick={() => window.print()}>
            <Printer />
            打印证书
          </button>
        )}
      </div>
      <section className={"skill-diploma" + (ready ? "" : " obsolete")}>
        <div className="diploma-frame">
          <div className="diploma-label">
            <BadgeCheck />
            {me.settings.title}
          </div>
          <h1>内部技能等级证书</h1>
          <strong className="diploma-holder">{entry.name}</strong>
          <small>工号 {data.person.login}</small>
          <p>经理论考试、实操考核及主管工作评价，核定以下技能等级。</p>
          <h2>{entry.title}</h2>
          <div className="diploma-level">
            L{entry.level} · {k?.levels[entry.level]}
          </div>
          <div className="diploma-details">
            <div>
              <small>签核主管</small>
              {signed?.supervisor || "—"}
            </div>
            <div>
              <small>签发日期</small>
              {day(entry.created)}
            </div>
            <div>
              <small>到期时间（北京时间）</small>
              {entry.expires
                ? new Date(entry.expires * 1000).toLocaleString("zh-CN", {
                    timeZone: "Asia/Shanghai",
                    hour12: false,
                  })
                : "长期有效"}
            </div>
          </div>
          <div className="diploma-code">
            <State entry={entry} />
            <span>证书编号 {entry.serial}</span>
          </div>
          {entry.reason && <p>作废原因 · {entry.reason}</p>}
          <small>仅限企业内部技能认定。有效状态以系统证书台账为准。</small>
        </div>
      </section>
    </>
  );
}

function SkillCard({
  entry,
  check,
  skill,
}: {
  entry: Row;
  check: Row;
  skill: Row;
}) {
  const target = entry.target,
    level = entry.actual;
  return (
    <article className="my-skill">
      <div className="row between">
        <small>{skill.category}</small>
        <span
          className={
            "cert-state " + (entry.gap ? "soon" : level ? "valid" : "")
          }
        >
          {entry.gap
            ? "差 " + entry.gap + " 级"
            : target
              ? "已达标"
              : level
                ? "已认证"
                : "未认证"}
        </span>
      </div>
      <h3>{skill.title}</h3>
      <div
        className="level-rail"
        aria-label={"实际 " + level + " 级，岗位要求 " + target + " 级"}
      >
        {skill.levels.map((text: string, n: number) => (
          <span key={n} title={text} className={n <= level ? "earned" : ""}>
            L{n}
            {n === target && target > 0 ? <i /> : null}
          </span>
        ))}
      </div>
      <div className="my-levels">
        <div>
          <small>已认证等级</small>
          <b>
            {level ? "L" + level + " · " + skill.levels[level] : "暂无有效认证"}
          </b>
        </div>
        <div>
          <small>岗位要求</small>
          <b>
            {target ? "L" + target + " · " + skill.levels[target] : "未设置"}
          </b>
        </div>
      </div>
      {(entry.gap > 0 || !level || check.eligible) && (
        <div className="skill-next">
          <strong>{check.reason}</strong>
          <Link to="/tasks">
            <BookOpenCheck />
            理论 · {skill.paper_name}
            <ChevronRight />
          </Link>
          <Link to="/practice">
            <ClipboardCheck />
            实操 · {skill.project_name}
            <ChevronRight />
          </Link>
          {!check.eligible && (
            <small>若尚未收到任务，请联系培训管理员安排考核。</small>
          )}
        </div>
      )}
    </article>
  );
}

function Ledger({
  list,
  external = false,
}: {
  list: Row[];
  external?: boolean;
}) {
  return (
    <section className="my-ledger">
      <div className="row">
        <ScrollText />
        <h2>{external ? "外部资质" : "内部证书"}</h2>
        <small>{list.length} 张</small>
      </div>
      {external && (
        <small>此处只展示已登记的外部资质，不计入内部技能等级。</small>
      )}
      {list.length === 0 ? (
        <small>
          {external
            ? "暂无外部资质登记"
            : "通过主管签核后，可在这里查看和打印电子证书。"}
        </small>
      ) : (
        list.map((c) => (
          <div key={c.id} className="my-credential">
            <div>
              <div className="row">
                <strong>
                  {c.title} {external ? "" : "· L" + c.level}
                </strong>
                <State entry={c} />
              </div>
              <small>
                {c.issuer} · {c.serial}
              </small>
              <small>
                {external ? "登记" : "签发"}于 {day(c.created)}
                {c.expires ? " · " + day(c.expires) + " 到期" : " · 长期有效"}
              </small>
              {c.reason && (
                <small className="danger">作废原因 · {c.reason}</small>
              )}
            </div>
            <div className="row">
              {c.enrollment && c.status === "expired" && (
                <Link className="link" to={"/tasks#task-" + c.enrollment}>
                  查看复训
                </Link>
              )}
              {!external && (
                <Link className="link" to={url + "&certificate=" + c.id}>
                  查看证书
                  <ChevronRight />
                </Link>
              )}
            </div>
          </div>
        ))
      )}
    </section>
  );
}

export function SkillProfile() {
  const [params] = useSearchParams();
  const q = useData("skills/mine", 60000);
  if (!q.data || q.error) return <Status q={q} />;
  const { person: p, skills, certificates, checks, history } = q.data;
  if (params.has("certificate")) {
    const cert = certificates.find(
      (c: Row) => !c.external && String(c.id) === params.get("certificate"),
    );
    return cert ? (
      <Diploma data={q.data} entry={cert} />
    ) : (
      <section>
        <Empty text="未找到本人的内部技能证书" />
        <Link className="link" to={url}>
          返回技能与证书
        </Link>
      </section>
    );
  }
  return (
    <>
      <section className="skill-overview">
        <div>
          <small>
            {p.department} · {p.position_name}
          </small>
          <h2>
            {p.required
              ? p.qualified
                ? "岗位技能全部达标"
                : "还有 " + (p.required - p.met) + " 项岗位技能待达标"
              : "暂无岗位技能要求"}
          </h2>
          <p>
            认证依据为理论、实操、现场工作表现和主管评价。学习时长不会自动换算成技能等级。
          </p>
        </div>
        <div className="skill-totals">
          <div>
            <b>{p.required ? p.met + " / " + p.required : "—"}</b>
            <small>岗位达标项</small>
          </div>
          <div>
            <b>{certificates.filter(valid).length}</b>
            <small>有效证书</small>
          </div>
        </div>
      </section>
      {p.items.length > 0 && (
        <div className="my-skill-grid">
          {p.items.map((r: Row) => (
            <SkillCard
              key={r.skill}
              entry={r}
              skill={skills.find((s: Row) => s.id === r.skill)}
              check={checks.find((s: Row) => s.skill === r.skill)}
            />
          ))}
        </div>
      )}
      <Ledger list={certificates.filter((c: Row) => !c.external)} />
      <Ledger external list={certificates.filter((c: Row) => c.external)} />
      {!!history.length && (
        <section className="skill-log">
          <h2>技能评定记录</h2>
          {history.map((h: Row) => (
            <details key={h.id}>
              <summary>
                {h.title} · {h.approved ? "评定为 L" + h.level : "退回评定"}{" "}
                <small>{date(h.created)}</small>
              </summary>
              <small>
                主管 {h.supervisor} · 理论 {h.theory ?? "—"} 分 · 实操{" "}
                {h.practice ?? "—"} 分
              </small>
              <p>现场表现 · {h.observation}</p>
              <p>主管评价 · {h.comment}</p>
            </details>
          ))}
        </section>
      )}
    </>
  );
}
