import type { Row } from "./ui";

const statusLabels: Record<string, string> = {
  assigned: "待提交实操记录",
  submitted: "待导师评价",
  reviewed: "待考评员评分",
  rework: "需返工",
  passed: "实操已通过",
};

export function practiceStatus(p: Row) {
  return [
    statusLabels[p.status] || "查看实操进度",
    p.score != null && p.score + " 分",
    p.veto && "关键项未通过",
  ]
    .filter(Boolean)
    .join(" · ");
}

export const practiceUrl = (p: Row) => "/practice?id=" + p.id;
