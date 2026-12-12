import { useEffect, useRef, useState } from "react";
import { api, notify, qc, type Row } from "./ui";
import type { Cursor } from "./Viewer";

type Mode = "start" | "pause" | "tick" | "finish";
export function useProgress(unit: Row, start?: number) {
  const media = ["video", "audio"].includes(unit.kind);
  const path = "units/" + unit.id + "/heartbeat";
  const cursor = useRef<Cursor>({
    position: start ?? unit.progress.position ?? 0,
    ready: false,
    playing: false,
  });
  const [state, set] = useState<Row>(unit.progress);
  const [submitting, busy] = useState(false);
  const [unsaved, warn] = useState(false);
  const [available, enable] = useState(false);
  const queue = useRef(Promise.resolve());
  const failedPages = useRef(new Set<number>());
  const mounted = useRef(true);

  // Serialize rendered pages and explicit finish. Retries reuse the event nonce.
  function beat(mode: Mode) {
    if (!cursor.current.ready) return;
    const position = cursor.current.position;
    if (mode === "finish") busy(true);
    queue.current = queue.current.then(async () => {
      const send = async (pos: number, event: Mode) => {
        const body = { mode: event, position: pos, nonce: crypto.randomUUID() };
        try {
          return await api(path, body);
        } catch {
          await new Promise((resolve) => setTimeout(resolve, 450));
          return api(path, body);
        }
      };
      try {
        for (const page of failedPages.current) {
          if (page === position && mode !== "pause") continue;
          await send(page, "start");
          failedPages.current.delete(page);
        }
        const out = await send(position, mode);
        if (mode !== "pause") failedPages.current.delete(position);
        if (mounted.current) {
          set(out);
          warn(false);
        }
        qc.setQueryData(
          ["learning"],
          (prev: Row | undefined) =>
            prev && {
              ...prev,
              courses: prev.courses.map((course: Row) =>
                course.units.some((u: Row) => u.id === unit.id)
                  ? {
                      ...course,
                      units: course.units.map((u: Row) =>
                        u.id === unit.id ? { ...u, progress: out } : u,
                      ),
                    }
                  : course,
              ),
            },
        );
        if (mode === "finish") {
          if (mounted.current) {
            if (out.done) notify("单元已完成");
            else notify("尚未达标，请查看剩余学习要求", true);
          }
          await Promise.all(
            ["learning", "tasks", "paths"].map((key) =>
              qc.invalidateQueries({ queryKey: [key] }),
            ),
          );
        }
      } catch {
        if (!media && mode !== "pause") failedPages.current.add(position);
        if (mounted.current) warn(true);
      } finally {
        if (mode === "finish" && mounted.current) busy(false);
      }
    });
  }
  useEffect(() => {
    mounted.current = true;
    const pos = cursor.current;
    let started = false;
    pos.signal = (event) => {
      enable(true);
      if (document.hidden) return;
      const start =
        !started ||
        event === "seek" ||
        event === "play" ||
        (media && event === "ready");
      beat(start ? "start" : "tick");
      started = true;
    };
    const timer = window.setInterval(() => {
      if (document.hidden || !pos.ready || !started) return;
      if (!media || pos.playing) beat("tick");
    }, 3000);
    const visibility = () => {
      if (!pos.ready) return;
      if (document.hidden) {
        if (started) beat("pause");
        started = false;
      } else {
        beat("start");
        started = true;
      }
    };
    document.addEventListener("visibilitychange", visibility);
    return () => {
      mounted.current = false;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", visibility);
      pos.signal = undefined;
      if (started && pos.playing) beat("tick");
    };
  }, []);
  return { cursor, state, submitting, unsaved, available, beat, media };
}
