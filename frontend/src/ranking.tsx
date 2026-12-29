export type Candidate = {
  title:string, url:string, priority:number, relevance?:number|null, reason:string
}
export type RankedSource = Candidate & {
  content:string, basis?:string, quote?:string, counted:boolean, perspective?:string,
  score?:number|null, points:Record<string,number>, from_page:boolean, rationale:string, origin:string, provenance?:string
}
const criteria:Record<string,[string,number]> = {
  authority:["Chuyên môn",25], evidence:["Bằng chứng trực tiếp",25], relevance:["Liên quan",20],
  independence:["Độc lập ước tính",15], time:["Đúng thời kỳ",10], transparency:["Xuất xứ",5]
}

export function RankingPanel({sources,excluded,total,stop}:{
  sources:RankedSource[],excluded:Candidate[],total:number,stop?:string
}) {
  const rows = sources.map((s,i)=>({s,id:i+1})).sort((a,b)=>(b.s.score??-1)-(a.s.score??-1))
  return <section className="ranking">
    <h3>Vì sao chọn những nguồn này?</h3>
    <div className="stats">
      <div>Kết quả tìm kiếm<b>{total}</b></div>
      <div>URL riêng biệt<b>{sources.length+excluded.length}</b></div>
      <div>Đưa vào đối chiếu<b>{sources.length}</b></div>
      <div>Dùng để kết luận<b>{sources.filter(s=>s.counted).length}</b></div>
    </div>
    {stop && <p>{stop}</p>}
    <details>
      <summary>Bảng xếp hạng và lý do chọn nguồn</summary>
      <p>Điểm ưu tiên áp dụng riêng cho luận điểm này. Điểm cao không bảo đảm thông tin đúng.
        Nguồn trùng xuất xứ hoặc sai thời kỳ vẫn có thể bị loại.</p>
      {rows.map(({s,id})=><details key={s.url} className="rank-row">
        <summary>#{id} · {s.score == null ? "Chưa chấm" : s.score+"/100"} · {new URL(s.url).hostname}
          {s.counted ? " · Đã dùng" : " · Tham khảo"}</summary>
        <a href={s.url} target="_blank" rel="noreferrer">{s.title}</a>
        <p>{s.reason}</p>
        {s.rationale && <p>Nhận xét của AI · {s.rationale}</p>}
        {s.origin && <p>Xuất xứ theo AI · {s.origin}</p>}
        {s.provenance && <p>Dấu vết xuất xứ trong bài · “{s.provenance}”</p>}
        <p>{s.from_page?"Trích từ nội dung trang":"Đoạn kết quả tìm kiếm"} · Tavily {s.relevance?.toFixed(3)??"không có điểm"} · Sơ tuyển {s.priority}/100</p>
        {s.score!=null && Object.entries(criteria).map(([key,[name,max]])=>
          <div className="criterion" key={key}><span>{name}</span>
            <meter aria-label={name} value={s.points[key]} max={max}/>
            <span>{s.points[key]}/{max}</span>
          </div>)}
        {s.quote && <blockquote>{s.quote}</blockquote>}
      </details>)}
    </details>
    {!!excluded.length && <details>
      <summary>Nguồn dừng ở vòng sơ tuyển · {excluded.length}</summary>
      {excluded.map(s=><div key={s.url} className="assessment">
        <a href={s.url} target="_blank" rel="noreferrer">{s.title}</a>
        <div>Sơ tuyển {s.priority}/100 · {s.reason}</div>
      </div>)}
    </details>}
  </section>
}
