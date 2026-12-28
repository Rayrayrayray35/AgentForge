import { useEffect, useState } from "react";
import { api, explain } from "./api/client";
import { CalendarClock } from "lucide-react";

const weekdays = ["日", "一", "二", "三", "四", "五", "六"];
const workdays = [1, 2, 3, 4, 5];
const pad = (v: number) => String(v).padStart(2, "0");
type Plan = {
  mode: string;
  clock: string;
  days: number[];
  day: number;
  offset: number;
  raw: string;
};
const move = (days: number[], delta: number) =>
  Array.from(new Set(days.map((d) => (d + 7 + delta) % 7))).sort();
export function decode(raw: string, offset = 8): Plan {
  const base = {
    raw,
    mode: "advanced",
    clock: "08:30",
    days: [1],
    day: 1,
    offset,
  };
  const m = raw
    .trim()
    .match(/^(\d+) (\d+) (\*|\d+) \* (\*|[0-7](?:-[0-7])?(?:,[0-7])*)$/);
  if (!m || +m[1] > 59 || +m[2] > 23) return base;
  const hour = +m[2] + offset,
    shift = hour >= 24 ? 1 : 0;
  base.clock = pad(hour % 24) + ":" + pad(+m[1]);
  if (m[3] !== "*") {
    if (m[4] !== "*" || +m[3] < 1 || +m[3] > 31 || (+m[3] >= 28 && shift))
      return base;
    return { ...base, day: +m[3] + shift, mode: "monthly" };
  }
  if (m[4] === "*") return { ...base, mode: "daily" };
  let values = m[4].split(",").map(Number);
  if (m[4].includes("-")) {
    if (m[4].includes(",")) return base;
    const [a, b] = m[4].split("-").map(Number);
    if (a > b) return base;
    values = Array.from({ length: b - a + 1 }, (_, i) => i + a);
  }
  const days = move(values, shift);
  return {
    ...base,
    days,
    mode: days.join() === workdays.join() ? "work" : "weekly",
  };
}
export function encode(p: Plan) {
  if (p.mode === "advanced") return p.raw;
  if (!p.clock) return "";
  const [h, m] = p.clock.split(":").map(Number),
    shift = h < p.offset;
  let day = "*",
    week = "*";
  if (p.mode === "monthly") {
    if (!p.day || (shift && (p.day === 1 || p.day > 28))) return "";
    day = String(p.day - Number(shift));
  }
  if (p.mode === "work" || p.mode === "weekly") {
    const days = move(p.mode === "work" ? workdays : p.days, shift ? -1 : 0);
    if (!days.length) return "";
    week = days.join() === workdays.join() ? "1-5" : days.join(",");
  }
  return [m, (h + 24 - p.offset) % 24, day, "*", week].join(" ");
}
export function summary(cron: string) {
  const p = decode(cron);
  if (p.mode === "advanced") return "自定义计划 · " + cron + " UTC";
  const f =
    p.mode === "daily"
      ? "每天"
      : p.mode === "work"
        ? "工作日"
        : p.mode === "monthly"
          ? "每月 " + p.day + " 日"
          : "每周" + p.days.map((d) => weekdays[d]).join("、");
  return f + " " + p.clock + "（北京）";
}
export function dateLabel(value: string, offset = 8) {
  return new Date(value).toLocaleString("zh-CN", {
    timeZone: offset ? "Asia/Shanghai" : "UTC",
    month: "short",
    day: "numeric",
    weekday: "short",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
}
export function NextTimes({
  cron,
  offset = 8,
}: {
  cron: string;
  offset?: number;
}) {
  const [data, set] = useState<{
    cron: string;
    times?: string[];
    error?: string;
  }>();
  useEffect(() => {
    if (!cron) return;
    let active = true;
    const update = () =>
      api
        .schedulePreview(cron)
        .then((r) => {
          if (active) set({ cron, times: r.times });
        })
        .catch((e) => {
          if (active) set({ cron, error: explain(e) });
        });
    window.addEventListener("af:reconnected", update);
    const debounce = setTimeout(update, 280),
      interval = setInterval(update, 60000);
    return () => {
      active = false;
      window.removeEventListener("af:reconnected", update);
      clearTimeout(debounce);
      clearInterval(interval);
    };
  }, [cron]);
  if (!cron) return null;
  return (
    <div className="next-times" aria-live="polite">
      <b>
        <CalendarClock />
        接下来三次计划 · {offset ? "北京时间" : "UTC"}
      </b>
      {data?.cron !== cron ? (
        "正在计算…"
      ) : data.error ? (
        <span role="alert">{data.error}</span>
      ) : (
        data.times?.map((t) => <time key={t}>{dateLabel(t, offset)}</time>)
      )}
    </div>
  );
}
export default function Schedule({
  professional,
  cron,
  change,
}: {
  cron: string;
  professional: boolean;
  change: (c: string) => void;
}) {
  const [p, set] = useState(() => decode(cron));
  function update(v: Partial<Plan>) {
    const n = { ...p, ...v };
    const result = encode(n);
    set({ ...n, raw: result });
    change(result);
  }
  return (
    <section className="wide planner">
      <h3>执行计划</h3>
      <div className="fields">
        <label>
          重复频率
          <select
            value={p.mode}
            onChange={(e) => {
              const mode = e.target.value;
              if (
                p.mode === "advanced" &&
                decode(cron, p.offset).mode !== "advanced"
              ) {
                const n = { ...decode(cron, p.offset), mode };
                set(n);
                change(encode(n));
              } else update({ mode });
            }}
          >
            <option value="daily">每天</option>
            <option value="work">工作日</option>
            <option value="weekly">每周</option>
            <option value="monthly">每月</option>
            {(professional || p.mode === "advanced") && (
              <option value="advanced">高级 · Cron</option>
            )}
          </select>
        </label>
        {p.mode === "advanced" ? (
          <label>
            完整表达式（UTC）
            <input
              value={cron}
              onChange={(e) => update({ raw: e.target.value })}
            />
          </label>
        ) : (
          <>
            <label>
              执行时间
              <input
                type="time"
                value={p.clock}
                onChange={(e) => update({ clock: e.target.value })}
              />
            </label>
            {p.mode === "weekly" && (
              <div className="wide week">
                {[1, 2, 3, 4, 5, 6, 0].map((d) => (
                  <button
                    key={d}
                    aria-label={"周" + weekdays[d]}
                    aria-pressed={p.days.includes(d)}
                    onClick={() =>
                      update({
                        days: p.days.includes(d)
                          ? p.days.filter((x) => x !== d)
                          : [...p.days, d],
                      })
                    }
                  >
                    {weekdays[d]}
                  </button>
                ))}
              </div>
            )}
            {p.mode === "monthly" && (
              <label>
                每月日期
                <select
                  value={p.day}
                  onChange={(e) => update({ day: +e.target.value })}
                >
                  {Array.from({ length: 31 }, (_, i) => (
                    <option value={i + 1} key={i}>
                      {i + 1} 日
                    </option>
                  ))}
                </select>
                {p.day > 28 && <small>当月没有该日期时跳过。</small>}
              </label>
            )}
            <label>
              时区
              <select
                value={p.offset}
                onChange={(e) => update({ offset: +e.target.value })}
              >
                <option value={8}>北京时间 UTC+8</option>
                <option value={0}>世界时 UTC</option>
              </select>
            </label>
          </>
        )}
      </div>
      {!cron && (
        <p role="alert">
          {!p.clock
            ? "请选择时间"
            : p.mode === "monthly"
              ? "该时间跨日后无法按月准确执行，请选择北京时间 08:00 或之后。"
              : "请补全执行计划"}
        </p>
      )}
      <NextTimes cron={cron} offset={p.offset} />
    </section>
  );
}
