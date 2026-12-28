import { ArrowUpRight, Globe, Info, Monitor, Sparkles } from "lucide-react";

function Source({ line }: { line: string }) {
  const match = line.match(/^\[([^\]]+)\]\((https:\/\/[^\s\\]+)\)$/);
  if (match) {
    try {
      const url = new URL(match[2]);
      if (
        !url.username &&
        !url.password &&
        url.protocol === "https:" &&
        /^[a-z0-9.-]+\.[a-z]{2,}$/i.test(url.hostname)
      )
        return (
          <a
            className="news-link"
            href={url.href}
            title={url.href}
            target="_blank"
            rel="noopener noreferrer"
            referrerPolicy="no-referrer"
          >
            {match[1]} <span>{url.hostname.replace(/^www\./, "")}</span>
            <ArrowUpRight size={14} />
          </a>
        );
    } catch {
      /* Show invalid links as plain text. */
    }
  }
  return <p>{line}</p>;
}

// Only interpret the fixed outline emitted by the briefing writer. Never render remote HTML.
export function DigestPreview({ text }: { text: string }) {
  const [title, mode, ...rest] = text.split("\n\n");
  const online = mode?.startsWith("**联网采集");
  if (!title.startsWith("# ") || !(online || mode?.startsWith("**离线模拟")))
    return <div className="preview">{text}</div>;
  const Icon = online ? (mode.includes("AI 简报") ? Sparkles : Globe) : Monitor;
  const meta = rest.shift();
  const rows = [];
  for (let i = 0; i < rest.length; i++) {
    const line = rest[i];
    const marker = line.match(/^### (\d+)\. (.+)$/);
    if (marker && rest[i + 1]) {
      const body = rest[++i];
      const source = online && rest[i + 1]?.startsWith("[") ? rest[++i] : null;
      rows.push(
        <section key={i} className="digest-story">
          <span>{marker[1].padStart(2, "0")}</span>
          <div>
            <h4>{marker[2]}</h4>
            <p>{body}</p>
            {source && <Source line={source} />}
          </div>
        </section>,
      );
    } else if (line === "## 导读" && rest[i + 1]) {
      const overview = rest[++i];
      rows.push(
        <div className="digest-intro" key={i}>
          <b>导读</b>　{overview}
        </div>,
      );
    } else if (line.startsWith("## ")) {
      rows.push(
        <h4 key={i} className="digest-topic">
          {line.slice(3)}
        </h4>,
      );
    } else if (line.startsWith("> ")) {
      rows.push(
        <div key={i} className="digest-notice">
          <Info size={16} />
          {line.slice(2)}
        </div>,
      );
    } else rows.push(<p key={i}>{line}</p>);
  }
  return (
    <article className="digest-reader" tabIndex={0} aria-label="简报内容">
      <header>
        <span className={online ? "live" : ""}>
          <Icon size={14} />
          {mode.slice(2, -2)}
        </span>
        <h3>{title.slice(2)}</h3>
        <p>{meta}</p>
      </header>
      {rows}
    </article>
  );
}
