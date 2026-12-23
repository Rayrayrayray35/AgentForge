import { useEffect, useState } from "react";
import { AlertTriangle, Cpu, Save } from "lucide-react";
import { api, type ModelConfig as ModelConfigData } from "./api/client";
import type { Act } from "./shared";

interface Props {
  act: Act;
}

export default function ModelConfig({ act }: Props) {
  const [config, setConfig] = useState<ModelConfigData>();
  const [provider, setProvider] = useState("deepseek");
  const [model, setModel] = useState("");
  const [version, setVersion] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [saved, setSaved] = useState("");

  function apply(data: ModelConfigData) {
    setConfig(data);
    setProvider(data.provider);
    setModel(data.model);
    setVersion(data.version);
    setBaseUrl(data.base_url);
    setApiKey("");
  }

  useEffect(() => {
    setSaved("");
    void act("加载模型配置", async () => apply(await api.model()));
  }, [act]);

  function changeProvider(value: string) {
    setProvider(value);
    setSaved("");
    const info = config?.providers[value];
    if (info) {
      setModel(info.default_model);
      setVersion(info.default_version);
      setBaseUrl(info.default_base_url);
      setApiKey("");
    }
  }

  function save() {
    setSaved("");
    void act("保存模型配置", async () => {
      const payload = {
        provider,
        model: model.trim(),
        version: version.trim(),
        base_url: baseUrl.trim(),
        ...(apiKey.trim() ? { api_key: apiKey.trim() } : {}),
      };
      const updated = await api.saveModel(payload);
      apply(updated);
      setSaved("已保存到本地 SQLite；API Key 不会在接口响应中回显。");
    });
  }

  if (!config) return null;
  const info = config.providers[provider];

  return (
    <>
      <div className="title">
        <div>
          <h1>模型设置</h1>
          <p>
            选择 DeepSeek 或通义千问，填写模型、版本和 API 配置。当前仅保存配置，不会自动发起外部模型请求。
          </p>
        </div>
      </div>

      <div className="grid model-config">
        <section className="card form">
          <div className="spread">
            <h2>
              <Cpu />
              模型与 API
            </h2>
            <span className={"badge " + (config.api_key_set ? "green" : "amber")}>
              {config.api_key_set ? "API Key 已保存" : "API Key 未设置"}
            </span>
          </div>
          <div className="fields">
            <label>
              模型提供方
              <select value={provider} onChange={(e) => changeProvider(e.target.value)}>
                {Object.entries(config.providers).map(([key, item]) => (
                  <option key={key} value={key}>
                    {item.label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              模型
              <input
                list="model-options"
                value={model}
                onChange={(e) => setModel(e.target.value)}
                placeholder="例如 deepseek-chat / qwen-plus"
              />
              <datalist id="model-options">
                {info?.models.map((item) => (
                  <option key={item} value={item} />
                ))}
              </datalist>
            </label>
            <label>
              模型版本
              <input
                value={version}
                onChange={(e) => setVersion(e.target.value)}
                placeholder="例如 latest / 2025-latest"
              />
            </label>
            <label>
              API 地址
              <input
                value={baseUrl}
                onChange={(e) => setBaseUrl(e.target.value)}
                placeholder={info?.default_base_url}
              />
            </label>
            <label className="wide">
              API Key
              <input
                type="password"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                placeholder={
                  config.api_key_set
                    ? `已保存：${config.api_key_masked}（留空保持不变）`
                    : "请输入 API Key"
                }
                autoComplete="off"
              />
            </label>
          </div>
          {saved && <p className="success">{saved}</p>}
          <div className="actions row">
            <span className="muted">
              当前：{info?.label} · {model || "未填写模型"} · v{version || "?"}
            </span>
            <button className="primary" onClick={save} disabled={!model.trim() || !version.trim()}>
              <Save />
              保存模型配置
            </button>
          </div>
        </section>

        <section className="card model-note">
          <h2>
            <AlertTriangle />
            六工具与模型 API 兼容性声明
          </h2>
          <p>
            模型 API 只负责语言生成；下面六个工具是运行时适配器（搜索、抓取、读取、解析、对比、投递）。
            当前它们<b>均不允许直接使用 DeepSeek 或通义千问的模型 API</b>，需要各自的服务/通道。
          </p>
          <div className="matrix-wrap">
            <table className="matrix">
              <thead>
                <tr>
                  <th>工具</th>
                  <th>DeepSeek API</th>
                  <th>通义千问 API</th>
                  <th>原因</th>
                </tr>
              </thead>
              <tbody>
                {config.compatibility.tools.map((item) => (
                  <tr key={item.tool}>
                    <td>
                      <strong>{item.label}</strong>
                      <code>{item.tool}</code>
                    </td>
                    <td>
                      <span className="badge red">不允许</span>
                    </td>
                    <td>
                      <span className="badge red">不允许</span>
                    </td>
                    <td>{item.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <h3>模型 API 的允许用途</h3>
          <ul className="model-uses">
            {config.compatibility.model_uses.map((item) => (
              <li key={item.use}>
                <span className="badge green">允许</span>
                <span>
                  <strong>{item.label}</strong>
                  <small>{item.note}</small>
                </span>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </>
  );
}
