"""Small, atomic XLSX imports. Never interpret formulas or trust client role assignments."""

from io import BytesIO
from typing import Literal

from fastapi import APIRouter, HTTPException, Response, UploadFile
from openpyxl import Workbook, load_workbook
from openpyxl.utils import get_column_letter
from pydantic import ValidationError
from sqlalchemy import select

from .archives import check_zip
from .auth import DB, Actor, allow, audit, require
from .exams import QuestionIn, question
from .models import Bank, Department, Position, Question, Role, User
from .org import Employee, employee

router = APIRouter(prefix="/api/excel")
Kind = Literal["employees", "questions"]
headers = {
    "employees": ["工号", "姓名", "部门编号", "岗位编号", "初始密码"],
    "questions": [
        "题库",
        "题型",
        "题干",
        "选项（换行分隔）",
        "答案（换行分隔）",
        "难度",
        "知识点",
        "解析",
    ],
}


def sheet(book, name, columns, rows):
    ws = book.create_sheet(name)
    ws.append(columns)
    for row in rows:
        ws.append(row)
        for cell in ws[ws.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"
    ws.freeze_panes = "A2"
    for n in range(1, len(columns) + 1):
        ws.column_dimensions[get_column_letter(n)].width = 28


@router.get("/{kind}")
def template(s: DB, u: Actor, kind: Kind, export: bool = False):
    allow(u, "org" if kind == "employees" else "teach")
    book = Workbook()
    book.remove(book.active)
    rows = []
    if kind == "questions" and export:
        for q, b in s.execute(
            select(Question, Bank).join(Bank, Bank.id == Question.bank).where(Bank.owner == u.id)
        ):
            rows.append(
                [
                    b.title,
                    q.kind,
                    q.prompt,
                    "\n".join(q.options),
                    "\n".join(q.answer),
                    q.level,
                    q.topic,
                    q.explanation,
                ]
            )
        audit(s, u, "导出本人题库", len(rows))
    sheet(book, "导入数据", headers[kind], rows)
    if kind == "employees":
        sheet(
            book,
            "部门",
            ["部门编号", "部门", "上级编号"],
            [list(r) for r in s.execute(select(Department.id, Department.name, Department.parent))],
        )
        sheet(
            book,
            "岗位",
            ["岗位编号", "岗位"],
            [list(r) for r in s.execute(select(Position.id, Position.name))],
        )
    stream = BytesIO()
    book.save(stream)
    return Response(
        stream.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={kind}.xlsx"},
    )


def read_rows(content, kind):
    try:
        source = BytesIO(content)
        check_zip(source, "xlsx", 16 * 1024**2)
        book = load_workbook(source, read_only=True, keep_links=False)
        ws = book.worksheets[0]
        ws.reset_dimensions()
        rows = []
        expected = headers[kind]
        for index, row in enumerate(ws.iter_rows(), 1):
            require(index <= 501 and len(row) <= len(expected), "最多 500 行，请勿添加列", 422)
            require(all(c.data_type != "f" for c in row), f"第 {index} 行包含公式", 422)
            values = ["" if c.value is None else str(c.value).strip() for c in row]
            if index == 1:
                require(values == expected, "表头不匹配，请重新下载模板", 422)
            elif any(values):
                rows.append((index, values + [""] * (len(expected) - len(values))))
        book.close()
        require(rows, "请填写模板首张表", 422)
        return rows
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, "无法读取工作簿，请使用无宏的 XLSX 模板") from None


@router.post("/{kind}")
def batch(s: DB, u: Actor, kind: Kind, file: UploadFile):
    allow(u, "org" if kind == "employees" else "teach")
    require(file.size and file.size <= 4 * 1024**2, "模板最大 4 MiB", 413)
    rows = read_rows(file.file.read(), kind)
    role = s.scalar(select(Role.id).where(Role.name == "普通员工", Role.builtin))
    for index, row in rows:
        try:
            if kind == "employees":
                login, name, dept, position, password = row
                require(not s.scalar(select(User.id).filter_by(login=login)), "工号已存在", 422)
                employee(
                    s,
                    u,
                    Employee(
                        login=login,
                        name=name,
                        dept=int(dept),
                        position=int(position),
                        password=password,
                        roles=[role],
                    ),
                )
            else:
                bank, kind_name, prompt, options, answer, level, topic, explanation = row
                question(
                    s,
                    u,
                    QuestionIn(
                        bank=bank,
                        kind=kind_name,
                        prompt=prompt,
                        options=options.splitlines(),
                        answer=answer.splitlines(),
                        level=int(level or 1),
                        topic=topic,
                        explanation=explanation,
                    ),
                )
        except (ValueError, ValidationError, HTTPException) as e:
            msg = e.detail if isinstance(e, HTTPException) else "字段不符合模板要求"
            raise HTTPException(422, f"第 {index} 行{msg}，本批未写入") from None
    audit(s, u, "批量导入 " + kind, len(rows))
    return {"count": len(rows)}
