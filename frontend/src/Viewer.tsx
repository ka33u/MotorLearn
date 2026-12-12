import {
  useEffect,
  useState,
  useRef,
  type RefObject,
  type CSSProperties,
  type PointerEvent as ReactPointerEvent,
} from "react";
import {
  Maximize,
  Minimize,
  GalleryHorizontal,
  Search,
  X,
  Crosshair,
  ChevronUp,
  ChevronDown,
  Download,
  ZoomIn,
  ZoomOut,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";
import type { PDFDocumentProxy, RenderTask, TextLayer } from "pdfjs-dist";
import worker from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import { api, notify, type Row } from "./ui";
import { SlidePlayer } from "./SlidePlayer";
import { Watermark } from "./Watermark";
import { Media } from "./Media";
import "./reader.css";

export type Cursor = {
  position: number;
  playing: boolean;
  ready: boolean;
  seek?: (page: number) => void;
  signal?: (event: "ready" | "seek" | "pause" | "play") => void;
};
type Props = {
  id: number;
  find?: string;
  start?: number;
  cursor?: RefObject<Cursor>;
};
export function ready(cursor: Cursor, pos: number) {
  cursor.position = pos;
  cursor.ready = true;
  cursor.signal?.("ready");
}
export function Viewer({ id, start = 0, cursor, find }: Props) {
  const fallback = useRef<Cursor>({
    position: start,
    ready: false,
    playing: false,
  });
  const current = (cursor ?? fallback).current;
  const box = useRef<HTMLDivElement>(null);
  const [fullscreen, present] = useState(false);
  useEffect(() => {
    function change() {
      present(!!box.current && document.fullscreenElement === box.current);
    }
    document.addEventListener("fullscreenchange", change);
    return () => document.removeEventListener("fullscreenchange", change);
  }, []);
  const [data, set] = useState<Row>();
  const [attempt, retry] = useState(0);
  const [error, report] = useState("");
  function err(message: string) {
    current.ready = false;
    current.playing = false;
    report(message);
  }
  const [moving, animate] = useState(
    () => !window.matchMedia("(prefers-reduced-motion: reduce)").matches,
  );
  const [text, setText] = useState("");
  const kind = data?.kind,
    info = data?.info,
    base = data?.base;
  // A note or rating invalidates the catalogue, but must not restart the player.
  useEffect(() => {
    let active = true,
      timer = 0,
      expires = 0,
      pending = false;
    async function refresh() {
      if (!active || pending || Date.now() < expires) return;
      pending = true;
      try {
        const row = await api("access/" + id);
        if (!active) return;
        set(row);
        expires = Date.now() + 720000;
        timer = window.setTimeout(refresh, 720100);
      } catch (e: any) {
        if (active) {
          current.ready = false;
          err(e.message);
        }
      } finally {
        pending = false;
      }
    }
    void refresh();
    document.addEventListener("visibilitychange", refresh);
    return () => {
      active = false;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [id, attempt]);
  useEffect(() => {
    if (!base) return;
    const controller = new AbortController();
    if (kind === "text") {
      fetch(base + "content.txt", { signal: controller.signal })
        .then((r) => {
          if (!r.ok) throw Error();
          return r.text();
        })
        .then((s) => {
          if (!controller.signal.aborted) {
            setText(s);
            ready(current, 1);
          }
        })
        .catch(() => {
          if (!controller.signal.aborted) err("文本读取失败");
        });
    }
    return () => controller.abort();
  }, [base, kind]);
  if (error)
    return (
      <div className="row" role="alert">
        {error}
        <button
          onClick={() => {
            set(undefined);
            err("");
            retry((v) => v + 1);
          }}
        >
          重新加载
        </button>
      </div>
    );
  if (!data) return <small role="status">正在获取课件…</small>;
  const actions = (
    <div className="row reader-actions">
      {data.download && (
        <a className="btn" href={base + "original"}>
          <Download />
          原件
        </a>
      )}
      {document.fullscreenEnabled && (
        <button
          className="icon"
          aria-label={fullscreen ? "退出全屏" : "全屏"}
          title="切换全屏"
          onClick={async () => {
            try {
              if (document.fullscreenElement) await document.exitFullscreen();
              else await box.current?.requestFullscreen();
            } catch {
              notify("当前设备无法进入全屏", true);
            }
          }}
        >
          {fullscreen ? <Minimize /> : <Maximize />}
        </button>
      )}
    </div>
  );
  const props = { data, current, actions, err };
  return (
    <div
      className={
        "viewer stack" +
        (fullscreen && ["pdf", "office"].includes(kind) ? " presenting" : "")
      }
      ref={box}
    >
      {kind === "office" || kind === "pdf" ? (
        <Paper {...props} fullscreen={fullscreen} find={find} />
      ) : kind === "video" || kind === "audio" ? (
        <Media {...props} />
      ) : (
        <>
          <div className="row between">
            <small>
              {kind === "text"
                ? info.encoding || "UTF-8"
                : kind === "image"
                  ? "图片课件"
                  : "压缩附件"}
            </small>
            {info.animated && (
              <button onClick={() => animate(!moving)}>
                {moving ? "查看静态首帧" : "播放动图"}
              </button>
            )}
            {actions}
          </div>
          {kind === "text" && (
            <Watermark mark={data.watermark}>
              <pre>{text}</pre>
            </Watermark>
          )}
          {kind === "image" && (
            <Watermark mark={data.watermark}>
              <img
                src={
                  base + (info.animated && moving ? "motion.webp" : "image.png")
                }
                alt="图片课件"
                onLoad={() => ready(current, 1)}
                onError={() => err("图片加载失败")}
              />
            </Watermark>
          )}
          {kind === "archive" && <small>压缩附件仅可在授权后下载原件。</small>}
        </>
      )}
      {info.warnings?.map((message: string) => (
        <small className="reader-hint" key={message}>
          {message}
        </small>
      ))}
      {kind === "office" && !info.warnings?.length && (
        <small>Office 静态预览，动画及交互效果请按授权查看原件。</small>
      )}
    </div>
  );
}
export type ViewProps = {
  data: Row;
  current: Cursor;
  actions: React.ReactNode;
  err: (message: string) => void;
};
function Paper({
  data,
  current,
  actions,
  err,
  fullscreen,
  find,
}: ViewProps & { fullscreen: boolean; find?: string }) {
  const pages = data.info.pages;
  const [active, open] = useState<{ url: string; doc: PDFDocumentProxy }>();
  // Small previews stream in full on first load. Only ranged documents need a fresh URL.
  const ranged = data.preview_size > 16 * 1024 ** 2;
  const initial = useRef(data.base);
  const source = ranged ? data.base : initial.current;
  const doc = active?.url === source ? active?.doc : undefined;
  const [page, go] = useState(() =>
    Math.min(pages, Math.max(1, Math.floor(current.position))),
  );
  const [shown, mark] = useState(0);
  const [normalZoom, changeNormal] = useState(1);
  const [showZoom, changeShow] = useState(1);
  const [zoom, scale] = fullscreen
    ? [showZoom, changeShow]
    : [normalZoom, changeNormal];
  const [panel, toggle] = useState<"pages" | "find" | null>(
    find?.trim() ? "find" : null,
  );
  const [query, search] = useState(find?.trim().slice(0, 150) || "");
  const [hits, result] = useState<number | null>(null);
  const [hit, select] = useState(0);
  const [ratio, aspect] = useState(1);
  const [laser, point] = useState(false);
  const dot = useRef<HTMLSpanElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const searching = panel === "find" && !!query.trim();
  function move(e: ReactPointerEvent<HTMLDivElement>) {
    const spot = dot.current;
    if (!spot) return;
    if (!(e.target as Element).closest(".paper")) {
      spot.hidden = true;
      return;
    }
    const area = e.currentTarget.getBoundingClientRect();
    spot.style.transform =
      "translate(" +
      (e.clientX - area.left) +
      "px," +
      (e.clientY - area.top) +
      "px)";
    spot.hidden = false;
  }
  function pick(n: number) {
    if (n < 1 || n > pages || !Number.isInteger(n)) return;
    if (panel === "pages") toggle(null);
    go(n);
  }
  useEffect(() => {
    point(false);
    changeShow(1);
  }, [fullscreen]);
  useEffect(() => {
    if (dot.current) dot.current.hidden = true;
    result(null);
    select(0);
  }, [page, panel, query]);
  useEffect(() => {
    if (!find?.trim()) return;
    search(find.trim().slice(0, 150));
    toggle("find");
  }, [find]);
  const canvas = useRef<HTMLCanvasElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const loading = !doc || page !== shown;
  useEffect(() => {
    let stopped = false,
      destroy = () => {};
    current.ready = false;
    async function load() {
      const pdf = await import("pdfjs-dist");
      if (stopped) return;
      pdf.GlobalWorkerOptions.workerSrc = worker;
      const task = pdf.getDocument({
        url: source + "preview.pdf",
        disableRange: !ranged,
      });
      destroy = () => {
        void task.destroy();
      };
      const instance = await task.promise;
      if (!stopped) open({ url: source, doc: instance });
    }
    load().catch(() => {
      if (!stopped) err("文档加载失败，请检查网络后重试");
    });
    return () => {
      stopped = true;
      destroy();
    };
  }, [source]);
  useEffect(() => {
    if (!doc) return;
    let cancelled = false,
      rendering: RenderTask | undefined;
    current.ready = false;
    async function paint() {
      const p = await doc!.getPage(page);
      if (cancelled || !canvas.current) return;
      const original = p.getViewport({ scale: 1 });
      const view = p.getViewport({
        scale: 1920 / Math.max(original.width, original.height),
      });
      const el = canvas.current;
      el.width = view.width;
      el.height = view.height;
      rendering = p.render({ canvas: el, viewport: view });
      await rendering.promise;
      if (cancelled) return;
      if (shown !== page) stage.current?.scrollTo(0, 0);
      aspect(original.width / original.height);
      mark(page);
      ready(current, page);
      p.cleanup();
    }
    paint().catch(() => {
      if (!cancelled) err("无法显示这一页，请重新加载");
    });
    return () => {
      cancelled = true;
      rendering?.cancel();
    };
  }, [doc, page]);
  useEffect(() => {
    current.seek = pick;
    function arrow(e: KeyboardEvent) {
      if (
        loading ||
        e.defaultPrevented ||
        e.isComposing ||
        e.altKey ||
        e.metaKey ||
        e.ctrlKey ||
        e.shiftKey ||
        (e.target as HTMLElement)?.closest?.(
          "input,textarea,select,[contenteditable]",
        )
      )
        return;
      if (e.key === "Escape") {
        if (laser) point(false);
        else toggle(null);
      }
      if (
        ["ArrowLeft", "ArrowRight"].includes(e.key) ||
        (fullscreen && ["PageUp", "PageDown"].includes(e.key))
      ) {
        e.preventDefault();
        current.seek?.(
          page + (["ArrowLeft", "PageUp"].includes(e.key) ? -1 : 1),
        );
      }
    }
    window.addEventListener("keydown", arrow);
    return () => {
      current.seek = undefined;
      window.removeEventListener("keydown", arrow);
    };
  }, [page, loading, pages, panel, laser, fullscreen]);
  return (
    <>
      <div className="row between reader-toolbar document-tools">
        <div className="row page-turn">
          <button
            aria-label="上一页"
            title="上一页 ←"
            disabled={loading || page <= 1}
            onClick={() => pick(page - 1)}
          >
            <ChevronLeft />
            <span>上一页</span>
          </button>
          <b aria-live="polite">
            {page} / {pages}
          </b>
          <button
            aria-label="下一页"
            title="下一页 →"
            disabled={loading || page >= pages}
            onClick={() => pick(page + 1)}
          >
            <span>下一页</span>
            <ChevronRight />
          </button>
        </div>
        <form
          className="row page-jump"
          onSubmit={(e) => {
            e.preventDefault();
            const form = e.currentTarget;
            current.seek?.(Number(new FormData(form).get("page")));
            form.reset();
          }}
        >
          <input
            name="page"
            inputMode="numeric"
            type="number"
            placeholder="页码"
            aria-label="跳转页码"
            min={1}
            max={pages}
            required
          />
          <button disabled={loading}>跳转</button>
        </form>
        <div className="row page-zoom">
          <button
            className="icon"
            aria-label="缩小"
            disabled={zoom <= 0.5}
            onClick={() => scale(zoom - 0.25)}
          >
            <ZoomOut />
          </button>
          <button
            className="zoom-value"
            aria-label={fullscreen ? "适应整页" : "适应宽度"}
            title={fullscreen ? "适应整页" : "适应宽度"}
            onClick={() => scale(1)}
          >
            {zoom * 100}%
          </button>
          <button
            className="icon"
            aria-label="放大"
            disabled={zoom >= 3}
            onClick={() => scale(zoom + 0.25)}
          >
            <ZoomIn />
          </button>
        </div>
        <div className="row page-tools">
          <button
            aria-label="缩略图"
            title="缩略图"
            aria-expanded={panel === "pages"}
            disabled={loading}
            onClick={() => toggle(panel === "pages" ? null : "pages")}
          >
            <GalleryHorizontal />
            <span>缩略图</span>
          </button>
          <button
            aria-label="页内查找"
            title="页内查找"
            aria-expanded={panel === "find"}
            disabled={loading}
            onClick={() => {
              if (panel === "find") toggle(null);
              else {
                toggle("find");
                requestAnimationFrame(() => input.current?.focus());
              }
            }}
          >
            <Search />
            <span>查找</span>
          </button>
          <button
            aria-label="激光笔"
            aria-pressed={laser}
            title="激光笔 · 在页面上移动或拖动"
            onClick={() => point(!laser)}
          >
            <Crosshair />
            <span>激光笔</span>
          </button>
        </div>
        {actions}
      </div>
      {panel === "pages" && doc && (
        <Thumbnails
          doc={doc}
          page={page}
          pages={pages}
          mark={data.watermark}
          pick={pick}
        />
      )}
      {panel === "find" && (
        <div className="reader-find" role="search" aria-label="页内查找">
          <input
            ref={input}
            type="search"
            placeholder="查找本页文字"
            aria-label="查找本页文字"
            maxLength={150}
            value={query}
            onChange={(e) => search(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                e.preventDefault();
                toggle(null);
              }
              if (e.key === "Enter" && hits && hits > 0)
                select((hit + (e.shiftKey ? -1 : 1) + hits) % hits);
            }}
          />
          <small role="status">
            {!searching
              ? "仅查本页"
              : hits === null
                ? "查找中…"
                : hits === -1
                  ? "本页无可定位文字"
                  : hits === -2
                    ? "本页文字过多或无法读取"
                    : hits === 0
                      ? "未找到"
                      : hit +
                        1 +
                        " / " +
                        hits +
                        (hits === 100 ? "（最多 100）" : "")}
          </small>
          <div className="row">
            <button
              className="icon"
              aria-label="上一个匹配"
              disabled={!hits || hits < 2}
              onClick={() => hits && select((hit + hits - 1) % hits)}
            >
              <ChevronUp />
            </button>
            <button
              className="icon"
              aria-label="下一个匹配"
              disabled={!hits || hits < 2}
              onClick={() => hits && select((hit + 1) % hits)}
            >
              <ChevronDown />
            </button>
            <button
              className="icon"
              aria-label="关闭查找"
              onClick={() => toggle(null)}
            >
              <X />
            </button>
          </div>
        </div>
      )}
      <div
        className={"reader-screen" + (laser ? " laser-active" : "")}
        style={{ "--reader-ratio": ratio } as CSSProperties}
        onPointerMove={move}
        onPointerDown={move}
        onPointerUp={(e) => {
          if (dot.current && e.pointerType !== "mouse")
            dot.current.hidden = true;
        }}
        onPointerLeave={() => {
          if (dot.current) dot.current.hidden = true;
        }}
        onPointerCancel={() => {
          if (dot.current) dot.current.hidden = true;
        }}
      >
        {laser && (
          <span aria-hidden="true" className="laser-dot" hidden ref={dot} />
        )}
        <SlidePlayer
          mark={data.watermark}
          key={page}
          base={data.base}
          page={page}
          steps={data.info.steps?.[page] || 0}
          zoom={zoom}
          finding={panel === "find"}
          onStart={() => toggle(null)}
          loading={loading}
        >
          <Watermark mark={data.watermark}>
            <div className="paper" ref={stage} aria-busy={loading}>
              {loading && <span role="status">正在读取第 {page} 页…</span>}
              <div
                className="pdf-sheet"
                style={{
                  width: "calc(var(--reader-fit, 100%) * " + zoom + ")",
                  visibility: loading ? "hidden" : "visible",
                }}
              >
                <canvas aria-label={"第 " + page + " 页"} ref={canvas} />
                {doc && !loading && searching && (
                  <PageHits
                    doc={doc}
                    page={page}
                    query={query}
                    hit={hit}
                    result={result}
                  />
                )}
              </div>
            </div>
          </Watermark>
        </SlidePlayer>
      </div>
    </>
  );
}

// One six-page batch on demand. Thumbnails never signal readiness to the progress tracker.
function Thumbnails({
  doc,
  page,
  pages,
  mark,
  pick,
}: {
  doc: PDFDocumentProxy;
  page: number;
  pages: number;
  mark?: string;
  pick: (n: number) => void;
}) {
  const [batch, show] = useState(Math.floor((page - 1) / 6));
  const start = batch * 6 + 1;
  const end = Math.min(pages, start + 5);
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const targets = host.current!.querySelectorAll("canvas");
    let stopped = false,
      rendering: RenderTask | undefined;
    async function draw() {
      for (let n = start; n <= end && !stopped; n++) {
        const c = targets[n - start];
        try {
          const p = await doc.getPage(n);
          if (stopped) return;
          const raw = p.getViewport({ scale: 1 });
          const viewport = p.getViewport({
            scale: 220 / Math.max(raw.width, raw.height),
          });
          c.width = viewport.width;
          c.height = viewport.height;
          rendering = p.render({ canvas: c, viewport });
          await rendering.promise;
          if (!stopped) c.dataset.ready = "true";
          if (n !== page) p.cleanup();
        } catch {
          if (!stopped) c.hidden = true;
        }
      }
    }
    void draw();
    return () => {
      stopped = true;
      rendering?.cancel();
    };
  }, [doc, start, end, page]);
  return (
    <div className="reader-strip" role="group" aria-label="缩略图导航">
      <div className="row between">
        <button
          className="icon"
          disabled={batch === 0}
          onClick={() => show(batch - 1)}
          aria-label="上一组缩略图"
        >
          <ChevronLeft />
        </button>
        <small aria-live="polite">
          第 {start}–{end} 页 · 共 {pages} 页
        </small>
        <button
          className="icon"
          disabled={end === pages}
          onClick={() => show(batch + 1)}
          aria-label="下一组缩略图"
        >
          <ChevronRight />
        </button>
      </div>
      <div ref={host} className="reader-thumbs">
        {Array.from({ length: end - start + 1 }, (_, i) => start + i).map(
          (n) => (
            <button
              key={n}
              aria-current={n === page ? "page" : undefined}
              aria-label={"转到第 " + n + " 页"}
              onClick={() => pick(n)}
            >
              <div className="reader-thumb">
                <canvas aria-hidden="true" />
                {mark && (
                  <span aria-hidden="true">
                    {mark.split("·").at(-1)?.trim()}
                  </span>
                )}
              </div>
              {n}
            </button>
          ),
        )}
      </div>
    </div>
  );
}

function fold(value: string) {
  return value
    .normalize("NFKC")
    .toLowerCase()
    .replace(/[\s\u00ad\u200b\ufeff]/gu, "");
}

// A match can cross multiple text runs. Keep UTF-16 offsets so marks land on whole glyphs.
function highlight(layer: TextLayer, query: string) {
  const needle = fold(query);
  let text = "";
  const starts: number[] = [],
    ends: number[] = [],
    nodes: number[] = [];
  const runs = layer.textContentItemsStr;
  const spans = layer.textDivs;
  for (let i = 0; i < runs.length; i++) {
    const value = runs[i];
    if (spans[i].childElementCount) spans[i].textContent = value;
    let offset = 0;
    for (const char of value) {
      const unit = fold(char);
      text += unit;
      for (let k = 0; k < unit.length; k++) {
        starts.push(offset);
        ends.push(offset + char.length);
        nodes.push(i);
      }
      offset += char.length;
    }
  }
  let from = 0;
  const hits: HTMLElement[][] = [];
  if (!needle) return hits;
  while (hits.length < 100) {
    const pos = text.indexOf(needle, from);
    if (pos < 0) break;
    from = pos + needle.length;
    const group: HTMLElement[] = [];
    for (let i = pos; i < from; ) {
      let j = i + 1;
      while (j < from && nodes[j] === nodes[i]) j++;
      const span = spans[nodes[i]];
      const marker = document.createElement("mark");
      const value = runs[nodes[i]];
      const previous = span.lastElementChild as HTMLElement | null;
      const start = previous ? Number(previous.dataset.end) : 0;
      if (starts[i] >= start) {
        if (!previous) span.replaceChildren();
        else span.lastChild?.remove();
        marker.textContent = value.slice(starts[i], ends[j - 1]);
        marker.dataset.end = String(ends[j - 1]);
        span.append(
          value.slice(start, starts[i]),
          marker,
          value.slice(ends[j - 1]),
        );
        group.push(marker);
      }
      i = j;
    }
    if (group.length) hits.push(group);
  }
  return hits;
}

function PageHits({
  doc,
  page,
  query,
  hit,
  result,
}: {
  doc: PDFDocumentProxy;
  page: number;
  query: string;
  hit: number;
  result: (n: number) => void;
}) {
  const host = useRef<HTMLDivElement>(null);
  const [layer, set] = useState<TextLayer | number>();
  const [groups, update] = useState<HTMLElement[][]>([]);
  useEffect(() => {
    const box = host.current!;
    let cancelled = false,
      observer: ResizeObserver | undefined,
      layer: TextLayer | undefined;
    async function paint() {
      const pdf = await import("pdfjs-dist");
      if (cancelled) return;
      const p = await doc.getPage(page);
      if (cancelled) return;
      const content = await p.getTextContent();
      if (cancelled) return;
      if (
        content.items.length > 5000 ||
        content.items.reduce(
          (n, item) => n + ("str" in item ? item.str.length : 0),
          0,
        ) > 100000
      ) {
        set(-2);
        return;
      }
      const target = document.createElement("div");
      const viewport = p.getViewport({ scale: 1 });
      box.replaceChildren(target);
      layer = new pdf.TextLayer({
        textContentSource: content,
        container: target,
        viewport,
      });
      await layer.render();
      if (cancelled) return;
      const rotated = viewport.rotation % 180 !== 0;
      target.style.width =
        (rotated ? viewport.height : viewport.width) / viewport.userUnit + "px";
      target.style.height =
        (rotated ? viewport.width : viewport.height) / viewport.userUnit + "px";
      const offset =
        (
          {
            90: " translateY(-100%)",
            180: " translate(-100%,-100%)",
            270: " translateX(-100%)",
          } as Record<number, string>
        )[viewport.rotation] || "";
      observer = new ResizeObserver(() => {
        target.style.transform =
          "scale(" +
          box.clientWidth / (viewport.width / viewport.userUnit) +
          ") rotate(" +
          viewport.rotation +
          "deg)" +
          offset;
      });
      observer.observe(box);
      set(layer.textContentItemsStr.some((t) => t.trim()) ? layer : -1);
    }
    void paint().catch(() => {
      if (!cancelled) set(-2);
    });
    return () => {
      cancelled = true;
      observer?.disconnect();
      layer?.cancel();
      box.replaceChildren();
    };
  }, [doc, page]);
  useEffect(() => {
    if (!layer) return;
    const timer = setTimeout(() => {
      if (typeof layer === "number") {
        result(layer);
        return;
      }
      const values = highlight(layer, query);
      update(values);
      result(values.length);
    }, 160);
    return () => clearTimeout(timer);
  }, [layer, query, result]);
  useEffect(() => {
    const current = groups[hit];
    if (!current) return;
    const target = current[0];
    for (const mark of current) mark.classList.add("match-current");
    const stage = target.closest(".paper");
    if (stage && stage.clientHeight) {
      const area = stage.getBoundingClientRect();
      const bounds = target.getBoundingClientRect();
      if (
        bounds.top < area.top ||
        bounds.bottom > area.bottom ||
        bounds.left < area.left ||
        bounds.right > area.right
      ) {
        stage.scrollBy(
          bounds.left - area.left - area.width / 2,
          bounds.top - area.top - area.height / 2,
        );
      }
    }
    return () => {
      for (const mark of current) mark.classList.remove("match-current");
    };
  }, [hit, groups]);
  return <div className="pdf-lookup" aria-hidden="true" ref={host} />;
}
