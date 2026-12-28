import { useState } from "react";
import { SlidersHorizontal } from "lucide-react";
import type { Draft } from "./api/client";
import { useToast } from "./ui";

export type Options = Pick<
  Draft,
  | "news_mode"
  | "news_days"
  | "news_limit"
  | "language"
  | "brief_style"
  | "ranking"
  | "use_ai"
>;
export const rankNames = {
  recent: "最新优先",
  popular: "热点优先",
  authority: "权威优先",
  combined: "综合推荐",
};
const rankHelp = {
  recent: "按发布时间从新到旧排列，网页结果使用索引时间。",
  popular:
    "根据同一标题的来源数、搜索排名和时效估算热度，未接入社交平台讨论量。",
  authority:
    "优先展示可识别的政府、高校、科研机构和部分专业媒体来源。来源类型不保证内容准确。",
  combined:
    "综合主题相关性、估算热度、时效和来源可信度。高校周报会优先考虑公告。",
};
const defaults: Options = {
  news_mode: "offline",
  news_days: 7,
  news_limit: 5,
  language: "zh",
  brief_style: "standard",
  ranking: "recent",
  use_ai: true,
};
export function readOptions(key: string): Options {
  try {
    const raw = JSON.parse(localStorage.getItem(key) || "{}");
    return Object.fromEntries(
      Object.entries(defaults).map(([k, v]) => [
        k,
        typeof raw[k] === typeof v ? raw[k] : v,
      ]),
    ) as Options;
  } catch {
    return defaults;
  }
}
export function OutputFields({
  d,
  change,
}: {
  d: Options;
  change: (v: Partial<Options>) => void;
}) {
  return (
    <>
      <div className="news-grid output-fields">
        <label>
          新闻排序
          <select
            value={d.ranking}
            onChange={(e) =>
              change({ ranking: e.target.value as Options["ranking"] })
            }
          >
            {Object.entries(rankNames).map(([key, name]) => (
              <option key={key} value={key}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label>
          简报格式
          <select
            value={d.brief_style}
            onChange={(e) =>
              change({ brief_style: e.target.value as Options["brief_style"] })
            }
          >
            <option value="standard">标准摘要</option>
            <option value="short">一句话速览</option>
            <option value="analysis">影响分析</option>
          </select>
        </label>
        <label>
          AI 摘要语言
          <select
            value={d.language}
            onChange={(e) =>
              change({ language: e.target.value as Options["language"] })
            }
          >
            <option value="zh">中文</option>
            <option value="en">英文</option>
          </select>
        </label>
      </div>
      <p aria-live="polite">{rankHelp[d.ranking]} 多主题按组排序，轮流选取。</p>
    </>
  );
}
export function Preferences({
  storageKey,
  admin,
  modelSettings,
}: {
  storageKey: string;
  admin: boolean;
  modelSettings: () => void;
}) {
  const [d, set] = useState(() => readOptions(storageKey));
  const toast = useToast();
  function change(p: Partial<Options>) {
    set({ ...d, ...p });
  }
  return (
    <details className="defaults">
      <summary>
        <SlidersHorizontal />
        简报偏好
      </summary>
      <div className="news-settings fields">
        <label>
          默认采集
          <select
            value={d.news_mode}
            onChange={(e) =>
              change({ news_mode: e.target.value as Options["news_mode"] })
            }
          >
            <option value="offline">离线模拟</option>
            <option value="online">联网采集</option>
          </select>
        </label>
        <label>
          联网生成方式
          <select
            value={String(d.use_ai)}
            onChange={(e) => change({ use_ai: e.target.value === "true" })}
          >
            <option value="true">优先 AI 摘要</option>
            <option value="false">仅新闻摘录</option>
          </select>
        </label>
        <label>
          默认范围
          <select
            value={d.news_days}
            onChange={(e) => change({ news_days: +e.target.value })}
          >
            {[1, 3, 7, 30].map((n) => (
              <option key={n} value={n}>
                近 {n} 天
              </option>
            ))}
          </select>
        </label>
        <label>
          默认数量
          <select
            value={d.news_limit}
            onChange={(e) => change({ news_limit: +e.target.value })}
          >
            {[1, 2, 3, 4, 5, 6, 7, 8].map((n) => (
              <option key={n} value={n}>
                {n} 条
              </option>
            ))}
          </select>
        </label>
        <div className="wide">
          <OutputFields d={d} change={change} />
          <p>
            仅影响本浏览器此账号之后生成的草稿。需求中明确写出的条件优先。默认模型由管理员统一设置，联网调用可能计费。
          </p>
        </div>
        <div className="wide row">
          {admin && <button onClick={modelSettings}>管理默认模型</button>}
          <button onClick={() => set(defaults)}>恢复默认</button>
          <button
            className="primary"
            onClick={(e) => {
              try {
                localStorage.setItem(storageKey, JSON.stringify(d));
                e.currentTarget.closest("details")?.removeAttribute("open");
                toast("已保存新简报偏好", "success");
              } catch {
                toast("浏览器禁止存储偏好", "warning");
              }
            }}
          >
            保存偏好
          </button>
        </div>
      </div>
    </details>
  );
}
