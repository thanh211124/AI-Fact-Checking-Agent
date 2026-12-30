import {ArrowUpRight, Sparkles} from "lucide-react"

export const verdicts: Record<string,string> = {
  true: "Đúng", false: "Sai", partially_true: "Đúng một phần",
  misleading: "Gây hiểu nhầm", insufficient_evidence: "Chưa đủ bằng chứng",
  unverifiable: "Không thể kiểm chứng"
}

type Reference = {id:number, title:string, url:string, quote:string, from_page:boolean,
  counted:boolean, perspective:string, reason:string}

export type AnswerData = {
  calculated?:boolean
  context_notes?:{heading:string,text:string,publisher:string,date:string,url:string}[]
  disputed_title?:boolean
  kind:string
  sensitive:boolean
  claim:string
  verdict:string
  confidence:string
  assessment:string
  explanation:string
  references:Reference[]
}
const labels: Record<string,string> = {
  ...verdicts, low: "thấp", medium: "trung bình", high: "cao"
}

function findingLabel(f: AnswerData) {
  if(f.disputed_title) return "Lập trường của Việt Nam"
  if (f.kind === "attribution") {
    if(f.verdict==="true") return "Có bằng chứng về việc phát ngôn"
    if(f.verdict==="false") return "Có bằng chứng bác bỏ việc phát ngôn"
  }
  if(f.sensitive && f.verdict==="true") return "Bằng chứng phù hợp với luận điểm"
  if(f.sensitive && f.verdict==="false") return "Bằng chứng mâu thuẫn với luận điểm"
  return labels[f.verdict]
}

export const methods: Record<string,string> = {
  facebook:"Bài Facebook công khai do Playwright đọc trong phiên chưa đăng nhập",
  manual:"Kết quả dựa trên đoạn bạn dán, chưa đối chiếu với nội dung gốc của URL.",
  extract:"Nội dung do Tavily đọc từ URL",
  fandom:"Nội dung bài viết từ API công khai của Fandom",
  indexed:"Bản đã lập chỉ mục của URL này, có thể khác trang hiện tại",
  excerpt:"Chỉ kiểm chứng đoạn trích đã lập chỉ mục của URL này. Đoạn trích có thể đã cũ."
}

function WithLinks({text,refs}:{text:string,refs:Reference[]}) {
  return <>{text.split(/(\[\d+\]|#\d+)/g).map((part,i)=>{
    if(i%2===0) return part.split(/(\b\d{1,2} tháng \d{1,2} năm \d{4}\b|\b\d{4}\b)/g)
      .map((piece,j)=>j%2 ? <strong key={i+"-"+j}>{piece}</strong> : piece)
    const ref=refs.find(r=>(r.counted || r.perspective==="context") && r.id===Number(part.replace(/\D/g,"")))
    return ref ? <a key={i} className="inline-ref" title={ref.title}
      href={ref.url} target="_blank" rel="noreferrer">[{ref.id}]</a> : null
  })}</>
}

export function Answer({finding:f}:{finding:AnswerData}) {
  const refs=f.references ?? []
  const notes=f.context_notes ?? []
  const certain=!["insufficient_evidence","unverifiable"].includes(f.verdict)
  return <section className="answer">
    <h2 className="answer-question">{f.kind==="allegation" ? <>Nội dung cần kiểm chứng · <q>{f.claim}</q></> : f.claim}</h2>
    <div className="assessment-head">
      <strong><Sparkles/> Kết luận và nhận xét</strong>
      <span className={"verdict "+f.verdict}>{findingLabel(f)}</span>
      {certain && <span>Độ tin cậy {labels[f.confidence]}</span>}
    </div>
    <p className="answer-lead"><WithLinks text={f.assessment || findingLabel(f)} refs={refs}/></p>
    {f.explanation.split(/\n+/).filter(Boolean).map((part,i)=>
      <p key={i}><WithLinks text={part} refs={refs}/></p>)}
    {f.kind==="attribution" && <p>Việc xác nhận ai đã phát biểu chưa chứng minh nội dung phát biểu là đúng.</p>}
    {["Nguồn dùng để kết luận","Nguồn giải thích bối cảnh","Trích đoạn cần đối chiếu thêm"].map((title,index)=>{
      const group=refs.filter(r=>(r.counted?0:r.perspective==="context"?1:2)===index)
      return group.length>0 && <section key={title} className="cited">
        <h3>{title}</h3>
        {index===2 && <p>Các đoạn này chỉ để tham khảo và chưa được dùng làm căn cứ kết luận.</p>}
        {group.map(s=><blockquote key={s.id}>
          <a href={s.url} target="_blank" rel="noreferrer">[{s.id}] {s.title || new URL(s.url).hostname} <ArrowUpRight/></a>
          <div>{new URL(s.url).hostname} · {/^(Trích đoạn bảo tàng|Tư liệu chọn trước)/.test(s.reason)?"Tư liệu chọn trước":s.from_page?"Nội dung trang":"Trích đoạn tìm kiếm"}</div>
          <q>{s.quote}</q>
          <span className="print-only">{s.url}</span>
          {!s.counted && <div>{s.reason}</div>}
        </blockquote>)}
      </section>
    })}
    {f.calculated && <p className="no-ref">Kết quả tính trực tiếp bằng số học chính xác.</p>}
    {!f.calculated && !refs.length && !notes.length && <p className="no-ref">{f.kind==="opinion"
      ?"Nhận xét dựa trên cách diễn đạt của câu. Không có nguồn bên ngoài được dùng."
      :"Chưa có trích dẫn đủ điều kiện cho luận điểm này."}</p>}
    {!!notes.length && <div className="context-sections">
      {notes.map(n=><section key={n.url}>
        <h3>{n.heading}</h3>
        <p>{n.text}</p>
        <a href={n.url} target="_blank" rel="noreferrer">{n.publisher} · {n.date} <ArrowUpRight/></a>
        <span className="print-only">{n.url}</span>
      </section>)}
      <p className="no-ref">Tư liệu bối cảnh được chọn trước.</p>
    </div>}
  </section>
}
