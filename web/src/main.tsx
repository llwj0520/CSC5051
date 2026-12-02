import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/inter";
import "@fontsource/jetbrains-mono/400.css";
import "@fontsource/jetbrains-mono/500.css";
import "@xyflow/react/dist/style.css";
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/trace.css";
import "./styles/pages.css";
import { api } from "./api";
import type { Meta } from "./api";
import { href, useHashRoute } from "./app/useHashRoute";
import { Chat } from "./pages/Chat";
import { Experiments } from "./pages/Experiments";

function App() {
  const route = useHashRoute();
  const [meta, setMeta] = useState<Meta | null>(null);
  useEffect(() => { api.meta().then(setMeta).catch(() => setMeta(null)); }, []);
  const area = route.parts[0] === "exp" ? "exp" : "chat";
  return (
    <div className="app">
      <header className="topbar">
        <a className="brand" href={href("chat")}>SafeOps<span>可恢复的企业办公 Agent</span></a>
        <nav className="nav">
          <a href={href("chat")} className={area === "chat" ? "on" : ""}>对话</a>
          <a href={href("exp")} className={area === "exp" ? "on" : ""}>实验</a>
        </nav>
        <div className="topbar-right">
          {meta?.model && <span className="mono">{meta.model.name}</span>}
        </div>
      </header>
      <main className="main">
        {area === "chat" ? <Chat sidFromRoute={route.parts[1]} meta={meta} /> : <Experiments route={route} />}
      </main>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
