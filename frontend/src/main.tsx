import {useEffect, useState} from "react"
import {createRoot} from "react-dom/client"
import "./style.css"
import {RankingPanel, type RankedSource, type Candidate} from "./ranking"
import {HistoryPanel, Monitor, verdicts, evidenceLabels, type Coverage, type Run} from "./monitor"

type Finding = {
  kind: string
  sensitive: boolean
  adjusted: boolean
  reviewed: boolean
  claim: string
  verdict: string
  confidence: string
  explanation: string
  supporting: number[]
  contradicting: number[]
  coverage?:Coverage|null
  review_failed?:boolean
  searches?:{purpose:string, query:string, returned:number, added:number, failed:boolean, duplicates:number, unusable:number}[]
  sources: RankedSource[]
  excluded?: Candidate[]
  stop_reason?: string
}
const types: Record<string,string> = {
  fact:"Sự kiện", attribution:"Phát ngôn", allegation:"Cáo buộc", opinion:"Nhận định chủ quan"
}
const basis: Record<string,string> = {
  primary:"Tài liệu gốc", independent:"Nguồn có điều tra riêng", party:"Bên liên quan",
  reprint:"Dẫn lại nguồn khác", unclear:"Chưa rõ căn cứ"
}
const groups:Record<string,string> = {
  supports:"Bằng chứng xác nhận sự kiện", contradicts:"Bằng chứng phủ nhận sự kiện",
  critique:"Quan điểm phản biện", response:"Phản hồi của bên liên quan", context:"Thông tin bổ sung"
}
const purposes:Record<string,string> = {
  event:"Sự kiện", original:"Tài liệu gốc", counter:"Đính chính, phủ nhận", critique:"Phản biện", response:"Phản hồi", gap:"Tìm bổ sung"
}

function Sources({finding:f}:{finding:Finding}) {
  const coverage = f.coverage
  const wide = f.sensitive && !!coverage
  const entries = f.sources.map((source,i)=>({source,id:i+1,group:source.perspective ??
    (f.supporting.includes(i+1) ? "supports" : f.contradicting.includes(i+1) ? "contradicts" : "context")}))
  return <section className="sources">
    {wide && <>
      <div className="stats">
        <div>Độ đầy đủ bằng chứng<b>{evidenceLabels[coverage.evidence]}</b></div>
        <div>Đa dạng góc nhìn<b>{coverage.perspectives}/4 nhóm</b></div>
      </div>
      <p>Đếm các nhóm có trích đoạn, trừ thông tin bổ sung. Phản biện cách đánh giá không đồng nghĩa với phủ nhận sự kiện.</p>
      {f.review_failed ? <p role="alert">Chưa phân loại hết các nguồn. Số liệu chỉ phản ánh phần đã rà soát.</p> :
        <div className="gaps">
          {!coverage.groups.contradicts && <div>Chưa tìm thấy bằng chứng trực tiếp phủ nhận sự kiện trong các nguồn đã xem.</div>}
          {!coverage.groups.critique && <div>Chưa tìm thấy phản biện về tiêu chí hoặc cách diễn giải.</div>}
          {!coverage.groups.response && <div>Chưa xác định được phản hồi của bên liên quan.</div>}
        </div>}
      {!!coverage.search_failures && <p role="alert">{coverage.search_failures} truy vấn chưa hoàn tất. Phạm vi tìm kiếm còn hạn chế.</p>}
    </>}
    {!!f.searches?.length && <RankingPanel sources={f.sources} excluded={f.excluded ?? []}
      total={f.searches.reduce((n,s)=>n+s.returned,0)} stop={f.stop_reason}/>}
    {!!f.searches?.length && <details>
      <summary>Phạm vi tìm kiếm · {f.searches.length} truy vấn · {entries.length} nguồn được xét</summary>
      {f.searches.map(s=><div className="assessment" key={s.purpose}>
        <strong>{purposes[s.purpose]}</strong> · {s.failed?"Truy vấn lỗi":`${s.returned} kết quả, ${s.added} nguồn mới`}
        <div>{s.query}</div>
        {!!(s.duplicates || s.unusable) && <div>Trùng URL · {s.duplicates} / Không dùng được · {s.unusable}</div>}
      </div>)}
    </details>}
    {Object.entries(groups).map(([group,name])=>{
      const members=entries.filter(e=>e.group===group)
      if(!members.length && !wide) return null
      return <section key={group} className="source-group">
        <h3>{name} <span>{members.length}</span></h3>
        {members.map(({source:s,id})=><details key={s.url}>
          <summary>{id}. {s.title}</summary>
          {!s.basis && f.review_failed && <p>Chưa rà soát nguồn này.</p>}
          {s.basis && <p>{basis[s.basis]} · {s.counted?"Đạt tiêu chí đối chiếu":"Chỉ tham khảo"}</p>}
          {s.quote && <blockquote>{s.quote}</blockquote>}
          <p>{s.content}</p><a href={s.url} target="_blank" rel="noreferrer">{s.url}</a>
        </details>)}
      </section>
    })}
  </section>
}
function findingLabel(f: Finding) {
  if (f.kind === "attribution") {
    if(f.verdict==="true") return "Có bằng chứng về việc phát ngôn"
    if(f.verdict==="false") return "Có bằng chứng bác bỏ việc phát ngôn"
  }
  if(f.sensitive && f.verdict==="true") return "Bằng chứng phù hợp với luận điểm"
  if(f.sensitive && f.verdict==="false") return "Bằng chứng mâu thuẫn với luận điểm"
  return labels[f.verdict]
}
type Report = {mode: string, created_at: string, findings: Finding[], read_method?:string, source_url?:string,
  pending?:string[], warning?:string}
const methods: Record<string,string> = {
  facebook:"Bài Facebook công khai do Playwright đọc trong phiên chưa đăng nhập",
  manual:"Kết quả dựa trên đoạn bạn dán, chưa đối chiếu với nội dung gốc của URL.",
  extract:"Nội dung do Tavily đọc từ URL",
  fandom:"Nội dung bài viết từ API công khai của Fandom",
  indexed:"Bản đã lập chỉ mục của URL này, có thể khác trang hiện tại",
  excerpt:"Chỉ kiểm chứng đoạn trích đã lập chỉ mục của URL này. Đoạn trích có thể đã cũ."
}
const labels: Record<string,string> = {
  ...verdicts, low: "thấp", medium: "trung bình", high: "cao"
}

function App() {
  const [mode, setMode] = useState("connecting")
  const [kind, setKind] = useState("text")
  const [latest, setLatest] = useState<Run>()
  useEffect(() => {
    fetch("/health").then(r => r.json()).then(data => setMode(data.mode))
      .catch(() => setMode("offline"))
  }, [])

  return <main>
    <header><strong>✓ &nbsp; Fact Check</strong><small>{mode === "live" ? "Trực tuyến" :
      mode === "demo" ? "Chế độ thử" : mode === "offline" ? "API ngoại tuyến" : "Đang kết nối"}</small></header>
    <h1>Kiểm chứng thông tin</h1>
    <p>Đối chiếu tối đa 3 luận điểm với các nguồn trên web.</p>
    <nav>{["text","url"].map(k => <button key={k} type="button"
      aria-pressed={kind === k} onClick={() => setKind(k)}>
      {k === "text" ? "Văn bản" : "Đường dẫn"}</button>)}</nav>
    {["text","url"].map(k => <section key={k} hidden={kind !== k}>
      <CheckPanel kind={k} mode={mode} onRun={setLatest}/>
    </section>)}
    <HistoryPanel latest={latest}/>
  </main>
}

function CheckPanel({kind,mode,onRun}:{kind:string,mode:string,onRun:(run:Run)=>void}) {
  const [value, setValue] = useState("")
  const [busy, setBusy] = useState(false)
  const [report, setReport] = useState<Report>()
  const [run, setRun] = useState<Run>()
  const [error, setError] = useState("")
  const [manual, setManual] = useState(false)
  const [excerpt, setExcerpt] = useState("")
  async function check(useExcerpt=false) {
    setBusy(true)
    setError("")
    setReport(undefined)
    setRun(undefined)
    try {
      const r = await fetch("/api/v1/check", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify(useExcerpt ? {text:excerpt.trim()} :
          {[kind]: kind==="url" ? value.trim().replace(/^\[[^\]]*\]\((https?:\/\/\S+)\)$/i,"$1") : value.trim()})
      })
      const data = await r.json()
      setRun(data.run)
      if(data.run) onRun(data.run)
      if (!r.ok) {
        if(kind==="url" && !useExcerpt && data.run?.failure_stage?.match(/URL|Fandom/)) setManual(true)
        throw Error(typeof data.detail === "string" ? data.detail : "Kiểm tra lại dữ liệu đầu vào.")
      }
      if(useExcerpt) data.read_method="manual"
      setManual(false)
      setReport(data)
    } catch (e) {
      setError(e instanceof Error ? e.message : "Không thể kết nối API.")
    } finally { setBusy(false) }
  }

  return <>
    <form onSubmit={e => {e.preventDefault(); check()}}>
      <textarea aria-label={kind === "text" ? "Văn bản" : "URL"} rows={kind === "text" ? 6 : 2}
        disabled={busy} maxLength={kind === "text" ? 12000 : 2083} value={value}
        onChange={e => {setValue(e.target.value); setReport(undefined); setRun(undefined); setError("");setManual(false);setExcerpt("")}}
        placeholder={kind === "text" ? "Nhập phát biểu hoặc đoạn văn cần kiểm chứng…" : "https://…"}/>
      <footer><span>{mode === "demo" ? "Chỉ thử gửi dữ liệu, chưa gọi AI." :
        mode === "live" ? (kind==="url" ? "Chỉ dùng URL công khai. Facebook được mở trong phiên riêng. Dữ liệu có thể gửi tới Fandom, Tavily và AI." : "Dữ liệu sẽ gửi đến Tavily và nhà cung cấp AI.") : "Cần kết nối backend."}</span>
        <button disabled={busy || !value.trim() || !["demo","live"].includes(mode)}>
          {busy ? "Đang xử lý…" : mode === "demo" ? "Gửi thử" : "Kiểm chứng"}</button></footer>
    </form>
    <div aria-live="polite">
      {error && <p role="alert">{error}</p>}
      {manual && <form onSubmit={e=>{e.preventDefault();check(true)}}>
        <label>Nội dung trang cần kiểm chứng
          <textarea rows={5} maxLength={12000} disabled={busy} value={excerpt}
            onChange={e=>setExcerpt(e.target.value)} placeholder="Dán đoạn cần kiểm chứng tại đây…"/>
        </label>
        <button disabled={busy || !excerpt.trim()}>Kiểm chứng đoạn đã dán</button>
      </form>}
      {report?.mode === "demo" && <article>Đã nhận dữ liệu thử. Chưa thực hiện kiểm chứng.</article>}
      {report?.mode === "live" && <p>{new Date(report.created_at).toLocaleString("vi-VN")}</p>}
      {report?.read_method && <p><strong>{methods[report.read_method]}</strong></p>}
      {report?.warning && <article role="alert">
        <strong>Báo cáo chưa hoàn tất</strong> · {report.warning}
        <p>Các luận điểm chưa kiểm chứng</p>
        <ul>{report.pending?.map(claim=><li key={claim}>{claim}</li>)}</ul>
      </article>}
      {report?.source_url && <p>Liên kết Google Dịch đã được chuyển về trang gốc tại{" "}
        <a href={report.source_url} target="_blank" rel="noreferrer">{report.source_url}</a>.
        Kết quả áp dụng cho nội dung gốc.</p>}
      {report?.findings.some(f=>f.sensitive) && <aside className="scope">
        <strong>Nội dung cần đối chiếu thận trọng</strong>
        <div>Mỗi kết quả chỉ áp dụng cho một luận điểm. Việc xác nhận một phát ngôn không
          chứng minh điều được nói là đúng và không thể hiện sự đồng tình với người nói.</div>
      </aside>}
      {report?.findings.map(f => <article key={f.claim}>
        <small>{types[f.kind] ?? "Luận điểm"}</small>
        <h2>{f.claim}</h2>
        <strong>{findingLabel(f)}</strong>
        {!["insufficient_evidence","unverifiable"].includes(f.verdict) && <> · Độ tin cậy {labels[f.confidence]}</>}
        <p>{f.explanation}</p>
        {f.kind==="attribution" && <p>Phạm vi kiểm tra chỉ gồm người phát ngôn và lời được dẫn.</p>}
        {f.reviewed && <p>Phân loại nguồn do AI ước tính.</p>}
        <Sources finding={f}/>
      </article>)}
      {run && <article><Monitor key={run.id} run={run} claims={report?.findings.map(f=>f.claim)}
        onSave={report ? updated=>{setRun(prev=>prev?.id===updated.id?updated:prev);onRun(updated)} : undefined}/></article>}
    </div>
  </>
}

createRoot(document.getElementById("root")!).render(<App/>)
