import {
  useState,
  useEffect,
  useRef,
  type ReactNode,
  type FormEvent,
  createContext,
  useContext,
} from "react";
import { QueryClient, useQuery } from "@tanstack/react-query";
import { X, Search, Inbox, ChevronLeft, ChevronRight } from "lucide-react";
export type Row = Record<string, any>;
export const qc = new QueryClient({
  defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } },
});
export const UserContext = createContext<Row>({});
export const useMe = () => useContext(UserContext);
export const date = (n: number) =>
  new Date(n * 1000).toLocaleString("zh-CN", { hour12: false });
export const span = (n: number) =>
  n > 0 && n < 1
    ? "不足 1 秒"
    : n < 60
      ? Math.floor(n) + " 秒"
      : Math.floor(n / 60) + " 分 " + Math.floor(n % 60) + " 秒";
export function notify(message: string, error = false) {
  window.dispatchEvent(
    new CustomEvent("toast", { detail: { message, error } }),
  );
}
export function Toast() {
  const [info, set] = useState<Row>();
  useEffect(() => {
    let timer: number;
    function show(e: any) {
      set(e.detail);
      clearTimeout(timer);
      timer = window.setTimeout(() => set(undefined), 4200);
    }
    window.addEventListener("toast", show);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("toast", show);
    };
  }, []);
  return info ? (
    <div role="status" className={"toast " + (info.error ? "danger" : "")}>
      {info.message}
    </div>
  ) : null;
}
export async function api(
  path: string,
  body?: any,
  method = body === undefined ? "GET" : "POST",
) {
  const binary = body instanceof Blob;
  const r = await fetch("/api/" + path, {
    method,
    headers: {
      "X-MotorLearn": "1",
      ...(!binary ? { "Content-Type": "application/json" } : {}),
    },
    body: binary ? body : JSON.stringify(body),
  });
  if (!r.ok) {
    if (r.status === 401 && path !== "login" && path !== "me") {
      qc.clear();
      location.assign("/");
    }
    throw new Error(
      (await r.json().catch(() => ({}))).detail || "服务暂时不可用",
    );
  }
  return r.json();
}
export function useData(path: string, interval?: number) {
  return useQuery({
    queryKey: [path],
    queryFn: () => api(path),
    enabled: !!path,
    refetchInterval: interval || false,
  });
}
export async function run(action: () => Promise<any>, message = "已保存") {
  try {
    await action();
    await qc.invalidateQueries();
    if (message) notify(message);
    return true;
  } catch (e: any) {
    notify(e.message, true);
    return false;
  }
}
export function Empty({ text = "暂无记录" }: { text?: string }) {
  return (
    <div className="empty">
      <Inbox size={30} />
      {text}
    </div>
  );
}
export function Status({ q }: { q: any }) {
  return q.error ? (
    <div role="alert" className="empty">
      {q.error.message}
      <button onClick={() => q.refetch()}>重试</button>
    </div>
  ) : q.isLoading ? (
    <div className="empty">正在加载…</div>
  ) : null;
}
export function Title({
  title,
  desc,
  children,
}: {
  title: string;
  desc?: string;
  children?: ReactNode;
}) {
  return (
    <div className="row between heading">
      <div>
        <h1>{title}</h1>
        {desc && <small>{desc}</small>}
      </div>
      <div className="row">{children}</div>
    </div>
  );
}
export function Dialog({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  return (
    <dialog ref={ref} onCancel={close} aria-label={title}>
      <div className="row between">
        <h2>{title}</h2>
        <button className="icon" aria-label="关闭" onClick={close}>
          <X />
        </button>
      </div>
      {children}
    </dialog>
  );
}
export function Editor({
  save,
  children,
  label = "保存",
}: {
  save: (v: Row) => Promise<any>;
  children: ReactNode;
  label?: string;
}) {
  const [busy, set] = useState(false),
    [error, err] = useState("");
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    set(true);
    err("");
    const f = new FormData(e.currentTarget);
    const data: Row = {};
    f.forEach((v, k) => {
      data[k] = k.endsWith("[]") ? f.getAll(k) : v;
    });
    try {
      await save(data);
      await qc.invalidateQueries();
    } catch (e: any) {
      err(e.message);
    } finally {
      set(false);
    }
  }
  return (
    <form onSubmit={submit} className="stack">
      {children}
      {error && (
        <div className="danger" role="alert">
          {error}
        </div>
      )}
      <button className="primary" disabled={busy}>
        {busy ? "处理中…" : label}
      </button>
    </form>
  );
}
export function Input({ label, name, ...rest }: any) {
  return (
    <label>
      {label}
      <input name={name} required {...rest} />
    </label>
  );
}
export function Select({
  label,
  name,
  options,
  value,
  optional = false,
}: {
  label: string;
  name: string;
  options: Row[];
  value?: any;
  optional?: boolean;
}) {
  return (
    <label>
      {label}
      <select name={name} defaultValue={value ?? ""} required={!optional}>
        <option value="">{optional ? "无" : "请选择"}</option>
        {options.map((i) => (
          <option key={i.id} value={i.id}>
            {i.name || i.title}
          </option>
        ))}
      </select>
    </label>
  );
}
export function Checks({
  title,
  name,
  options,
  values = [],
}: {
  title: string;
  name: string;
  options: Row[];
  values?: any[];
}) {
  return (
    <fieldset>
      <legend>{title}</legend>
      {options.length ? (
        options.map((i) => (
          <label key={i.id} className="check">
            <input
              type="checkbox"
              name={name + "[]"}
              value={i.id}
              defaultChecked={values.includes(i.id)}
            />
            {i.name || i.title}
          </label>
        ))
      ) : (
        <small>暂无可选项</small>
      )}
    </fieldset>
  );
}
export function Table({
  rows,
  cols,
  empty,
}: {
  rows: Row[];
  cols: Record<string, string | ((r: Row) => ReactNode)>;
  empty?: string;
}) {
  const [q, set] = useState(""),
    [sort, by] = useState(""),
    [dir, rev] = useState(1),
    [page, go] = useState(0);
  const items = rows.filter((r) =>
    Object.values(r).join(" ").toLowerCase().includes(q.toLowerCase()),
  );
  if (sort)
    items.sort(
      (a, b) =>
        dir *
        String(a[sort]).localeCompare(String(b[sort]), "zh", { numeric: true }),
    );
  const pages = Math.max(1, Math.ceil(items.length / 10)),
    p = Math.min(page, pages - 1);
  return (
    <section>
      <div className="row between">
        <div className="search">
          <Search />
          <input
            aria-label="筛选列表"
            placeholder="搜索或筛选"
            value={q}
            onChange={(e) => {
              set(e.target.value);
              go(0);
            }}
          />
        </div>
        <small>共 {items.length} 条</small>
      </div>
      {!items.length ? (
        <Empty text={empty} />
      ) : (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {Object.entries(cols).map(([k, v]) => (
                  <th key={k}>
                    {typeof v === "string" ? (
                      <button
                        className="link"
                        onClick={() => {
                          rev(sort === v ? -dir : 1);
                          by(v);
                        }}
                      >
                        {k} {sort === v ? (dir > 0 ? "↑" : "↓") : "↕"}
                      </button>
                    ) : (
                      k
                    )}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {items.slice(p * 10, p * 10 + 10).map((r, i) => (
                <tr key={r.id ?? i}>
                  {Object.entries(cols).map(([k, v]) => (
                    <td key={k}>{typeof v === "string" ? r[v] : v(r)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {pages > 1 && (
        <div className="row end">
          <button disabled={!p} onClick={() => go(p - 1)} aria-label="上一页">
            <ChevronLeft />
          </button>
          {p + 1} / {pages}
          <button
            disabled={p + 1 >= pages}
            onClick={() => go(p + 1)}
            aria-label="下一页"
          >
            <ChevronRight />
          </button>
        </div>
      )}
    </section>
  );
}
