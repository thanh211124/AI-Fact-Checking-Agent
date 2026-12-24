import {useEffect, useState} from "react"

export const verdicts: Record<string,string> = {
  true: "Đúng", false: "Sai", partially_true: "Đúng một phần",
  misleading: "Gây hiểu nhầm", insufficient_evidence: "Chưa đủ bằng chứng",
  unverifiable: "Không thể kiểm chứng"
}
const checks: Record<string,string> = {
  valid: "Trích dẫn đúng cấu trúc", invalid: "Sai chỉ số hoặc trùng nhóm",
  missing: "Thiếu trích dẫn", no_sources: "Thiếu nguồn", not_required: "Không yêu cầu dẫn nguồn"
}
type Span = {stage:string, duration_ms:number, tokens:number|null, status:string,
  http_status:number|null, claim_number:number|null}
type Evaluation = {citation_check:string, verdict:string, expected:string|null,
  citations:number, sources:number, cited_hosts:number}
export type Run = {id:string, started_at:string, mode:string, duration_ms:number, status:number,
  spans:Span[], evals:Evaluation[], failure_stage:string|null}
type History = {runs:Run[], summary:{runs:number, completed:number, claims:number,
  graded:number, correct:number, accuracy:number|null, insufficient:number, mean_ms:number|null}}
const seconds = (ms:number) => (ms/1000).toLocaleString("vi-VN",{maximumFractionDigits:2}) + " s"

export function Monitor({run, claims, onSave}:{run:Run, claims?:string[], onSave?:(r:Run)=>void}) {
  const [labels,setLabels] = useState(run.evals.map(e=>e.expected))
  const [message,setMessage] = useState("")
  const [saving,setSaving] = useState(false)
  const tokens = run.spans.flatMap(s=>s.tokens === null ? [] : [s.tokens])
  async function save() {
    setSaving(true)
    try {
      const response = await fetch("/api/v1/runs/"+run.id+"/evals", {
        method:"PUT", headers:{"Content-Type":"application/json"}, body:JSON.stringify(labels)
      })
      if (!response.ok) throw Error()
      onSave?.(await response.json())
      setMessage("Đã lưu đáp án.")
    } catch { setMessage("Không lưu được. Hãy kiểm tra lại lịch sử lượt chạy.") }
    finally { setSaving(false) }
  }
  return <section className="monitor">
    <h2>Observability · Theo dõi lượt chạy</h2>
    <div className="stats">
      <div>Thời gian<b>{seconds(run.duration_ms)}</b></div>
      <div>Gọi dịch vụ<b>{run.spans.length}</b></div>
      <div>Token đã ghi nhận<b>{tokens.length ? tokens.reduce((a,b)=>a+b,0) : "—"}</b></div>
      <div>Trạng thái<b>HTTP {run.status}</b></div>
    </div>
    {run.failure_stage && <p role="alert">Lỗi ở bước {run.failure_stage}</p>}
    <details><summary>Chi tiết từng bước · {run.id.slice(0,8)}</summary>
      <code>{run.id}</code>
      {run.spans.map((s,i)=><div key={i} className="step">
        <span>{s.claim_number && "#"+s.claim_number+" · "}{s.stage}</span>
        <span>{s.status==="error" ? "Lỗi" : "OK"} {s.http_status} · {s.duration_ms} ms
          {s.tokens !== null && " · "+s.tokens+" token"}</span>
      </div>)}
    </details>
    <h2>Evals · Đánh giá kết quả</h2>
    {!run.evals.length ? <p>Chưa có luận điểm hoàn tất để đánh giá.</p> :
      <p>Kiểm tra trích dẫn chỉ xác nhận cấu trúc. Độ chính xác được tính trên các luận điểm có đáp án chuẩn.</p>}
    {run.evals.map((e,i)=><div className="assessment" key={i}>
      <strong>#{i+1} · {claims?.[i] ?? verdicts[e.verdict]}</strong>
      <div>{checks[e.citation_check]} · Dẫn {e.citations}/{e.sources} nguồn từ {e.cited_hosts} tên miền</div>
      {onSave && <label>Đáp án chuẩn <select disabled={saving} value={labels[i]??""}
        onChange={event=>{setLabels(labels.map((v,j)=>j===i ? event.target.value||null : v));setMessage("")}}>
        <option value="">Chưa đối chiếu</option>
        {Object.entries(verdicts).map(([v,title])=><option key={v} value={v}>{title}</option>)}
      </select></label>}
      {e.expected && <div>Đáp án đã lưu · {verdicts[e.expected]} · {e.verdict===e.expected?"Khớp":"Không khớp"}</div>}
    </div>)}
    {onSave && run.evals.length>0 && <footer><button disabled={saving} onClick={save}>Lưu đánh giá</button>{message}</footer>}
  </section>
}

export function HistoryPanel({latest}:{latest?:Run}) {
  const [data,setData] = useState<History>()
  const [error,setError] = useState(false)
  useEffect(()=>{
    const controller = new AbortController()
    fetch("/api/v1/runs",{signal:controller.signal}).then(r=>{
      if (!r.ok) throw Error()
      return r.json()
    }).then(d=>{setData(d);setError(false)}).catch(()=>{if(!controller.signal.aborted)setError(true)})
    return ()=>controller.abort()
  },[latest])
  if(error) return <p>Không tải được lịch sử. Hãy kiểm tra phiên bản backend.</p>
  if(!data) return null
  const s = data.summary
  return <article>
    <h2>Lịch sử và đánh giá</h2>
    <p>Tổng hợp các lượt trực tuyến trong 100 lượt gần nhất.</p>
    <div className="stats">
      <div>Hoàn tất<b>{s.completed}/{s.runs}</b></div>
      <div>Trung bình<b>{s.mean_ms===null?"—":seconds(s.mean_ms)}</b></div>
      <div>Thiếu bằng chứng<b>{s.insufficient}/{s.claims}</b></div>
      <div>Độ chính xác<b>{s.accuracy===null?"Chưa có":(s.accuracy*100).toFixed(1)+"%"}</b></div>
    </div>
    <p>Khớp {s.correct}/{s.graded} luận điểm đã gắn đáp án chuẩn.</p>
    <details><summary>Xem lịch sử ({data.runs.length})</summary>
      {data.runs.map(r=><details key={r.id}>
        <summary>{new Date(r.started_at).toLocaleString("vi-VN")} · {r.mode} · HTTP {r.status} · {seconds(r.duration_ms)}</summary>
        <Monitor run={r}/>
      </details>)}
    </details>
  </article>
}
