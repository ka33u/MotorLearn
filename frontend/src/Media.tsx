import { useEffect, useRef, useState } from "react";
import { Captions, RotateCcw, RotateCw } from "lucide-react";
import { notify } from "./ui";
import { Watermark } from "./Watermark";
import type { ViewProps } from "./Viewer";

function clock(seconds: number) {
  const t = Math.floor(seconds);
  return [Math.floor(t / 3600), Math.floor((t % 3600) / 60), t % 60]
    .slice(t >= 3600 ? 0 : 1)
    .map((n) => String(n).padStart(2, "0"))
    .join(":");
}
type Cue = { start: number; text: string };
function Transcript({
  cues,
  seek,
}: {
  cues: Cue[];
  seek: (n: number) => void;
}) {
  const [filter, set] = useState("");
  const [limit, more] = useState(60);
  const matches = cues.filter((c) =>
    c.text.toLowerCase().includes(filter.trim().toLowerCase()),
  );
  return (
    <details className="transcript">
      <summary>搜索字幕 · {cues.length} 条</summary>
      <input
        type="search"
        placeholder="输入关键词，点击字幕跳转"
        aria-label="搜索字幕"
        value={filter}
        onChange={(e) => {
          set(e.target.value);
          more(60);
        }}
      />
      <div>
        {matches.slice(0, limit).map((c, i) => (
          <button key={i} onClick={() => seek(c.start)}>
            <time>{clock(c.start)}</time>
            {c.text}
          </button>
        ))}
        {matches.length > limit && (
          <button onClick={() => more(limit + 60)}>显示更多</button>
        )}
        {!matches.length && <small>没有匹配的字幕</small>}
      </div>
    </details>
  );
}

export function Media({ data, current, actions, err }: ViewProps) {
  const { kind, info, base } = data,
    video = kind === "video",
    caption = info.captions;
  const ref = useRef<HTMLVideoElement & HTMLAudioElement>(null);
  const [height, quality] = useState<number>(
    info.adaptive ? 0 : info.heights?.at(-1),
  );
  const [adaptiveHeight, auto] = useState(0);
  const [network, status] = useState("");
  const [loaded, setLoaded] = useState(false);
  const [rate, speed] = useState(1);
  const [cues, list] = useState<Cue[]>([]);
  const [enabled, show] = useState(true);
  const [trackError, failed] = useState(false);
  const saved = useRef({
    time: current.position >= info.duration - 0.15 ? 0 : current.position,
    resume: false,
    rate: 1,
  });
  useEffect(() => {
    const el = ref.current!;
    let closed = false,
      started = false,
      destroy = () => {};
    let buffering = 0;
    function clearWaiting() {
      window.clearTimeout(buffering);
      status("");
    }
    clearWaiting();
    auto(0);
    setLoaded(false);
    current.ready = false;
    current.playing = false;
    function sync() {
      if (!started || closed || el.seeking) return;
      current.position = el.currentTime;
      saved.current.time = el.currentTime;
    }
    function fail() {
      if (closed) return;
      current.playing = false;
      current.ready = false;
      err("媒体加载失败，请检查网络并重新加载");
    }
    el.onloadedmetadata = () => {
      if (closed || started) return;
      const { time, resume, rate } = saved.current;
      started = true;
      setLoaded(true);
      el.defaultPlaybackRate = rate;
      el.playbackRate = rate;
      if (time > 0) el.currentTime = time;
      current.ready = true;
      current.position = time;
      current.signal?.("ready");
      if (resume)
        void el.play().catch(() => {
          if (!closed) notify("已恢复进度，请点击播放");
        });
    };
    el.ontimeupdate = sync;
    el.onratechange = () => {
      if (started) {
        saved.current.rate = el.playbackRate;
        speed(el.playbackRate);
      }
    };
    el.onseeking = () => {
      current.playing = false;
    };
    el.onseeked = () => {
      if (started) {
        sync();
        current.playing = !el.paused;
        current.signal?.("seek");
      }
    };
    el.onplaying = () => {
      clearWaiting();
      if (started && !current.playing) {
        sync();
        current.playing = true;
        current.signal?.("play");
      }
    };
    el.onwaiting = () => {
      window.clearTimeout(buffering);
      buffering = window.setTimeout(() => {
        if (!closed && !el.paused) status("正在缓冲…");
      }, 750);
      current.playing = false;
    };
    el.onpause = el.onended = () => {
      clearWaiting();
      if (started && !el.seeking) {
        sync();
        current.playing = false;
        current.signal?.("pause");
      }
    };
    el.onerror = fail;
    async function load() {
      if (!video) {
        el.src = base + "audio.m4a";
        return;
      }
      const url = base + (height || "master") + ".m3u8";
      // Some Chrome builds advertise native HLS but abort on a single transient
      // fragment error. Prefer the bounded hls.js retry policy where MSE works.
      const Hls = (await import("hls.js")).default;
      if (closed) return;
      if (!Hls.isSupported()) {
        if (el.canPlayType("application/vnd.apple.mpegurl")) el.src = url;
        else fail();
        return;
      }
      const hls = new Hls({
        startPosition: saved.current.time,
        startLevel: 0,
        backBufferLength: 30,
        maxBufferLength: 20,
      });
      hls.on(Hls.Events.LEVEL_SWITCHED, (_, event) => {
        if (!closed && height === 0) auto(hls.levels[event.level]?.height || 0);
      });
      hls.on(Hls.Events.FRAG_BUFFERED, () => {
        if (!closed && el.readyState >= 3) clearWaiting();
      });
      destroy = () => hls.destroy();
      hls.on(Hls.Events.ERROR, (_, error) => {
        if (closed) return;
        if (error.fatal) fail();
        else if (error.type === Hls.ErrorTypes.NETWORK_ERROR)
          status("网络不稳定，正在重试…");
      });
      hls.loadSource(url);
      hls.attachMedia(el);
    }
    load().catch(fail);
    return () => {
      if (started) {
        sync();
        saved.current.resume = !el.paused && !el.ended;
      }
      closed = true;
      window.clearTimeout(buffering);
      el.onloadedmetadata =
        el.onpause =
        el.onplaying =
        el.onwaiting =
        el.onended =
        el.onerror =
        el.ontimeupdate =
        el.onratechange =
        el.onseeking =
        el.onseeked =
          null;
      destroy();
      el.removeAttribute("src");
      el.load();
    };
  }, [base, height]);
  // Track load does not bubble. Listen on the track itself and handle a cached
  // load that finished before the HLS media element was attached.
  useEffect(() => {
    const el = ref.current;
    const node = el?.querySelector("track");
    if (!el || !node) return;
    const track = node.track;
    const error = () => failed(true);
    const collect = () => {
      if (!track.cues?.length) return;
      list(
        Array.from(track.cues, (c) => ({
          start: c.startTime,
          text: (c as VTTCue).text.replace(/\s+/g, " "),
        })),
      );
      failed(false);
    };
    const sync = () => show(track.mode === "showing");
    track.mode = enabled ? "showing" : "hidden";
    node.addEventListener("load", collect);
    node.addEventListener("error", error);
    el.addEventListener("loadeddata", collect);
    el.textTracks.addEventListener("change", sync);
    if (node.readyState === 3) error();
    else collect();
    return () => {
      node.removeEventListener("load", collect);
      node.removeEventListener("error", error);
      el.removeEventListener("loadeddata", collect);
      el.textTracks.removeEventListener("change", sync);
    };
  }, [base, height]);
  const seek = (position: number) => {
    if (!ref.current || !loaded) return;
    ref.current.currentTime = Math.max(0, Math.min(position, info.duration));
  };
  const toggle = (on: boolean) => {
    const track = ref.current?.querySelector("track")?.track;
    if (track) track.mode = on ? "showing" : "hidden";
    show(on);
  };
  return (
    <>
      <div className="row between reader-toolbar">
        <div className="row">
          {video && info.adaptive && (
            <button
              aria-label="自动清晰度"
              aria-pressed={height === 0}
              className={height === 0 ? "active" : ""}
              disabled={!loaded}
              onClick={() => quality(0)}
            >
              自动
              {!height && adaptiveHeight > 0
                ? " · " + adaptiveHeight + "P"
                : ""}
            </button>
          )}
          {video &&
            info.heights.map((h: number) => (
              <button
                key={h}
                disabled={!loaded}
                aria-pressed={height === h}
                className={height === h ? "active" : ""}
                onClick={() => quality(h)}
              >
                {h}P
              </button>
            ))}
          <label className="row">
            倍速
            <select
              style={{ width: "auto" }}
              value={rate}
              disabled={!loaded}
              onChange={(e) => {
                if (!ref.current) return;
                ref.current.playbackRate = +e.target.value;
                saved.current.rate = +e.target.value;
                speed(+e.target.value);
              }}
            >
              {Array.from(new Set([0.75, 1, 1.25, 1.5, 2, rate]))
                .sort((a, b) => a - b)
                .map((n) => (
                  <option key={n}>{n}</option>
                ))}
            </select>
          </label>
        </div>
        {actions}
      </div>
      {video ? (
        <Watermark mark={data.watermark}>
          <video
            playsInline
            controls={loaded}
            ref={ref}
            poster={base + "cover.jpg"}
          >
            {caption && (
              <track
                kind="captions"
                label={caption.label}
                srcLang={caption.lang}
                src={base + "captions.vtt"}
                default
              />
            )}
          </video>
        </Watermark>
      ) : (
        <audio ref={ref} controls />
      )}
      {network && <small role="status">{network}</small>}
      {!loaded && !network && (
        <small role="status">正在加载{video ? "视频" : "音频"}…</small>
      )}
      <div className="row media-seek">
        <button
          disabled={!loaded}
          onClick={() => seek(ref.current!.currentTime - 10)}
        >
          <RotateCcw />
          后退 10 秒
        </button>
        <button
          disabled={!loaded}
          onClick={() => seek(ref.current!.currentTime + 10)}
        >
          <RotateCw />
          前进 10 秒
        </button>
        {caption && !trackError && (
          <button
            aria-pressed={enabled}
            className={enabled ? "active" : ""}
            onClick={() => toggle(!enabled)}
          >
            <Captions />
            字幕
          </button>
        )}
      </div>
      {trackError && (
        <small role="alert">字幕加载失败，可重新打开本单元。</small>
      )}
      {!!cues.length && <Transcript cues={cues} seek={seek} />}
    </>
  );
}
