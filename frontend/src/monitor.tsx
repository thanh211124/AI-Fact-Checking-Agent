import {useEffect, useState} from "react"
import {api} from "./api"

import {Answer, methods, verdicts, type AnswerData} from "./answer"
import {ChevronDown, FileText, Link2} from "lucide-react"
const checks: Record<string,string> = {
  valid: "Trích dẫn đúng cấu trúc", invalid: "Sai chỉ số hoặc trùng nhóm",
  missing: "Thiếu trích dẫn", no_sources: "Thiếu nguồn", not_required: "Không yêu cầu dẫn nguồn"
}
export type Coverage = {groups:Record<string,number>, perspectives:number, search_failures:number, evidence:string}
export const evidenceLabels:Record<string,string> = {
  sufficient:"Đủ theo tiêu chí", insufficient:"Chưa đủ", conflicting:"Còn mâu thuẫn",
  unverifiable:"Không thể chấm", incomplete:"Chưa rà soát hết"
}
type Span = {stage:string, duration_ms:number, tokens:number|null, status:string,
  http_status:number|null, claim_number:number|null}
type Evaluation = {citation_check:string, verdict:string, expected:string|null,
  candidates?:number|null, page_passages?:number|null, extra_search?:boolean,
  coverage?:Coverage|null,
  reviewed:boolean, qualifying:number|null, adjusted:boolean, conflict:boolean, sensitive:boolean|null,
  citations:number, sources:number, cited_hosts:number}
type SavedCheck = {kind:"text"|"url", original:string, read_method?:string|null,
  findings:AnswerData[], pending:string[]}
export type Run = {id:string, started_at:string, mode:string, duration_ms:number, status:number,
  record?:SavedCheck|null,
  spans:Span[], evals:Evaluation[], failure_stage:string|null}
type History = {runs:Run[], summary:{runs:number, completed:number, claims:number,
  sensitive:number, adjusted:number, reviewed:number, conflicts:number, negative_labels:number,
  false_positives:number, abstained:number, correct_abstentions:number,
  confidence_groups:Record<string,{total:number,correct:number}>,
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
      const response = await api("runs/"+run.id+"/evals", {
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
      {e.candidates!=null && <div>{e.candidates} URL ứng viên · {e.page_passages} đoạn lấy từ nội dung trang
        {e.extra_search && " · Đã tìm bổ sung"}</div>}
      {e.reviewed && <div>Qua đối chiếu {e.qualifying} nguồn{e.conflict && " · Có mâu thuẫn"}</div>}
      {e.coverage && <div>Bằng chứng · {evidenceLabels[e.coverage.evidence]}
        {e.sensitive && <> · {e.coverage.perspectives}/4 nhóm góc nhìn · {e.coverage.groups.critique} phản biện · {e.coverage.groups.response} phản hồi</>}
      </div>}
      {e.adjusted && <div>Đã điều chỉnh kết luận hoặc độ tin cậy sau kiểm tra.</div>}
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

function status(r:Run) {
  if(r.status!==200) return "Lỗi"
  if(r.failure_stage) return "Chưa hoàn tất"
  return r.mode==="demo"?"Chạy thử":"Hoàn tất"
}

function Overview({data}:{data:History}){
  const s=data.summary
  const failures=data.runs.filter(r=>r.mode==="live" && r.status!==200).length
  const partial=s.runs-s.completed-failures
  return <article>
    <h2>Hiệu quả kiểm chứng</h2>
    <p>Thống kê các lượt trực tuyến trong {data.runs.length} lượt gần nhất, không tính chế độ thử.</p>
    <div className="stats overview">
      <div>Hoàn tất<b>{s.completed}/{s.runs}</b></div>
      <div>Thời gian trung bình<b>{s.mean_ms===null?"—":seconds(s.mean_ms)}</b></div>
      <div>Thiếu bằng chứng<b>{s.insufficient}/{s.claims}</b></div>
      <div>Khớp đáp án<b>{s.accuracy===null?"Chưa chấm":(s.accuracy*100).toFixed(1)+"%"}</b></div>
    </div>
    {s.runs>0 && <>
      <div className="distribution" aria-hidden="true">
        <span style={{flex:s.completed}}/><span style={{flex:partial}}/><span style={{flex:failures}}/>
      </div>
      <div className="legend"><span>{s.completed} hoàn tất</span><span>{partial} chưa hoàn tất</span><span>{failures} lỗi</span></div>
    </>}
    <p>{s.graded?"Khớp "+s.correct+"/"+s.graded+" luận điểm đã chấm.":"Chưa có đáp án chuẩn để tính độ chính xác."} Còn {s.claims-s.graded} luận điểm chưa chấm trong các lượt hoàn tất.</p>
    {s.confidence_groups && <details>
      <summary>Đối chiếu nguồn và độ tin cậy</summary>
      <p>{s.sensitive} luận điểm nhạy cảm · {s.reviewed} lượt rà soát · {s.conflicts} mâu thuẫn · {s.adjusted} điều chỉnh.</p>
      <p>Trong {s.negative_labels} luận điểm có đáp án Sai, hệ thống kết luận Đúng ở {s.false_positives} trường hợp.</p>
      <p>Số lần không kết luận khớp nhãn chuẩn · {s.abstained ? s.correct_abstentions+"/"+s.abstained : "Chưa có mẫu"}</p>
      {Object.entries(s.confidence_groups).map(([level,g])=><div key={level}>
        Độ tin cậy {level==="high"?"cao":level==="medium"?"trung bình":"thấp"} · {g.total ? g.correct+"/"+g.total+" khớp" : "Chưa có mẫu"}
      </div>)}
    </details>}
  </article>
}

function HistoryEntry({run:r,canReview}:{run:Run,canReview:boolean}) {
  const [expanded,setExpanded]=useState(false)
  const record=r.record
  const isUrl=record?.kind==="url"
  const first=record?.findings[0]
  return <details className="run" onToggle={e=>setExpanded(e.currentTarget.open)}>
    <summary>
      <span className="run-icon">{isUrl?<Link2/>:<FileText/>}</span>
      <span className="run-summary">
        <strong>{record?.original || "Lượt kiểm chứng chỉ có số liệu"}</strong>
        <span className="run-meta">
          <time dateTime={r.started_at}>{new Date(r.started_at).toLocaleString("vi-VN")}</time>
          {" · "}{status(r)}{record && record.findings.length>1 && " · "+record.findings.length+" luận điểm"}
        </span>
        {first && <span className="run-preview">{first.calculated?"Phép tính":first.context_notes?.length?"Theo tư liệu":"AI"} · {first.assessment}</span>}
      </span>
      <ChevronDown/>
    </summary>
    {expanded && <div className="run-body">
      {record ? <>
        {isUrl && <a href={record.original} target="_blank" rel="noreferrer">Mở đường dẫn đã kiểm chứng ↗</a>}
        {record.read_method && <p>{methods[record.read_method]}</p>}
        {r.mode==="demo" && <p>Đây là lượt thử, chưa có nhận xét của AI.</p>}
        {r.status!==200 && <p role="alert">Không hoàn tất kiểm chứng ở bước {r.failure_stage ?? "xử lý"}.</p>}
        {record.findings.map((f,i)=><Answer key={i} finding={f}/>)}
        {!!record.pending.length && <p>Chưa kiểm chứng xong · {record.pending.join(" · ")}</p>}
      </> : <>
        <p>Không có nội dung để hiển thị. Chỉ chủ tài khoản xem được các báo cáo đã lưu từ khi có tính năng này.</p>
        {!canReview && r.evals.map((e,i)=><p key={i}>Luận điểm {i+1} · {verdicts[e.verdict]}</p>)}
      </>}
      {canReview && <Monitor run={r} claims={record?.findings.map(f=>f.claim)}/>}
    </div>}
  </details>
}

function searchable(text:string) {
  return text.normalize("NFD").replace(/\p{M}/gu,"").toLowerCase().replace(/đ/g,"d")
}

export function HistoryPanel({latest,canReview,global}:{latest?:Run,canReview:boolean,global:boolean}) {
  const [data,setData] = useState<History>()
  const [error,setError] = useState(false)
  const [version,refresh]=useState(0)
  const [filter,setFilter]=useState("")
  const [search,setSearch]=useState("")
  useEffect(()=>{
    const controller = new AbortController()
    setError(false)
    api("runs",{signal:controller.signal}).then(r=>{
      if (!r.ok) throw Error()
      return r.json()
    }).then(d=>{if(!controller.signal.aborted)setData(d)}).catch(()=>{if(!controller.signal.aborted)setError(true)})
    return ()=>controller.abort()
  },[latest,version])
  const query=searchable(search.trim())
  const rows=(data?.runs??[]).filter(r=>{
    if(query && ![r.id,r.record?.original,...(r.record?.findings.map(f=>f.claim)??[])]
      .some(value=>value && searchable(value).includes(query))) return false
    if(filter==="pending") return status(r)==="Hoàn tất" && r.evals.some(e=>e.expected===null)
    return !filter || filter===status(r)
  })
  return <section>
    <h1>{global?"Theo dõi hệ thống":canReview?"Theo dõi & đánh giá":"Lịch sử của bạn"}</h1>
    <div className="tools">
      <span>{global?"Tối đa 100 lượt gần nhất của mọi tài khoản.":"Tối đa 100 lượt gần nhất của bạn."}</span>
      <button className="secondary" onClick={()=>refresh(v=>v+1)}>Làm mới</button>
    </div>
    {error?<p role="alert">Không tải được lịch sử. Hãy thử làm mới.</p>:!data?<p>Đang tải lịch sử…</p>:<>
      {canReview && <Overview data={data}/>}
      <article>
        <h2>Lượt kiểm chứng ({rows.length}/{data.runs.length})</h2>
        <p>Chọn một lượt để xem lại nhận xét, lý do và nguồn dẫn.{global && " Nội dung của tài khoản khác được ẩn."}</p>
        <div className="filters">
          <input type="search" value={search} onChange={e=>setSearch(e.target.value)} aria-label="Tìm lịch sử" placeholder="Tìm theo nội dung hoặc đường dẫn…"/>
          <select aria-label="Lọc lượt kiểm chứng" value={filter} onChange={e=>setFilter(e.target.value)}>
            <option value="">Mọi trạng thái</option>
            {["Hoàn tất","Chưa hoàn tất","Lỗi","Chạy thử"].map(label=><option key={label}>{label}</option>)}
            {canReview && <option value="pending">Chưa chấm đủ</option>}
          </select>
        </div>
        {!rows.length && <p>{data.runs.length?"Không có kết quả khớp bộ lọc.":"Chưa có lượt kiểm chứng nào."}</p>}
        {rows.map(r=><HistoryEntry key={r.id} run={r} canReview={canReview}/>)}
      </article>
    </>}
  </section>
}
