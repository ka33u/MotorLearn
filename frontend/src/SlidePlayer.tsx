import { useState, useRef, useEffect, type ReactNode } from "react";
import {
  ListOrdered,
  ChevronLeft,
  ChevronRight,
  RotateCcw,
} from "lucide-react";
import { Watermark } from "./Watermark";
import "./slides.css";

type Props = {
  children: ReactNode;
  base: string;
  page: number;
  steps: number;
  loading: boolean;
  zoom: number;
  finding: boolean;
  onStart: () => void;
  mark?: string;
};

// The full, already-counted PDF page stays mounted. Intermediate states never
// change the document position or fire extra page-view events.
export function SlidePlayer({
  children,
  base,
  page,
  steps,
  loading,
  zoom,
  finding,
  onStart,
  mark,
}: Props) {
  const [index, select] = useState<number | null>(null);
  const [ready, setReady] = useState("");
  const [error, setError] = useState(false);
  const controls = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (finding) select(null);
  }, [finding]);
  if (!steps) return <>{children}</>;

  const active = index !== null;
  const complete = index === steps;
  const frame =
    active && !complete && !loading
      ? base + "step-" + page + "-" + index + ".png"
      : "";
  const pending = !!frame && ready !== frame;
  function step(next: number | null) {
    if (next === 0) onStart();
    controls.current?.focus({ preventScroll: true });
    setError(false);
    setReady("");
    select(next);
  }
  return (
    <>
      <div
        className="slide-controls"
        ref={controls}
        tabIndex={-1}
        role="group"
        aria-label="分步演示控制"
        onKeyDown={(event) => {
          if (
            !active ||
            event.altKey ||
            event.ctrlKey ||
            event.metaKey ||
            event.shiftKey
          )
            return;
          if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
            event.stopPropagation();
            event.preventDefault();
            if (!pending && !loading) {
              if (event.key === "ArrowRight" && index < steps) step(index + 1);
              if (event.key === "ArrowLeft" && index > 0) step(index - 1);
            }
          }
        }}
      >
        {!active ? (
          <>
            <button disabled={loading} onClick={() => step(0)}>
              <ListOrdered />
              分步演示
            </button>
            {error ? (
              <small role="alert">步骤图片加载失败，已返回完整页</small>
            ) : (
              <small>本页共 {steps} 步</small>
            )}
          </>
        ) : (
          <>
            <span aria-live="polite">
              {pending
                ? "加载中…"
                : complete
                  ? "演示完毕"
                  : index === 0
                    ? "初始画面"
                    : "第 " + index + " 步"}{" "}
              · {index}/{steps}
            </span>
            <div className="slide-buttons">
              <button
                disabled={loading || pending || !index}
                onClick={() => step(index - 1)}
              >
                <ChevronLeft />
                上一步
              </button>
              {complete ? (
                <button disabled={loading} onClick={() => step(0)}>
                  <RotateCcw />
                  从头演示
                </button>
              ) : (
                <button
                  disabled={loading || pending}
                  onClick={() => step(index + 1)}
                >
                  下一步
                  <ChevronRight />
                </button>
              )}
              <button onClick={() => step(null)}>完整页</button>
            </div>
          </>
        )}
      </div>
      <div hidden={!!frame}>{children}</div>
      {frame && (
        <Watermark mark={mark}>
          <div className="paper step-preview" aria-busy={pending}>
            {pending && <span role="status">正在载入步骤…</span>}
            <img
              key={frame}
              src={frame}
              alt={
                "第 " +
                page +
                " 页" +
                (index ? "第 " + index + " 步" : "初始画面")
              }
              onLoad={() => setReady(frame)}
              onError={() => {
                setError(true);
                select(null);
              }}
              style={{
                width: "calc(var(--reader-fit, 100%) * " + zoom + ")",
                visibility: pending ? "hidden" : "visible",
              }}
            />
          </div>
        </Watermark>
      )}
    </>
  );
}
