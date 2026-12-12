import { useEffect, useState, useRef } from "react";
import { Maximize, Download, ZoomIn, ZoomOut } from "lucide-react";
import worker from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import { Status, useData, type Row } from "./ui";
export type Cursor = { position: number; playing: boolean; ready: boolean };
type Props = { id: number; start?: number; cursor?: { current: Cursor } };
export function Viewer({ id, start = 0, cursor }: Props) {
  const q = useData("access/" + id, 720000),
    data = q.data;
  const [loaded, setLoaded] = useState(false);
  const [page, go] = useState(Math.max(1, Math.round(start))),
    [zoom, scale] = useState(1),
    [height, quality] = useState(0),
    [text, set] = useState(""),
    [error, err] = useState("");
  const canvas = useRef<HTMLCanvasElement>(null),
    media = useRef<HTMLVideoElement & HTMLAudioElement>(null),
    box = useRef<HTMLDivElement>(null);
  const initial = useRef(start),
    base = data?.base,
    kind = data?.kind,
    info = data?.info;
  useEffect(() => {
    if (!base) return;
    let cancelled = false,
      clean = () => {};
    const current = cursor?.current;
    const ready = (pos: number) => {
      if (current && !cancelled) {
        current.ready = true;
        current.position = pos;
      }
    };
    async function load() {
      if (["pdf", "office"].includes(kind)) {
        const pdf = await import("pdfjs-dist");
        if (cancelled) return;
        pdf.GlobalWorkerOptions.workerSrc = worker;
        const loading = pdf.getDocument({
          url: base + "preview.pdf",
        });
        let render: any;
        clean = () => {
          render?.cancel();
          void loading.destroy();
        };
        const doc = await loading.promise,
          p = await doc.getPage(page);
        if (cancelled || !canvas.current) return;
        const view = p.getViewport({
          scale: 1800 / Math.max(p.view[2], p.view[3]),
        });
        canvas.current.width = view.width;
        canvas.current.height = view.height;
        render = p.render({ canvas: canvas.current, viewport: view });
        await render.promise;
        ready(page);
      } else if (kind === "text") {
        const res = await fetch(base + "content.txt");
        if (!res.ok) throw Error();
        set(await res.text());
        ready(1);
      } else if (media.current) {
        const el = media.current,
          resume = !el.paused;
        const from = el.currentTime || initial.current;
        setLoaded(false);
        el.onloadedmetadata = () => {
          setLoaded(true);
          el.currentTime = from;
          ready(from);
          if (resume) void el.play();
        };
        el.ontimeupdate = () => {
          initial.current = el.currentTime;
          ready(el.currentTime);
        };
        el.onplaying = () => {
          if (current) current.playing = true;
        };
        el.onpause = el.onwaiting = () => {
          if (current) current.playing = false;
        };
        if (kind === "audio") {
          el.src = base + "audio.m4a";
          return;
        }
        const url = base + (height || info.heights.at(-1)) + ".m3u8";
        if (el.canPlayType("application/vnd.apple.mpegurl")) el.src = url;
        else {
          const Hls = (await import("hls.js")).default;
          if (cancelled) return;
          const hls = new Hls();
          clean = () => hls.destroy();
          hls.loadSource(url);
          hls.attachMedia(el);
          hls.on(Hls.Events.ERROR, (_, e) => {
            if (e.fatal) err("播放失败，请刷新后重试");
          });
        }
      } else ready(1);
    }
    if (current) current.ready = false;
    load().catch(() => {
      if (!cancelled) err("课件加载失败，请刷新后重试");
    });
    return () => {
      cancelled = true;
      clean();
    };
  }, [base, page, height]);
  if (!data) return <Status q={q} />;
  const doc = ["office", "pdf"].includes(kind);
  return (
    <div className="viewer stack" ref={box}>
      <div className="row between">
        <div className="row">
          {doc && (
            <>
              <button disabled={page === 1} onClick={() => go(page - 1)}>
                上一页
              </button>
              <b>
                {page} / {info.pages}
              </b>
              <button
                disabled={page >= info.pages}
                onClick={() => go(page + 1)}
              >
                下一页
              </button>
              <button
                className="icon"
                aria-label="缩小"
                onClick={() => scale(Math.max(0.5, zoom - 0.25))}
              >
                <ZoomOut />
              </button>
              <button
                className="icon"
                aria-label="放大"
                onClick={() => scale(Math.min(3, zoom + 0.25))}
              >
                <ZoomIn />
              </button>
            </>
          )}
          {kind === "video" &&
            info.heights.map((h: number) => (
              <button
                key={h}
                className={
                  (height || info.heights.at(-1)) === h ? "active" : ""
                }
                onClick={() => quality(h)}
              >
                {h}P
              </button>
            ))}
          {["video", "audio"].includes(kind) && (
            <label className="row">
              倍速
              <select
                style={{ width: "auto" }}
                defaultValue="1"
                onChange={(e) => {
                  if (media.current)
                    media.current.playbackRate = +e.target.value;
                }}
              >
                {[0.75, 1, 1.25, 1.5, 2].map((n) => (
                  <option key={n}>{n}</option>
                ))}
              </select>
            </label>
          )}
        </div>
        <div className="row">
          {data.download && (
            <a className="btn" href={base + "original"}>
              <Download />
              原件
            </a>
          )}
          <button
            aria-label="全屏"
            onClick={() =>
              document.fullscreenElement
                ? document.exitFullscreen()
                : box.current?.requestFullscreen()
            }
          >
            <Maximize />
          </button>
        </div>
      </div>
      {kind === "video" && !loaded && !error && <small>正在载入视频…</small>}
      {error && <div className="danger">{error}</div>}
      {kind === "office" && (
        <small>
          静态预览不保留演示动画、嵌入音视频与交互效果。请按授权查看原件。
        </small>
      )}
      {doc && (
        <div className="paper">
          <canvas ref={canvas} style={{ width: zoom * 100 + "%" }} />
        </div>
      )}
      {kind === "video" && (
        <video
          playsInline
          controls={loaded}
          ref={media}
          poster={base + "cover.jpg"}
        />
      )}
      {kind === "audio" && <audio controls ref={media} />}
      {kind === "text" && <pre>{text}</pre>}
      {kind === "image" && <img src={base + "image.png"} alt="图片课件" />}
      {kind === "archive" && <small>压缩附件仅可在授权后下载原件。</small>}
    </div>
  );
}
