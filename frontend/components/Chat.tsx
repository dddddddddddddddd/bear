"use client";

// 客户端组件（"use client" 标记）：因为要用 fetch + ReadableStream 读取 SSE 流、
// 以及 useState 管理交互状态，这些只能在浏览器端运行。

import { useState } from "react";

// 单条消息：role 区分用户/助手，content 为正文。
type Msg = { role: "user" | "assistant"; content: string };

// 后端地址：构建期由 NEXT_PUBLIC_API_URL 注入（见 Dockerfile），本地开发默认 8000。
const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export default function Chat() {
  // 消息列表：渲染对话气泡。
  const [messages, setMessages] = useState<Msg[]>([]);
  // 输入框内容。
  const [input, setInput] = useState("");
  // 是否正在流式生成（用于禁用输入与按钮、切换按钮文案）。
  const [streaming, setStreaming] = useState(false);
  // 元信息行：展示「检索到 N 条上下文」「TTFB/总耗时」等量化结果。
  const [meta, setMeta] = useState("");

  // 发送消息：POST /chat 并以 SSE 方式逐段读取流式响应。
  async function send() {
    const question = input.trim();
    if (!question || streaming) return; // 空输入或已在生成中则忽略

    setInput("");      // 清空输入框
    setStreaming(true);
    setMeta("");
    // 先追加用户消息，再追加一个空的助手占位消息（后续用 token 逐字填充）。
    setMessages((m) => [
      ...m,
      { role: "user", content: question },
      { role: "assistant", content: "" },
    ]);

    try {
      const res = await fetch(`${API_URL}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question }),
      });
      if (!res.body) throw new Error("响应无 body");

      // 用 ReadableStream 读取 SSE：SSE 是持续的长连接，不能一次 res.json()。
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buf = ""; // 未处理完的缓冲区（跨 chunk 的半条消息会先留在这里）

      while (true) {
        const { done, value } = await reader.read();
        if (done) break; // 流结束
        buf += decoder.decode(value, { stream: true }); // 增量解码，避免多字节字符被截断
        // SSE 消息之间以空行 "\n\n" 分隔，逐条切出来解析。
        let idx: number;
        while ((idx = buf.indexOf("\n\n")) !== -1) {
          const raw = buf.slice(0, idx);
          buf = buf.slice(idx + 2);
          handleSse(raw); // 解析单条 SSE 消息并更新界面
        }
      }
    } catch (e: unknown) {
      setMeta(`请求失败：${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setStreaming(false);
    }
  }

  // 解析一条 SSE 消息（"event: xx\ndata: {...}"），按事件名分发处理。
  function handleSse(raw: string) {
    let event = "message";
    let data = "";
    // 逐行解析：event: 行取事件名，data: 行拼接数据（可能多行）。
    for (const line of raw.split("\n")) {
      if (line.startsWith("event:")) event = line.slice(6).trim();
      else if (line.startsWith("data:")) data += line.slice(5).trim();
    }
    if (!data) return;
    // data 来自后端 JSON，解析后用 any 便于直接取字段（外部输入，解析已 try/catch 兜底）。
    let payload: any;
    try {
      payload = JSON.parse(data);
    } catch {
      return;
    }

    if (event === "token") {
      // 流式 token：追加到当前助手消息（最后一条）的 content 末尾。
      const text = String(payload.text ?? "");
      setMessages((m) => {
        const next = [...m];
        const last = next[next.length - 1];
        next[next.length - 1] = { ...last, content: last.content + text };
        return next;
      });
    } else if (event === "context") {
      // 检索结果：展示命中的上下文条数。
      setMeta(`检索到 ${payload.count} 条上下文`);
    } else if (event === "done") {
      // 结束：展示量化指标（TTFB / 总耗时 / run_id 前 8 位）。
      setMeta(
        `TTFB ${payload.ttfb_ms}ms · 总耗时 ${payload.total_ms}ms · run ${String(payload.run_id).slice(0, 8)}`
      );
    } else if (event === "error") {
      // 后端流内错误。
      setMeta(`错误：${payload.message}`);
    }
  }

  return (
    <div className="container">
      <header className="header">
        <h1>业务助手</h1>
        <span className="badge">RAG · DeepSeek · pgvector · LangGraph</span>
      </header>

      {/* 消息列表：为空时显示引导提示 */}
      <div className="messages">
        {messages.length === 0 && (
          <p className="hint">输入问题开始对话，例如「你们的咨询流程是怎样的？」</p>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`msg ${m.role}`}>
            {/* 流式中的空消息显示 "…" 占位，避免气泡塌陷 */}
            <div className="bubble">{m.content || "…"}</div>
          </div>
        ))}
      </div>

      {/* 元信息行：量化结果（检索条数 / TTFB / 耗时） */}
      {meta && <div className="meta">{meta}</div>}

      {/* 输入区：回车或点击按钮发送，生成中禁用 */}
      <div className="inputbar">
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") send();
          }}
          placeholder="输入问题，回车发送"
          disabled={streaming}
        />
        <button onClick={send} disabled={streaming}>
          {streaming ? "生成中…" : "发送"}
        </button>
      </div>
    </div>
  );
}
