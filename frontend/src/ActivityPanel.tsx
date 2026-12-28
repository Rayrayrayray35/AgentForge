import { useEffect, useState } from "react";
import { Check, LoaderCircle } from "lucide-react";
import { api, type Progress } from "./api/client";

export function ActivityPanel() {
  const [id, setId] = useState("");
  const [data, setData] = useState<Progress>();
  const [error, setError] = useState("");
  useEffect(() => {
    const notice = (event: Event) => {
      setId((event as CustomEvent<string>).detail);
      setData(undefined);
      setError("");
    };
    window.addEventListener("af:activity", notice);
    return () => window.removeEventListener("af:activity", notice);
  }, []);
  useEffect(() => {
    if (!id) return;
    let active = true;
    let handle: number;
    const read = async () => {
      try {
        const r = await api.progress(id);
        if (active) setData(r);
      } catch {
        /* Registration and cleanup may race one poll. */
      }
      if (active) handle = window.setTimeout(read, 350);
    };
    void read();
    return () => {
      active = false;
      clearTimeout(handle);
    };
  }, [id]);
  if (!id) return null;
  return (
    <aside className="activity-card">
      <div className="spread">
        <strong role="status">
          {data?.cancelled ? "正在取消" : "处理简报中"}
        </strong>
        <small>{data ? data.elapsed.toFixed(1) + " 秒" : "连接中"}</small>
      </div>
      <ol>
        {(data?.steps || ["等待执行"]).map((v, i, all) => (
          <li key={i} className={i === all.length - 1 ? "active" : ""}>
            {i === all.length - 1 ? (
              <LoaderCircle className="spin" />
            ) : (
              <Check />
            )}
            {v}
          </li>
        ))}
      </ol>
      {error && <small role="alert">{error}</small>}
      {data?.cancelled ? (
        <small>当前请求结束后停止，已发出的模型请求仍可能计费。</small>
      ) : (
        <button
          disabled={!data || data.sealed}
          onClick={async () => {
            try {
              setData(await api.progress(id, true));
            } catch {
              setError("无法确认取消，请查看执行结果。");
            }
          }}
        >
          取消本次操作
        </button>
      )}
    </aside>
  );
}
