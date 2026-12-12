import { useState } from "react";
import { FileSpreadsheet } from "lucide-react";
import { Dialog, Editor, notify } from "./ui";
export function Excel({ kind }: { kind: "employees" | "questions" }) {
  const [open, set] = useState(false),
    employees = kind === "employees",
    path = "/api/excel/" + kind;
  return (
    <>
      <button onClick={() => set(true)}>
        <FileSpreadsheet />
        Excel 导入
      </button>
      {!employees && (
        <a href={path + "?export=true"} className="btn">
          导出题库
        </a>
      )}
      {open && (
        <Dialog
          title={employees ? "批量新增员工" : "批量新增试题"}
          close={() => set(false)}
        >
          <Editor
            label="确认导入"
            save={async (values) => {
              if (!confirm("确认导入工作簿中的所有数据？")) return;
              const form = new FormData();
              form.set("file", values.file);
              const r = await fetch(path, {
                method: "POST",
                headers: { "X-MotorLearn": "1" },
                body: form,
              });
              const result = await r.json();
              if (!r.ok) throw new Error(result.detail);
              notify("已导入 " + result.count + " 条记录");
              set(false);
            }}
          >
            <a className="btn" href={path}>
              下载空白模板
            </a>
            <small>
              {employees
                ? "按模板内的部门和岗位编号填写。所有新账号仅授予普通员工角色，工号设为文本，初始密码至少 10 位。请妥善保管含密码的文件。"
                : "多选题的选项和答案分别用单元格内换行分隔，判断题填正确或错误，难度为 1 至 5。"}
            </small>
            <label>
              选择 XLSX 文件
              <input type="file" name="file" accept=".xlsx" required />
            </label>
            <small>
              最多 500 条，文件不超过 4 MiB，不接受公式。任一行出错整批取消。
            </small>
          </Editor>
        </Dialog>
      )}
    </>
  );
}
