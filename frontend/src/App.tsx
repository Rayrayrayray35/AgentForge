import { useState } from "react";

type Tab = "studio" | "runs" | "approvals";

const tools = ["search_web", "fetch_page", "read_feed", "parse_document", "diff_snapshot", "send_digest"];

export default function App() {
  const [tab, setTab] = useState<Tab>("studio");

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">AgentForge</div>
        <p className="tagline">Recurring briefing studio</p>
        <nav>
          <button className={tab === "studio" ? "active" : ""} onClick={() => setTab("studio")}>
            Spec Studio
          </button>
          <button className={tab === "runs" ? "active" : ""} onClick={() => setTab("runs")}>
            Runs
          </button>
          <button className={tab === "approvals" ? "active" : ""} onClick={() => setTab("approvals")}>
            Approvals
          </button>
        </nav>
        <p className="hint">Closed tool catalogue · human approval gate</p>
      </aside>

      <main className="content">
        {tab === "studio" && (
          <section>
            <h1>Spec Studio</h1>
            <p className="lede">Describe a recurring briefing in plain English. Validate the spec before it can run.</p>
            <label>What should this agent watch?</label>
            <textarea placeholder="Every Monday morning, summarise new security advisories from the approved sources and send me a short digest." />
            <div className="row">
              <span className="badge">Closed tools</span>
              {tools.map((tool) => <code key={tool}>{tool}</code>)}
            </div>
            <button className="primary">Draft spec</button>
          </section>
        )}

        {tab === "runs" && (
          <section>
            <h1>Runs</h1>
            <p className="lede">Each run pins a spec version and records one trace ID.</p>
            <div className="card">
              <strong>No runs yet</strong>
              <p>Create a spec and run it to see steps, tool calls and cost here.</p>
            </div>
          </section>
        )}

        {tab === "approvals" && (
          <section>
            <h1>Approvals</h1>
            <p className="lede">Nothing outbound is sent without a policy pass and an explicit decision.</p>
            <div className="card">
              <strong>Approval queue is empty</strong>
              <p>When a run reaches <code>awaiting_approval</code>, its preview and diff appear here.</p>
            </div>
          </section>
        )}
      </main>
    </div>
  );
}
