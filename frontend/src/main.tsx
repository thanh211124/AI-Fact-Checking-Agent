import {useEffect, useState} from "react"
import {createRoot} from "react-dom/client"
import "@fontsource/be-vietnam-pro/400.css"
import "@fontsource/be-vietnam-pro/500.css"
import "@fontsource/be-vietnam-pro/600.css"
import "@fontsource/be-vietnam-pro/700.css"
import {ArrowUpRight, ChartNoAxesCombined, ClipboardCheck, FileText, History,
  Link2, LoaderCircle, LockKeyhole, Printer, Search, Users, X} from "lucide-react"
import "./style.css"
import {Session,Profile,Accounts,type Access} from "./auth"
import {api} from "./api"
import {Brand} from "./signin"
import {RankingPanel, type RankedSource, type Candidate} from "./ranking"
import {HistoryPanel, Monitor, evidenceLabels, type Coverage, type Run} from "./monitor"
import {Answer, methods, type AnswerData} from "./answer"

type Finding = AnswerData & {
  adjusted: boolean
  reviewed: boolean
  supporting: number[]
  contradicting: number[]
  coverage?:Coverage|null
  review_failed?:boolean
  searches?:{purpose:string, query:string, returned:number, added:number, failed:boolean, duplicates:number, unusable:number}[]
  sources: RankedSource[]
  excluded?: Candidate[]
  stop_reason?: string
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
  background:"Bối cảnh chuyên ngành",
  event:"Sự kiện", original:"Tài liệu gốc", counter:"Đính chính, phủ nhận", critique:"Phản biện", response:"Phản hồi", gap:"Tìm bổ sung", funeral:"Tường thuật lễ tang"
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
        <h3>{f.disputed_title && (group==="supports" || group==="contradicts")
          ? group==="supports"?"Nguồn có nội dung cùng chiều":"Nguồn có nội dung khác chiều"
          : name} <span>{members.length}</span></h3>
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
type Report = {mode: string, created_at: string, findings: Finding[], read_method?:string, source_url?:string,
  pending?:string[], warning?:string}

function App({access}:{access:Access}) {
  const canReview=access.role!=="user"
  const [page,setPage]=useState("check")
  const [mode, setMode] = useState("connecting")
  const [kind, setKind] = useState("text")
  const [latest, setLatest] = useState<Run>()
  useEffect(() => {
    fetch("/health").then(r => r.json()).then(data => setMode(data.mode))
      .catch(() => setMode("offline"))
  }, [])

  return <>
    <header className="topbar"><div>
    <Brand/>
    <nav className="pages" aria-label="Điều hướng">
      <button aria-pressed={page==="check"} onClick={()=>setPage("check")}><ClipboardCheck/>Kiểm chứng</button>
      <button aria-pressed={page==="history"} onClick={()=>setPage("history")}>{canReview?<><ChartNoAxesCombined/>Theo dõi & đánh giá</>:<><History/>Lịch sử</>}</button>
      {access.role==="admin" && <button aria-pressed={page==="accounts"} onClick={()=>setPage("accounts")}><Users/>Tài khoản</button>}
    </nav>
    <Profile access={access}/>
    </div></header>
    <main>
    <section hidden={page!=="check"}>
    <div className="banner">
      <span className={"mode "+mode}>{mode==="live"?"Trực tuyến":mode==="demo"?"Chế độ thử":mode==="offline"?"API ngoại tuyến":"Đang kết nối"}</span>
      <h1>Kiểm chứng thông tin</h1>
      <p>Đối chiếu tối đa 3 luận điểm với các nguồn trên web.</p>
    </div>
    <nav className="tabs" aria-label="Nguồn đầu vào">{["text","url"].map(k => <button key={k} type="button"
      aria-pressed={kind === k} onClick={() => setKind(k)}>
      {k === "text" ? <><FileText/>Văn bản</> : <><Link2/>Đường dẫn</>}</button>)}</nav>
    {["text","url"].map(k => <section key={k} hidden={kind !== k}>
      <CheckPanel signedIn={!!access.username} canReview={canReview} kind={k} mode={mode} onRun={setLatest}/>
    </section>)}
    </section>
    {page==="history" && <HistoryPanel latest={latest} canReview={canReview} global={access.role==="admin"}/>}
    {page==="accounts" && access.role==="admin" && access.username && <Accounts access={access}/>}
  </main></>
}

const examples=[
  "Con người chỉ sử dụng 10% bộ não.",
  "Âm thanh truyền trong nước nhanh hơn trong không khí.",
  "Bác Hồ ra đi tìm đường cứu nước năm 1911."
]

function CheckPanel({kind,mode,onRun,canReview,signedIn}:{kind:string,mode:string,onRun:(run:Run)=>void,canReview:boolean,signedIn:boolean}) {
  const [value, setValue] = useState("")
  const [busy, setBusy] = useState(false)
  const [report, setReport] = useState<Report>()
  const [run, setRun] = useState<Run>()
  const [error, setError] = useState("")
  const [manual, setManual] = useState(false)
  const [excerpt, setExcerpt] = useState("")
  const isText=kind==="text"
  const limit=isText?12000:2083
  function edit(next:string){
    setValue(next);setReport(undefined);setRun(undefined);setError("");setManual(false);setExcerpt("")
  }
  async function check(useExcerpt=false) {
    setBusy(true)
    setError("")
    setReport(undefined)
    setRun(undefined)
    try {
      const r = await api("check", {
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
    <form className="composer" onSubmit={e => {e.preventDefault(); check()}}>
      <div className="editor">
        <textarea aria-label={isText?"Văn bản":"URL"} rows={isText?5:2}
          disabled={busy} maxLength={limit} value={value}
          onChange={e=>edit(e.target.value)}
          placeholder={isText?"Nhập hoặc dán nội dung bạn muốn kiểm chứng…":"https://…"}/>
        <div className="counter">
          {value && <button type="button" disabled={busy} className="text-link" onClick={()=>edit("")}><X/> Xóa</button>}
          <span>{value.length.toLocaleString("vi-VN")} / {limit.toLocaleString("vi-VN")}</span>
        </div>
      </div>
      <footer><span><LockKeyhole/>{mode === "demo" ? "Chỉ thử gửi dữ liệu, chưa gọi AI." :
        mode === "live" ? (kind==="url" ? "Chỉ dùng URL công khai. Facebook được mở trong phiên riêng. Dữ liệu có thể gửi tới Fandom, Tavily và AI." : "Dữ liệu sẽ gửi đến Tavily và nhà cung cấp AI.") : "Cần kết nối backend."}</span>
        <button disabled={busy || !value.trim() || !["demo","live"].includes(mode)}>
          {busy ? <><LoaderCircle className="spin"/>Đang xử lý…</> : <><Search/>{mode==="demo"?"Gửi thử":"Kiểm chứng"}</>}</button></footer>
      {signedIn && <div className="save-hint">Nội dung bạn gửi và kết quả sẽ được lưu trong lịch sử cá nhân. Tránh gửi thông tin riêng tư.</div>}
    </form>
    {isText && !value && !busy && <div className="examples">
      <h2>Thử với một câu mẫu</h2>
      <div>{examples.map(text=><button key={text} onClick={()=>edit(text)}>{text}<ArrowUpRight/></button>)}</div>
    </div>}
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
      {report?.mode === "live" && <div className="tools">
        <time>{new Date(report.created_at).toLocaleString("vi-VN")}</time>
        <button className="secondary" onClick={()=>window.print()}><Printer/> In / Lưu PDF</button>
      </div>}
      {report?.read_method && <p><strong>{methods[report.read_method]}</strong></p>}
      {report?.warning && !!report.pending?.length && <article role="alert">
        <strong>Báo cáo chưa hoàn tất</strong> · {report.warning}
        <p>Các luận điểm chưa kiểm chứng</p>
        <ul>{report.pending?.map(claim=><li key={claim}>{claim}</li>)}</ul>
      </article>}
      {report?.source_url && <p>Liên kết Google Dịch đã được chuyển về trang gốc tại{" "}
        <a href={report.source_url} target="_blank" rel="noreferrer">{report.source_url}</a>.
        Kết quả áp dụng cho nội dung gốc.</p>}
      {report?.findings.map(f => <article className="finding" key={f.claim}>
        <Answer finding={f}/>
        {f.review_failed && <p className="no-ref">Nhận xét chỉ dựa trên phần tài liệu đã đối chiếu được.</p>}
        {canReview && !!f.searches?.length && <details className="source-details technical">
          <summary>Xem cách tìm và đối chiếu nguồn</summary>
          {f.reviewed && <p>Phân loại nguồn do AI ước tính.</p>}
          <Sources finding={f}/>
        </details>}
      </article>)}
      {run && canReview && <article className="technical"><Monitor key={run.id} run={run} claims={report?.findings.map(f=>f.claim)}
        onSave={report ? updated=>{setRun(prev=>prev?.id===updated.id?updated:prev);onRun(updated)} : undefined}/></article>}
    </div>
  </>
}

createRoot(document.getElementById("root")!).render(
  <Session>{state=><App access={state}/>}</Session>)
