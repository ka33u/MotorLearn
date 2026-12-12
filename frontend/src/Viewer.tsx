import { useEffect, useState, useRef, type RefObject } from "react";
import {
  Maximize,
  Download,
  ZoomIn,
  ZoomOut,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";
import type { PDFDocumentProxy, RenderTask } from "pdfjs-dist";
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
type Props = { id: number; start?: number; cursor?: RefObject<Cursor> };
export function ready(cursor: Cursor, pos: number) {
  cursor.position = pos;
  cursor.ready = true;
  cursor.signal?.("ready");
}
export function Viewer({ id, start = 0, cursor }: Props) {
  const fallback = useRef<Cursor>({
    position: start,
    ready: false,
    playing: false,
  });
  const current = (cursor ?? fallback).current;
  const box = useRef<HTMLDivElement>(null);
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
          aria-label="全屏"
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
          <Maximize />
        </button>
      )}
    </div>
  );
  const props = { data, current, actions, err };
  return (
    <div className="viewer stack" ref={box}>
      {kind === "office" || kind === "pdf" ? (
        <Paper {...props} />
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
function Paper({ data, current, actions, err }: ViewProps) {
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
  const [zoom, scale] = useState(1);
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
    current.seek = (n) => {
      if (n >= 1 && n <= pages) go(n);
    };
    function arrow(e: KeyboardEvent) {
      if (
        loading ||
        e.altKey ||
        e.metaKey ||
        e.ctrlKey ||
        e.shiftKey ||
        (e.target as HTMLElement)?.closest?.(
          "input,textarea,select,[contenteditable]",
        )
      )
        return;
      if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
        e.preventDefault();
        current.seek?.(page + (e.key === "ArrowLeft" ? -1 : 1));
      }
    }
    window.addEventListener("keydown", arrow);
    return () => {
      current.seek = undefined;
      window.removeEventListener("keydown", arrow);
    };
  }, [page, loading, pages]);
  return (
    <>
      <div className="row between reader-toolbar">
        <div className="row page-turn">
          <button
            aria-label="上一页"
            title="上一页 ←"
            disabled={loading || page <= 1}
            onClick={() => go(page - 1)}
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
            onClick={() => go(page + 1)}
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
            aria-label="适应宽度"
            title="适应宽度"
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
        {actions}
      </div>
      <SlidePlayer
        mark={data.watermark}
        key={page}
        base={data.base}
        page={page}
        steps={data.info.steps?.[page] || 0}
        zoom={zoom}
        loading={loading}
      >
        <Watermark mark={data.watermark}>
          <div className="paper" ref={stage} aria-busy={loading}>
            {loading && <span role="status">正在读取第 {page} 页…</span>}
            <canvas
              aria-label={"第 " + page + " 页"}
              ref={canvas}
              style={{
                width: zoom * 100 + "%",
                visibility: loading ? "hidden" : "visible",
              }}
            />
          </div>
        </Watermark>
      </SlidePlayer>
    </>
  );
}
