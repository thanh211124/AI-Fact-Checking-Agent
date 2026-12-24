import {useEffect, useState} from "react"
import {createRoot} from "react-dom/client"
import "./style.css"
import {HistoryPanel, Monitor, verdicts, type Run} from "./monitor"

type Finding = {
  claim: string
  verdict: string
  confidence: string
  explanation: string
  supporting: number[]
  contradicting: number[]
  sources: {title: string, url: string, content: string}[]
}
type Report = {mode: string, created_at: string, findings: Finding[]}
const labels: Record<string,string> = {
  ...verdicts, low: "thấp", medium: "trung bình", high: "cao"
}

function App() {
  const [mode, setMode] = useState("connecting")
  const [kind, setKind] = useState("text")
  const [value, setValue] = useState("")
  const [busy, setBusy] = useState(false)
  const [report, setReport] = useState<Report>()
  const [run, setRun] = useState<Run>()
  const [error, setError] = useState("")
  useEffect(() => {
    fetch("/health").then(r => r.json()).then(data => setMode(data.mode))
      .catch(() => setMode("offline"))
  }, [])

  async function check() {
    setBusy(true)
    setError("")
    setReport(undefined)
    setRun(undefined)
    try {
      const r = await fetch("/api/v1/check", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({[kind]: value.trim()})
      })
      const data = await r.json()
      setRun(data.run)
      if (!r.ok) throw Error(typeof data.detail === "string" ? data.detail : "Kiểm tra lại dữ liệu đầu vào.")
      setReport(data)
    } catch (e) {
      setError(e instanceof Error ? e.message : "Không thể kết nối API.")
    } finally { setBusy(false) }
  }

  return <main>
    <header><strong>✓ &nbsp; Fact Check</strong><small>{mode === "live" ? "Trực tuyến" :
      mode === "demo" ? "Chế độ thử" : mode === "offline" ? "API ngoại tuyến" : "Đang kết nối"}</small></header>
    <h1>Kiểm chứng thông tin</h1>
    <p>Đối chiếu tối đa 3 luận điểm với các nguồn trên web.</p>
    <form onSubmit={e => {e.preventDefault(); check()}}>
      <nav>{["text","url"].map(k => <button key={k} type="button" disabled={busy}
        aria-pressed={kind === k} onClick={() => {setKind(k); setValue(""); setReport(undefined); setRun(undefined); setError("")}}>
        {k === "text" ? "Văn bản" : "Đường dẫn"}</button>)}</nav>
      <textarea aria-label={kind === "text" ? "Văn bản" : "URL"} rows={kind === "text" ? 6 : 2}
        disabled={busy} maxLength={kind === "text" ? 12000 : 2083} value={value}
        onChange={e => {setValue(e.target.value); setReport(undefined); setRun(undefined); setError("")}}
        placeholder={kind === "text" ? "Nhập phát biểu hoặc đoạn văn cần kiểm chứng…" : "https://…"}/>
      <footer><span>{mode === "demo" ? "Chỉ thử gửi dữ liệu, chưa gọi AI." :
        mode === "live" ? "Dữ liệu sẽ gửi đến Tavily và nhà cung cấp AI." : "Cần kết nối backend."}</span>
        <button disabled={busy || !value.trim() || !["demo","live"].includes(mode)}>
          {busy ? "Đang xử lý…" : mode === "demo" ? "Gửi thử" : "Kiểm chứng"}</button></footer>
    </form>
    <div aria-live="polite">
      {error && <p role="alert">{error}</p>}
      {report?.mode === "demo" && <article>Đã nhận dữ liệu thử. Chưa thực hiện kiểm chứng.</article>}
      {report?.mode === "live" && <p>{new Date(report.created_at).toLocaleString("vi-VN")}</p>}
      {report?.findings.map(f => <article key={f.claim}>
        <strong>{labels[f.verdict]}</strong> · Độ tin cậy {labels[f.confidence]}
        <h2>{f.claim}</h2><p>{f.explanation}</p>
        {f.sources.map((s,i) => <details key={s.url}>
          <summary>{i+1}. {f.supporting.includes(i+1) ? "Ủng hộ" :
            f.contradicting.includes(i+1) ? "Phản bác" : "Tham khảo"} · {s.title}</summary>
          <p>{s.content}</p><a href={s.url} target="_blank" rel="noreferrer">{s.url}</a>
        </details>)}
      </article>)}
      {run && <article><Monitor key={run.id} run={run} claims={report?.findings.map(f=>f.claim)}
        onSave={report ? updated=>setRun(prev=>prev?.id===updated.id?updated:prev) : undefined}/></article>}
    </div>
    <HistoryPanel latest={run}/>
  </main>
}

createRoot(document.getElementById("root")!).render(<App/>)
