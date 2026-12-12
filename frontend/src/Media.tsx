import { useEffect, useMemo, useRef, useState } from "react";
import { Captions, PictureInPicture2, RotateCcw, RotateCw } from "lucide-react";
import { notify } from "./ui";
import { Watermark } from "./Watermark";
import type { ViewProps } from "./Viewer";
import "./media.css";

const speedKey = "motorlearn.playbackRate";
function rememberedRate() {
  try {
    const rate = Number(localStorage.getItem(speedKey));
    if (rate >= 0.5 && rate <= 2) return rate;
  } catch {
    // Storage can be disabled on a shared or managed device.
  }
  return 1;
}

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
  active,
  seek,
}: {
  cues: Cue[];
  active: number;
  seek: (n: number) => void;
}) {
  const [filter, set] = useState("");
  const [offset, move] = useState(0);
  const [follow, track] = useState(true);
  const [opened, open] = useState(false);
  const panel = useRef<HTMLDivElement>(null);
  const query = filter.trim().toLowerCase();
  const matches = useMemo(
    () =>
      query ? cues.filter((c) => c.text.toLowerCase().includes(query)) : cues,
    [query, cues],
  );
  useEffect(() => {
    if (!follow || query || !opened || active < 0) return;
    const index = cues.findIndex((cue) => cue.start === active);
    if (index < 0) return;
    if (index < offset || index >= offset + 60) {
      move(Math.max(0, index - 15));
      return;
    }
    const box = panel.current;
    const line = box?.querySelector<HTMLElement>('[aria-current="time"]');
    if (line && box) {
      // Only scroll the transcript. Keep the video and page position steady.
      box.scrollTop =
        line.offsetTop - (box.clientHeight - line.offsetHeight) / 2;
    }
  }, [follow, query, opened, active, offset, cues]);
  return (
    <details
      className="transcript"
      onToggle={(e) => open(e.currentTarget.open)}
    >
      <summary>搜索字幕 · {cues.length} 条</summary>
      <input
        type="search"
        placeholder="输入关键词，点击字幕跳转"
        aria-label="搜索字幕"
        value={filter}
        onChange={(e) => {
          set(e.target.value);
          move(0);
        }}
      />
      <label className="cue-follow">
        <input
          type="checkbox"
          checked={follow && !query}
          disabled={!!query}
          onChange={(e) => track(e.target.checked)}
        />
        {query ? `已暂停跟随 · 匹配 ${matches.length} 条` : "跟随播放位置"}
      </label>
      <div
        className="cue-window"
        ref={panel}
        onWheel={() => track(false)}
        onTouchMove={() => track(false)}
      >
        {offset > 0 && (
          <button
            onClick={() => {
              track(false);
              move(Math.max(0, offset - 60));
              panel.current!.scrollTop = 0;
            }}
          >
            上一组字幕
          </button>
        )}
        {matches.slice(offset, offset + 60).map((c, i) => (
          <button
            key={`${c.start}-${i}`}
            aria-current={c.start === active ? "time" : undefined}
            onClick={() => seek(c.start)}
          >
            <time>{clock(c.start)}</time>
            {c.text}
          </button>
        ))}
        {matches.length > offset + 60 && (
          <button
            onClick={() => {
              track(false);
              move(offset + 60);
              panel.current!.scrollTop = 0;
            }}
          >
            下一组字幕
          </button>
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
  const [rate, speed] = useState(rememberedRate);
  const [floating, pip] = useState(false);
  const [active, highlight] = useState(-1);
  const [cues, list] = useState<Cue[]>([]);
  const [enabled, show] = useState(true);
  const [trackError, failed] = useState(false);
  const saved = useRef({
    time: current.position >= info.duration - 0.15 ? 0 : current.position,
    resume: false,
    rate,
  });
  useEffect(() => {
    try {
      localStorage.setItem(speedKey, String(rate));
    } catch {
      // Continue to support playback without browser storage.
    }
  }, [rate]);
  useEffect(() => {
    const el = ref.current!;
    const update = () => pip(document.pictureInPictureElement === el);
    el.addEventListener("enterpictureinpicture", update);
    el.addEventListener("leavepictureinpicture", update);
    return () => {
      el.removeEventListener("enterpictureinpicture", update);
      el.removeEventListener("leavepictureinpicture", update);
    };
  }, []);
  async function floatVideo() {
    try {
      if (document.pictureInPictureElement === ref.current)
        await document.exitPictureInPicture();
      else await ref.current!.requestPictureInPicture();
    } catch {
      notify("此设备暂时无法切换画中画，可继续在页面内播放");
    }
  }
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
    current.seek = (seconds) => {
      if (!Number.isFinite(seconds)) return;
      saved.current.time = Math.max(0, Math.min(seconds, info.duration));
      if (started) el.currentTime = saved.current.time;
    };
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
      // A quality switch can arrive before the sought fragment finishes loading.
      // Preserve the requested position without reporting it as watched.
      if (started && !closed) saved.current.time = el.currentTime;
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
      // Captions use the browser's <track>, not an embedded HLS subtitle stream.
      const Hls: typeof import("hls.js").default =
        // @ts-expect-error hls.js ships its declarations at the main entry only.
        (await import("hls.js/light")).default;
      if (closed) return;
      if (!Hls.isSupported()) {
        if (el.canPlayType("application/vnd.apple.mpegurl")) el.src = url;
        else fail();
        return;
      }
      const policy = Hls.DefaultConfig.fragLoadPolicy.default;
      const hls = new Hls({
        fragLoadPolicy: {
          default: {
            ...policy,
            errorRetry: {
              ...policy.errorRetry!,
              retryDelayMs: 250,
              maxRetryDelayMs: 4000,
            },
          },
        },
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
      current.seek = undefined;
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
    const follow = () => highlight(track.activeCues?.[0]?.startTime ?? -1);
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
      follow();
    };
    const sync = () => show(track.mode === "showing");
    track.mode = enabled ? "showing" : "hidden";
    node.addEventListener("load", collect);
    track.addEventListener("cuechange", follow);
    node.addEventListener("error", error);
    el.addEventListener("loadeddata", collect);
    el.textTracks.addEventListener("change", sync);
    if (node.readyState === 3) error();
    else collect();
    return () => {
      node.removeEventListener("load", collect);
      track.removeEventListener("cuechange", follow);
      node.removeEventListener("error", error);
      el.removeEventListener("loadeddata", collect);
      el.textTracks.removeEventListener("change", sync);
    };
  }, [base, height]);
  const seek = (position: number) => {
    if (!ref.current || !loaded) return;
    current.seek?.(position);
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
        {video && document.pictureInPictureEnabled && (
          <button
            type="button"
            disabled={!loaded}
            aria-pressed={floating}
            onClick={floatVideo}
          >
            <PictureInPicture2 />
            {floating ? "退出画中画" : "画中画"}
          </button>
        )}
      </div>
      {floating && (
        <small role="status">
          画中画由浏览器显示，切到后台不累计学习时长。
        </small>
      )}
      {trackError && (
        <small role="alert">字幕加载失败，可重新打开本单元。</small>
      )}
      {!!cues.length && <Transcript cues={cues} active={active} seek={seek} />}
    </>
  );
}
