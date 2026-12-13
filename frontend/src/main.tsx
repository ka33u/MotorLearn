import { SkillAdmin } from "./SkillAdmin";
import { BadgeCheck } from "lucide-react";
import { MyPath, PathAdmin } from "./Paths";
import { Route as MapRoute } from "lucide-react";
import { Home, Admin, Profile } from "./Home";
import { Practice } from "./Practice";
import { ContactRound, ClipboardCheck } from "lucide-react";
import { Bank, Grading, Tasks } from "./Tests";
import { Reports } from "./Reports";
import {
  FileQuestion,
  ListChecks,
  ChartNoAxesCombined,
  FilePenLine,
} from "lucide-react";
import { Courses, Learn } from "./Courses";
import { LibraryBig, NotebookTabs } from "lucide-react";
import { Resources } from "./Resources";
import { FolderOpen } from "lucide-react";
import { createRoot } from "react-dom/client";
import { useState, type ComponentType } from "react";
import { QueryClientProvider } from "@tanstack/react-query";
import {
  BrowserRouter,
  Link,
  useLocation,
  useNavigate,
} from "react-router-dom";
import {
  Bell,
  ChevronRight,
  LayoutDashboard,
  Users,
  Settings2,
  ClipboardList,
  BookOpen,
  LogOut,
  Moon,
  Sun,
  PanelLeft,
  Eye,
  EyeOff,
  UserRound,
  LockKeyhole,
  ArrowRight,
  ArrowLeftRight,
  KeyRound,
  Menu,
  ShieldCheck,
  Search,
} from "lucide-react";
import {
  api,
  Dialog,
  Editor,
  Empty,
  Input,
  qc,
  run,
  Status,
  Title,
  Toast,
  useData,
  UserContext,
  useMe,
  type Row,
  date,
} from "./ui";
import { Motor } from "./Motor";
import { Audit, Org, Settings } from "./Org";
import "./style.css";
function Brand() {
  return (
    <div className="brand">
      <svg viewBox="0 0 44 42" width="40" fill="currentColor">
        <path d="M2 35V9L11 4L22 15L33 4L42 9V35L34 39V16L22 28L10 16V39Z" />
        <path d="M14 24L22 32L30 24V34L22 41L14 34Z" fill="#50d6ff" />
      </svg>
      <strong>MotorLearn</strong>
    </div>
  );
}
function Login() {
  const [show, toggle] = useState(false),
    [busy, set] = useState(false),
    [err, error] = useState("");
  return (
    <div className="login">
      <div className="blueprint">
        <Brand />
        <div className="intro">
          <h1>企业学习培训中心</h1>
          <p>从专业知识到岗位实践，记录每一步成长。</p>
        </div>
        <Motor />
        <div className="caption">
          <i /> MOTOR ASSEMBLY <span /> FIG. 01
        </div>
      </div>
      <div className="signin">
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            set(true);
            error("");
            const f = new FormData(e.currentTarget);
            try {
              await api("login", {
                login: f.get("login"),
                password: f.get("password"),
              });
              localStorage.setItem(
                "lastLogin",
                f.has("remember") ? String(f.get("login")) : "",
              );
              await qc.invalidateQueries();
            } catch (e: any) {
              error(e.message);
            } finally {
              set(false);
            }
          }}
        >
          <div className="mobile">
            <Brand />
          </div>
          <h1>欢迎登录</h1>
          <p>请使用企业员工账号登录</p>
          <label>
            员工工号
            <div className="control">
              <UserRound />
              <input
                name="login"
                autoComplete="username"
                required
                placeholder="请输入员工工号"
                defaultValue={localStorage.lastLogin}
              />
            </div>
          </label>
          <label>
            登录密码
            <div className="control">
              <LockKeyhole />
              <input
                name="password"
                type={show ? "text" : "password"}
                autoComplete="current-password"
                required
                placeholder="请输入密码"
              />
              <button
                type="button"
                aria-label="显示或隐藏密码"
                className="icon"
                onClick={() => toggle(!show)}
              >
                {show ? <EyeOff /> : <Eye />}
              </button>
            </div>
          </label>
          <div className="row between">
            <label className="check">
              <input
                type="checkbox"
                name="remember"
                defaultChecked={!!localStorage.lastLogin}
              />
              记住工号
            </label>
            <button
              type="button"
              className="link"
              onClick={() => error("请联系企业培训管理员或人事部门重置密码。")}
            >
              忘记密码？
            </button>
          </div>
          {err && (
            <div role="alert" className="danger">
              {err}
            </div>
          )}
          <button className="primary" disabled={busy}>
            {busy ? "正在登录…" : "登录"}
            <ArrowRight />
          </button>
        </form>
        <small className="secure">
          <ShieldCheck />
          仅限企业内部员工使用
        </small>
      </div>
    </div>
  );
}
type Page = [string, string, typeof Bell, ComponentType, string?];
const pages: Page[] = [
  ["/", "学习首页", BookOpen, Home],
  ["/learn", "课程中心", LibraryBig, Learn],
  ["/tasks", "培训任务", ListChecks, Tasks],
  ["/practice", "实操带教", ClipboardCheck, Practice],
  ["/path", "岗位地图", MapRoute, MyPath],
  ["/profile", "学习档案", ContactRound, Profile],
  ["/admin", "管理概览", LayoutDashboard, Admin, "*"],
  ["/courses", "课程管理", NotebookTabs, Courses, "teach|review"],
  ["/bank", "题库与试卷", FileQuestion, Bank, "teach"],
  ["/reports", "培训管理", ChartNoAxesCombined, Reports, "report|dept|assign"],
  ["/paths", "岗位地图", MapRoute, PathAdmin, "assign"],
  ["/skills", "技能认证", BadgeCheck, SkillAdmin, "report|dept"],
  ["/grading", "人工阅卷", FilePenLine, Grading, "grade"],
  ["/resources", "课件资源库", FolderOpen, Resources, "teach|review"],
  ["/org", "组织与人员", Users, Org, "org"],
  ["/audit", "审计日志", ClipboardList, Audit, "audit"],
  ["/settings", "系统设置", Settings2, Settings, "settings"],
];
function Shell() {
  const me = useMe(),
    nav = useNavigate(),
    loc = useLocation();
  const [thin, fold] = useState(false),
    [open, menu] = useState(false),
    [pop, show] = useState(""),
    [dark, theme] = useState(localStorage.theme === "dark"),
    [term, search] = useState("");
  const manager = !!me.permissions.length;
  const allowed = pages.filter(
    (p) =>
      !p[4] ||
      (p[4] === "*"
        ? manager
        : p[4].split("|").some((code) => me.permissions.includes(code))),
  );
  const current = allowed.find((p) => p[0] === loc.pathname) ?? allowed[0],
    PageView = current[3],
    admin = !!current[4];
  const close = () => show("");
  const lookup = () => {
    const q = term.trim();
    if (!q) return;
    nav("/learn?q=" + encodeURIComponent(q), { state: { search: q } });
    close();
  };
  return (
    <div
      className={
        "shell " +
        (dark ? "dark " : "") +
        (thin ? "thin " : "") +
        (open ? "open" : "")
      }
    >
      {open && <div className="shade" onClick={() => menu(false)} />}
      <aside>
        <Brand />
        <small>{admin ? "管理工作台" : "个人学习"}</small>
        <nav>
          {allowed
            .filter((p) => !!p[4] === admin)
            .map(([path, name, Icon]) => (
              <Link
                key={path}
                className={current[0] === path ? "active" : ""}
                title={name}
                to={path}
                onClick={() => menu(false)}
              >
                <Icon />
                <span>{name}</span>
              </Link>
            ))}
        </nav>
        <div className="spacer" />
        {manager && (
          <Link
            className="switch"
            to={admin ? "/" : "/admin"}
            onClick={() => menu(false)}
          >
            <ArrowLeftRight />
            <span>{admin ? "切换到学习端" : "切换到管理端"}</span>
          </Link>
        )}
      </aside>
      <div className="workspace">
        <header>
          <button
            aria-label="展开菜单"
            className="icon"
            onClick={() =>
              window.innerWidth <= 850 ? menu(!open) : fold(!thin)
            }
          >
            {open ? <Menu /> : <PanelLeft />}
          </button>
          <small>
            {admin ? "管理端" : "学习端"} <ChevronRight />
          </small>
          <b>{current[1]}</b>
          <div className="spacer" />
          <button
            aria-label="全局搜索"
            className="icon"
            onClick={() => show("搜索")}
          >
            <Search />
          </button>
          <button
            aria-label="切换主题"
            className="icon"
            onClick={() => {
              localStorage.theme = dark ? "light" : "dark";
              theme(!dark);
            }}
          >
            {dark ? <Sun /> : <Moon />}
          </button>
          <button
            aria-label="消息通知"
            className="icon"
            onClick={() => show("消息通知")}
          >
            <Bell />
            {me.messages.some((m: Row) => !m.read) && <i />}
          </button>
          <button className="profile" onClick={() => show("个人账号")}>
            <span>{me.name.slice(0, 1)}</span>
            <b>{me.name}</b>
          </button>
        </header>
        <main key={loc.pathname}>
          <PageView />
        </main>
        {!admin &&
          !(
            current[0] === "/learn" &&
            new URLSearchParams(loc.search).has("course")
          ) && (
            <nav className="mobile-dock" aria-label="学习快捷导航">
              {allowed
                .filter((p) => !p[4])
                .map(([path, name, Icon], i) => (
                  <Link
                    key={path}
                    aria-current={current[0] === path ? "page" : undefined}
                    to={path}
                    onClick={() => {
                      menu(false);
                      window.scrollTo(0, 0);
                    }}
                  >
                    <Icon />
                    <span>
                      {["首页", "课程", "任务", "实操", "岗位", "我的"][i] ||
                        name}
                    </span>
                  </Link>
                ))}
            </nav>
          )}
      </div>
      {pop && (
        <Dialog title={pop} close={close}>
          {pop === "个人账号" ? (
            <div className="stack">
              <p>
                {me.name} · {me.login} · {me.roleNames.join(" / ")}
              </p>
              <button onClick={() => show("修改密码")}>
                <KeyRound />
                修改密码
              </button>
              <button
                onClick={async () => {
                  await api("logout");
                  qc.clear();
                  location.assign("/");
                }}
              >
                <LogOut />
                退出登录
              </button>
            </div>
          ) : pop === "修改密码" ? (
            <Editor
              save={async (v) => {
                await api("password", v);
                close();
              }}
            >
              <Input label="当前密码" name="old" type="password" />
              <Input
                label="新密码（至少 10 位）"
                name="new"
                minLength={10}
                type="password"
              />
            </Editor>
          ) : pop === "搜索" ? (
            <div className="stack">
              <input
                autoFocus
                placeholder="搜索功能、课程、课件正文和字幕"
                maxLength={100}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.nativeEvent.isComposing) lookup();
                }}
                value={term}
                onChange={(e) => search(e.target.value)}
              />
              {term.trim() && (
                <button className="primary" onClick={lookup}>
                  <Search />
                  在课程和课件中搜索
                </button>
              )}
              {allowed
                .filter((p) => p[1].includes(term))
                .map((p) => (
                  <button
                    key={p[0]}
                    onClick={() => {
                      nav(p[0]);
                      close();
                    }}
                  >
                    {p[1]}
                  </button>
                ))}
            </div>
          ) : (
            <div className="stack">
              {me.messages.length ? (
                <>
                  <button
                    onClick={() =>
                      run(() => api("read", {}), "已全部标记为已读")
                    }
                  >
                    全部已读
                  </button>
                  {me.messages.map((m: Row) => (
                    <article key={m.id}>
                      <small>
                        {date(m.created)} {m.read ? "已读" : "未读"}
                      </small>
                      <p>{m.body}</p>
                    </article>
                  ))}
                </>
              ) : (
                <Empty />
              )}
            </div>
          )}
        </Dialog>
      )}
    </div>
  );
}
function App() {
  const q = useData("me", 60000);
  if (q.error && q.error.message === "请登录或重新登录") return <Login />;
  if (!q.data) return <Status q={q} />;
  return (
    <UserContext.Provider value={q.data}>
      <Shell />
    </UserContext.Provider>
  );
}
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={qc}>
    <BrowserRouter>
      <App />
      <Toast />
    </BrowserRouter>
  </QueryClientProvider>,
);
