import { useState, useRef } from "react";
import { sha256 } from "@noble/hashes/sha2.js";
import { bytesToHex } from "@noble/hashes/utils.js";
import { UploadCloud, FolderPlus } from "lucide-react";
import {
  api,
  date,
  Dialog,
  Editor,
  Input,
  notify,
  qc,
  run,
  Select,
  span,
  Status,
  Table,
  Title,
  useData,
  useMe,
  type Row,
} from "./ui";
import { Viewer } from "./Viewer";
const labels: Row = {
  queued: "排队中",
  running: "转换中",
  ready: "待审核",
  failed: "转换失败",
};
async function upload(
  file: File,
  asset: number | null,
  set: (m: string) => void,
) {
  const hash = sha256.create(),
    step = 4 * 1024 * 1024;
  for (let i = 0; i < file.size; i += step) {
    set("正在校验 " + Math.round((i / file.size) * 100) + "%");
    hash.update(new Uint8Array(await file.slice(i, i + step).arrayBuffer()));
  }
  const digest = bytesToHex(hash.digest());
  const meta = await api("uploads", {
    filename: file.name,
    size: file.size,
    digest,
    asset,
  });
  let received = meta.received;
  while (received < file.size) {
    const next = await api(
      "uploads/" + meta.id + "?offset=" + received,
      file.slice(received, received + step),
      "PUT",
    );
    received = next.received;
    set("已上传 " + Math.round((received / file.size) * 100) + "%");
  }
  const result = await api("uploads/" + meta.id + "/finish", {});
  if (result.duplicate) notify("相同文件已存在，沿用原版本");
}
export function Resources() {
  const me = useMe(),
    [query, filter] = useState(""),
    [text, set] = useState(""),
    [busy, progress] = useState(""),
    [caption, setCaption] = useState<Row>(),
    [edit, show] = useState<Row>(),
    [folder, add] = useState(false),
    [preview, view] = useState<Row>();
  const q = useData("assets?q=" + encodeURIComponent(query), 3500),
    data = q.data;
  const input = useRef<HTMLInputElement>(null),
    target = useRef<number | null>(null);
  async function send(files: FileList | null, asset: number | null) {
    if (!files || busy) return;
    for (const f of Array.from(files)) {
      try {
        await upload(f, asset, (m) => progress(f.name + " · " + m));
      } catch (e: any) {
        notify(f.name + " · " + e.message, true);
      }
    }
    progress("");
    if (input.current) input.current.value = "";
    await qc.invalidateQueries();
  }
  const path = (id: number): string => {
    const f = data?.folders.find((r: Row) => r.id === id);
    return f ? (f.parent ? path(f.parent) + " / " : "") + f.name : "";
  };
  const teacher = me.permissions.includes("teach");
  return (
    <>
      <Title title="课件资源库" desc="上传原件，查看转换进度与课程引用">
        {teacher && (
          <button onClick={() => add(true)}>
            <FolderPlus />
            新建目录
          </button>
        )}
      </Title>
      {teacher && (
        <>
          <input
            hidden
            ref={input}
            type="file"
            onChange={(e) => send(e.target.files, target.current)}
          />
          <button
            className="drop"
            disabled={!!busy}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              send(e.dataTransfer.files, null);
            }}
            onClick={() => {
              target.current = null;
              input.current!.multiple = true;
              input.current!.click();
            }}
          >
            <UploadCloud />
            <b>{busy || "点击选择课件，或将文件拖到此处"}</b>
            <small>
              支持 Office、PDF、视频、音频、图片、文本及 ZIP ·
              中断后重新选择原文件即可续传
            </small>
          </button>
        </>
      )}
      <form
        className="row"
        onSubmit={(e) => {
          e.preventDefault();
          filter(text);
        }}
      >
        <input
          style={{ width: "min(72%,420px)" }}
          placeholder="搜索标签、文档、图片文字或字幕"
          value={text}
          onChange={(e) => set(e.target.value)}
        />
        <button>全文搜索</button>
      </form>
      {data ? (
        <Table
          rows={data.files}
          empty="暂无匹配课件"
          cols={{
            课件: (r) => (
              <div>
                <b>{r.name}</b>
                <br />
                <small>
                  {path(r.folder)} {r.tags} · {r.filename}
                </small>
              </div>
            ),
            版本: (r) => "V" + r.seq,
            大小: (r) => (r.size / 1048576).toFixed(2) + " MB",
            状态: (r) => (
              <div className="asset-state">
                {r.state === "running" &&
                ((r.kind === "video" && r.progress === 99) ||
                  (["image", "office", "pdf"].includes(r.kind) &&
                    r.progress >= 96)) ? (
                  <>
                    <span className="tag">
                      {r.kind === "video" ? "正在生成字幕" : "正在识别文字"}
                    </span>
                    <small>后台处理中，可以离开此页。</small>
                  </>
                ) : (
                  <span className={r.error ? "danger" : "tag"}>
                    {r.approved ? "已审核" : labels[r.state]}
                    {r.state === "running" ? " " + r.progress + "%" : ""}
                  </span>
                )}
                {r.state === "queued" && (
                  <small>
                    已等待 {span(r.waiting)} ·{" "}
                    {r.ahead === 0
                      ? "等待空闲处理器"
                      : r.ahead == null
                        ? "更新中"
                        : `前方 ${r.ahead} 件`}
                  </small>
                )}
                {r.state === "running" && (
                  <small>
                    第 {r.attempts} 次处理 · 最近更新 {date(r.updated)}
                  </small>
                )}
                {r.error && <small className="danger">{r.error}</small>}
                {r.info.captions && (
                  <small>
                    {r.info.captions.label} · {r.info.captions.count} 条字幕
                    {r.info.captions.source === "whisper" &&
                      (r.info.captions.reviewed
                        ? " · 已校对"
                        : " · 自动识别待校对")}
                  </small>
                )}
                {r.info.pages > 1 && <small>{r.info.pages} 页</small>}
                {r.info.ocr && <small>文字识别 · {r.info.ocr.pages} 页</small>}
                {!!r.info.steps && Object.keys(r.info.steps).length > 0 && (
                  <small>
                    分步演示 · {Object.keys(r.info.steps).length} 页
                  </small>
                )}
                {r.info.warnings?.length > 0 && (
                  <details>
                    <summary>预览说明</summary>
                    {r.info.warnings.join(" ")}
                  </details>
                )}
              </div>
            ),
            引用: (r) => (
              <span title={r.references.join("、")}>
                {r.references.length} 门课程
              </span>
            ),
            上传时间: (r) => date(r.created),
            操作: (r) => (
              <div className="row">
                {r.state === "ready" && (
                  <button onClick={() => view(r)}>预览</button>
                )}
                {r.kind === "video" && r.state === "ready" && !r.approved && (
                  <button onClick={() => setCaption(r)}>
                    {r.info.captions ? "替换字幕" : "添加字幕"}
                  </button>
                )}
                {r.info.captions && !r.approved && (
                  <button
                    onClick={async () => {
                      try {
                        const access = await api("access/" + r.id);
                        const response = await fetch(
                          access.base + "captions.vtt",
                        );
                        if (!response.ok) throw Error("字幕读取失败");
                        setCaption({ ...r, draft: await response.text() });
                      } catch (e: any) {
                        notify(e.message, true);
                      }
                    }}
                  >
                    编辑字幕
                  </button>
                )}
                {r.state === "failed" && (
                  <button
                    onClick={() =>
                      confirm(r.error + "，重试转换？") &&
                      run(() => api("versions/" + r.id + "/retry", {}))
                    }
                  >
                    重试
                  </button>
                )}
                {me.permissions.includes("review") &&
                  !r.approved &&
                  r.state === "ready" && (
                    <button
                      disabled={r.info.captions?.reviewed === false}
                      title={
                        r.info.captions?.reviewed === false
                          ? "请先预览并校对自动字幕"
                          : undefined
                      }
                      onClick={() =>
                        confirm("确认通过该课件版本？") &&
                        run(() => api("versions/" + r.id + "/approve", {}))
                      }
                    >
                      审核通过
                    </button>
                  )}
                {r.owner === me.id && (
                  <>
                    <button onClick={() => show(r)}>设置</button>
                    <button
                      onClick={() => {
                        target.current = r.asset;
                        input.current!.multiple = false;
                        input.current!.click();
                      }}
                    >
                      新版本
                    </button>
                  </>
                )}
              </div>
            ),
          }}
        />
      ) : (
        <Status q={q} />
      )}
      {caption && (
        <Dialog title="视频字幕" close={() => setCaption(undefined)}>
          <Editor
            label="保存字幕"
            save={async (v) => {
              const file =
                caption.draft !== undefined
                  ? new Blob([v.body], { type: "text/vtt" })
                  : v.file;
              if (file.size > 1024 * 1024) throw Error("字幕不能超过 1 MiB");
              await api(
                "captions/" + caption.id + "?lang=" + v.lang,
                file,
                "PUT",
              );
              setCaption(undefined);
              notify("已保存字幕，可在审核前预览");
            }}
          >
            <b>
              {caption.filename} · V{caption.seq}
            </b>
            <label>
              字幕语言
              <select
                name="lang"
                defaultValue={caption.info.captions?.lang || "zh-CN"}
              >
                <option value="zh-CN">简体中文</option>
                <option value="zh-TW">繁體中文</option>
                <option value="en">English</option>
                <option value="ja">日本語</option>
                <option value="de">Deutsch</option>
              </select>
            </label>
            {caption.draft !== undefined ? (
              <label>
                校对字幕与时间码
                <textarea
                  name="body"
                  required
                  defaultValue={caption.draft}
                  rows={14}
                  style={{ minHeight: 280, fontFamily: "monospace" }}
                />
                <small>
                  校对后保存将替换当前字幕，仍需审核视频后才能发布。
                </small>
              </label>
            ) : (
              <label>
                WebVTT 字幕文件
                <input
                  type="file"
                  accept=".vtt,text/vtt"
                  name="file"
                  required
                />
              </label>
            )}
            <small>
              支持一条 UTF-8 纯文本字幕轨，最大 1
              MiB。随视频一起审核，通过后锁定。
            </small>
          </Editor>
        </Dialog>
      )}
      {preview && (
        <Dialog close={() => view(undefined)} title={preview.filename}>
          <Viewer id={preview.id} />
          {preview.info.captions?.reviewed === false && (
            <div className="row between">
              <small>
                自动字幕可能存在误识别，请对照音频检查专有名词与时间码。
              </small>
              {me.permissions.includes("review") && (
                <button
                  className="primary"
                  onClick={async () => {
                    if (
                      confirm("已核对这份自动字幕与视频内容？") &&
                      (await run(
                        () =>
                          api(
                            "versions/" + preview.id + "/confirm-captions",
                            {},
                          ),
                        "已确认字幕，可继续审核视频",
                      ))
                    )
                      view(undefined);
                  }}
                >
                  确认已校对字幕
                </button>
              )}
            </div>
          )}
        </Dialog>
      )}
      {edit && (
        <Dialog title="资源设置" close={() => show(undefined)}>
          <Editor
            save={async (v) => {
              await api(
                "assets/" + edit.asset,
                {
                  ...v,
                  folder: +v.folder || null,
                  downloadable: !!v.downloadable,
                },
                "PUT",
              );
              show(undefined);
            }}
          >
            <Input name="name" label="资源名称" defaultValue={edit.name} />
            <Input
              name="tags"
              label="标签"
              required={false}
              defaultValue={edit.tags}
            />
            <Select
              name="folder"
              label="目录"
              options={data.folders}
              optional
              value={edit.folder}
            />
            <label className="check">
              <input
                type="checkbox"
                name="downloadable"
                defaultChecked={edit.downloadable}
              />
              允许已获授权的学员下载原件
            </label>
          </Editor>
        </Dialog>
      )}
      {folder && (
        <Dialog title="新建目录" close={() => add(false)}>
          <Editor
            save={async (v) => {
              await api("folders", { name: v.name, parent: +v.parent || null });
              add(false);
            }}
          >
            <Input label="目录名称" name="name" />
            <Select
              label="上级目录"
              name="parent"
              optional
              options={data.folders}
            />
          </Editor>
        </Dialog>
      )}
    </>
  );
}
