export async function api(path:string, options:RequestInit={}) {
  const response = await fetch("/api/v1/"+path, {...options,cache:"no-store",
    headers:{"X-FactCheck":"1","Content-Type":"application/json"}})
  if(response.status===401 && !path.startsWith("auth/")) window.dispatchEvent(new Event("expired"))
  return response
}

export async function request(path:string,method="GET",data?:unknown){
  const response = await api(path,{method,body:JSON.stringify(data)}).catch(()=>{
    throw new Error("Không thể kết nối máy chủ. Vui lòng thử lại.")
  })
  const result = await response.json().catch(()=>null)
  if(!response.ok || !result) throw new Error(typeof result?.detail==="string"?result.detail:"Yêu cầu thất bại.")
  return result
}
