import { Excel } from "./Excel";
import { useState } from "react";
import { Plus } from "lucide-react";
import {
  api,
  Checks,
  date,
  Dialog,
  Editor,
  Input,
  Select,
  Status,
  Table,
  Title,
  useData,
  useMe,
  type Row,
} from "./ui";
const perms: Row = {
  org: "组织管理",
  audit: "审计查询",
  settings: "系统设置",
  teach: "讲师编排",
  review: "内容审核",
  assign: "培训指派",
  grade: "阅卷",
  report: "全员统计",
  dept: "本部门统计",
  assess: "实操考评（预留）",
};
export function Org() {
  const [tab, set] = useState("员工"),
    [edit, show] = useState<Row>();
  const query = useData("org"),
    data = query.data;
  if (!data) return <Status q={query} />;
  const { users, departments, positions, roles } = data;
  const find = (arr: Row[], id: number) =>
    arr.find((r) => r.id === id)?.name || "—";
  const endpoint: Row = {
    员工: "users",
    部门: "departments",
    岗位: "positions",
    角色: "roles",
  };
  const close = () => show(undefined);
  async function save(v: Row) {
    let body: Row = { name: v.name };
    if (tab === "员工") {
      body = {
        ...body,
        login: v.login,
        password: v.password,
        dept: +v.dept,
        position: +v.position,
        roles: (v["roles[]"] || []).map(Number),
        active: !!v.active,
        target_hours: +v.target_hours,
      };
      if (!body.active && !confirm("停用该员工并注销会话？")) return;
    } else if (tab === "部门") body.parent = +v.parent || null;
    else if (tab === "角色") body.permissions = v["permissions[]"] || [];
    await api(
      endpoint[tab] + (edit?.id ? "/" + edit.id : ""),
      body,
      edit?.id ? "PUT" : "POST",
    );
    close();
  }
  return (
    <>
      <Title title="组织与人员" desc="管理部门层级、员工岗位及角色权限">
        {tab === "员工" && <Excel kind="employees" />}
        <button className="primary" onClick={() => show({})}>
          <Plus />
          新增{tab}
        </button>
      </Title>
      <div className="tabs">
        {Object.keys(endpoint).map((k) => (
          <button
            key={k}
            className={tab === k ? "active" : ""}
            onClick={() => set(k)}
          >
            {k}
          </button>
        ))}
      </div>
      {tab === "员工" ? (
        <Table
          rows={users}
          cols={{
            工号: "login",
            姓名: "name",
            部门: (r) => find(departments, r.dept),
            岗位: (r) => find(positions, r.position),
            角色: (r) => r.roleNames.join("、"),
            状态: (r) => (
              <span className={r.active ? "tag" : "danger"}>
                {r.active ? "在职" : "停用"}
              </span>
            ),
            操作: (r) =>
              r.dept && <button onClick={() => show(r)}>编辑</button>,
          }}
        />
      ) : tab === "部门" ? (
        <Table
          rows={departments}
          cols={{
            部门: "name",
            上级部门: (r) => find(departments, r.parent),
            直属人数: (r) => users.filter((u: Row) => u.dept === r.id).length,
          }}
        />
      ) : tab === "岗位" ? (
        <Table
          rows={positions}
          cols={{
            岗位: "name",
            员工人数: (r) =>
              users.filter((u: Row) => u.position === r.id).length,
          }}
        />
      ) : (
        <Table
          rows={roles}
          cols={{
            角色: "name",
            类型: (r) => (r.builtin ? "预设" : "自定义"),
            权限: (r) =>
              r.permissions.map((p: string) => perms[p]).join("、") ||
              "基础学习",
          }}
        />
      )}
      {edit && (
        <Dialog title={(edit.id ? "编辑" : "新增") + tab} close={close}>
          <Editor save={save}>
            <Input
              label={tab === "员工" ? "姓名" : tab + "名称"}
              name="name"
              defaultValue={edit.name}
            />
            {tab === "员工" && (
              <>
                <div className="two">
                  <Input
                    label="员工工号"
                    name="login"
                    defaultValue={edit.login}
                  />
                  <Input
                    label="年度学时目标"
                    name="target_hours"
                    type="number"
                    min="0"
                    defaultValue={edit.target_hours ?? 40}
                  />
                </div>
                <Input
                  label={
                    edit.id
                      ? "重设密码（留空保持原密码）"
                      : "初始密码（至少 10 位）"
                  }
                  name="password"
                  type="password"
                  autoComplete="new-password"
                  minLength={10}
                  required={!edit.id}
                />
                <div className="two">
                  <Select
                    label="所属部门"
                    name="dept"
                    options={departments}
                    value={edit.dept}
                  />
                  <Select
                    label="岗位"
                    name="position"
                    options={positions}
                    value={edit.position}
                  />
                </div>
                <Checks
                  title="分配角色"
                  name="roles"
                  values={
                    edit.roles || [
                      roles.find((r: Row) => r.name === "普通员工").id,
                    ]
                  }
                  options={roles}
                />
                <label className="check">
                  <input
                    type="checkbox"
                    name="active"
                    defaultChecked={edit.active ?? true}
                  />
                  在职，允许登录
                </label>
              </>
            )}
            {tab === "部门" && (
              <Select
                label="上级部门"
                name="parent"
                optional
                options={departments}
              />
            )}
            {tab === "角色" && (
              <Checks
                title="授权范围"
                name="permissions"
                options={Object.keys(perms).map((id) => ({
                  id,
                  name: perms[id],
                }))}
              />
            )}
          </Editor>
        </Dialog>
      )}
    </>
  );
}
export function Settings() {
  const me = useMe();
  return (
    <>
      <Title title="系统设置" />
      <section>
        <Editor
          save={async (v) => {
            await api("settings", v);
            alert("已保存");
          }}
        >
          <Input
            label="平台名称"
            name="title"
            defaultValue={me.settings.title}
          />
          <label>
            全员公告
            <textarea name="notice" defaultValue={me.settings.notice} />
          </label>
        </Editor>
      </section>
    </>
  );
}
export function Audit() {
  const q = useData("audit");
  return (
    <>
      <Title title="审计日志" desc="最近 500 条登录与操作记录" />
      {q.data ? (
        <Table
          rows={q.data}
          cols={{
            时间: (r) => date(r.created),
            操作人编号: "actor",
            事件: "action",
            对象: "target",
            登录地址: "ip",
          }}
        />
      ) : (
        <Status q={q} />
      )}
    </>
  );
}
