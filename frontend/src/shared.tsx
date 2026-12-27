import { useEffect, useState } from "react";
export const labels: Record<string, string> = {
  draft: "草稿",
  validated: "已校验",
  published: "已发布",
  cancelled: "已取消",
  archived: "已归档",
  queued: "排队中",
  running: "运行中",
  awaiting_approval: "待审批",
  pending: "待审批",
  approved: "已批准",
  delivered: "已模拟投递",
  rejected: "已拒绝",
  expired: "已过期",
  invalid: "已失效",
  invalidated: "已失效",
  delivery_failed: "投递失败",
  failed: "运行失败",
  budget_stopped: "预算限制",
  ok: "成功",
  error: "错误",
  used: "已使用",
  revoked: "已撤销",
};
export function StateBadge({ state }: { state: string }) {
  const tone = [
    "approved",
    "validated",
    "published",
    "delivered",
    "ok",
  ].includes(state)
    ? "green"
    : ["pending", "awaiting_approval", "budget_stopped"].includes(state)
      ? "amber"
      : [
            "delivery_failed",
            "failed",
            "rejected",
            "error",
            "invalid",
            "invalidated",
          ].includes(state)
        ? "red"
        : ["queued", "running"].includes(state)
          ? "purple"
          : "";
  return (
    <span className={"badge " + tone} title={state}>
      {labels[state] || state}
    </span>
  );
}
export function time(date: string | null) {
  return date ? new Date(date).toLocaleString("zh-CN", { hour12: false }) : "—";
}
export function money(amount: number) {
  return "$" + amount.toFixed(4);
}
export function useClock() {
  const [now, set] = useState(Date.now);
  useEffect(() => {
    const id = setInterval(() => set(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);
  return now;
}
export type Act = (label: string, action: () => Promise<void>) => Promise<void>;
