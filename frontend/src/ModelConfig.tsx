import { useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Eye,
  EyeOff,
  Save,
} from "lucide-react";
import { api, type ModelConfig as ModelConfigData } from "./api/client";
import type { Act } from "./shared";
import { Skeleton, useToast } from "./ui";

interface Props {
  act: Act;
}

export default function ModelConfig({ act }: Props) {
  const toast = useToast();
  const [config, setConfig] = useState<ModelConfigData>();
  const [provider, setProvider] = useState("deepseek");
  const [model, setModel] = useState("");
  const [version, setVersion] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [saved, setSaved] = useState("");
  const [result, report] = useState<{ ok: boolean; message: string }>();
  useEffect(
    () => report(undefined),
    [apiKey, model, provider, baseUrl, version],
  );
  function test() {
    report(undefined);
    void act("测试模型连接", async () => {
      report(
        await api.testModel({
          provider,
          model: model.trim(),
          version: version.trim(),
          base_url: baseUrl.trim(),
          api_key: apiKey.trim(),
        }),
      );
    });
  }
  const [showKey, setShowKey] = useState(false);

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
      setSaved("配置已保存到本机。");
      toast("模型配置已保存", "success");
    });
  }

  const dirty =
    !!config &&
    (provider !== config.provider ||
      model.trim() !== config.model ||
      version.trim() !== config.version ||
      baseUrl.trim() !== config.base_url ||
      apiKey.trim().length > 0);

  if (!config) {
    return (
      <>
        <div className="title">
          <div>
            <h1>模型设置</h1>
            <p>
              联网简报可使用 DeepSeek
              或通义千问生成导读和逐条摘要。预览和正式运行均可能产生模型费用。离线模拟不会调用模型。
            </p>
          </div>
        </div>
        <div className="grid model-config">
          <section className="card form">
            <Skeleton lines={6} />
          </section>
          <section className="card model-note">
            <Skeleton lines={5} />
          </section>
        </div>
      </>
    );
  }
  const info = config.providers[provider];

  return (
    <>
      <div className="title">
        <div>
          <h1>模型设置</h1>
          <p>
            联网简报可使用 DeepSeek
            或通义千问生成导读和逐条摘要。预览和正式运行均可能产生模型费用。离线模拟不会调用模型。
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
            <div className="row">
              {dirty && (
                <span data-model-dirty="true" className="badge amber">
                  有未保存修改
                </span>
              )}
              <span
                className={
                  "badge " +
                  (provider === config.provider && config.api_key_set
                    ? "green"
                    : "amber")
                }
              >
                {provider === config.provider && config.api_key_set
                  ? "API Key 已保存"
                  : "API Key 未设置"}
              </span>
            </div>
          </div>
          <div className="fields">
            <label>
              模型提供方
              <select
                value={provider}
                onChange={(e) => changeProvider(e.target.value)}
              >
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
                onChange={(e) => {
                  setModel(e.target.value);
                  setSaved("");
                }}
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
                onChange={(e) => {
                  setVersion(e.target.value);
                  setSaved("");
                }}
                placeholder="例如 latest / 2025-latest"
              />
            </label>
            <label>
              API 地址
              <input
                value={baseUrl}
                onChange={(e) => {
                  setBaseUrl(e.target.value);
                  setSaved("");
                }}
                placeholder={info?.default_base_url}
              />
            </label>
            <div className="wide">
              <label htmlFor="model-api-key">API Key</label>
              <div className="secret-field">
                <input
                  id="model-api-key"
                  type={showKey ? "text" : "password"}
                  value={apiKey}
                  onChange={(e) => {
                    setApiKey(e.target.value);
                    setSaved("");
                  }}
                  placeholder={
                    provider === config.provider && config.api_key_set
                      ? `已保存：${config.api_key_masked}（留空保持不变）`
                      : "请输入 API Key"
                  }
                  autoComplete="off"
                />
                <button
                  type="button"
                  className="secret-toggle"
                  aria-label={showKey ? "隐藏 API Key" : "显示 API Key"}
                  title={showKey ? "隐藏 API Key" : "显示 API Key"}
                  onClick={() => setShowKey((value) => !value)}
                >
                  {showKey ? <EyeOff /> : <Eye />}
                </button>
              </div>
              <small className="field-hint">
                密钥会以明文保存在本机数据库和备份中，请勿填写生产密钥。
              </small>
            </div>
          </div>
          {saved && (
            <p className="success" role="status">
              <CheckCircle2 />
              {saved}
            </p>
          )}
          <div className="probe">
            <button onClick={test}>测试连接</button>
            <small>只发送简短测试消息，不保存更改。服务商可能计费。</small>
          </div>
          {result && (
            <p
              role="status"
              className={result.ok ? "success" : "notice warning"}
            >
              {result.message}
            </p>
          )}
          <div className="actions row">
            <span className="action-status">
              当前：{info?.label} · {model || "未填写模型"} · v{version || "?"}
            </span>
            <button
              className="primary"
              onClick={save}
              disabled={!model.trim() || !version.trim() || !dirty}
            >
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
            AI 搜索可使用千问原生联网或 DeepSeek
            拆词。搜索词和可选的摘要材料会发给模型。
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
                      {item.tool === "search_web" ? (
                        "拆词检索"
                      ) : (
                        <span className="badge red">不允许</span>
                      )}
                    </td>
                    <td>
                      {item.qwen ? (
                        "原生联网"
                      ) : (
                        <span className="badge red">不允许</span>
                      )}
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
