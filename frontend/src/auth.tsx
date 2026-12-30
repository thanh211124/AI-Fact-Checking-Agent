import {useEffect,useState, type ReactNode, type FormEvent} from "react"
import {SignIn} from "./signin"
import {request} from "./api"
import {KeyRound, LogOut, UserPlus} from "lucide-react"

type Role = "admin" | "reviewer" | "user"
export type Access = {enabled:boolean,username:string|null,role:Role|null,email?:string|null,
  google_client_id?:string|null, email_signup?:boolean,auth_ready?:boolean}
type Account = {username:string,role:Role,active:boolean,email?:string|null}
const names = {admin:"Quản trị viên", reviewer:"Người đánh giá", user:"Người dùng"}

function Credentials({onDone}:{onDone:(result:{username:string})=>void}) {
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState("")
  async function submit(event:FormEvent<HTMLFormElement>){
    event.preventDefault()
    const form=event.currentTarget
    const fields=Object.fromEntries(new FormData(form))
    setBusy(true)
    setError("")
    try {
      const result=await request("admin/accounts","POST",fields)
      form.reset()
      onDone(result)
    } catch(e){ setError(e instanceof Error?e.message:"Không thể kết nối.") }
    finally {setBusy(false)}
  }
  return <form className="credentials" onSubmit={submit}>
    <label>Tên đăng nhập<input required autoComplete="username" name="username"
      pattern="[a-z0-9][a-z0-9_.\-]{2,47}" title="3–48 ký tự, bắt đầu bằng chữ thường hoặc số"/></label>
    <label>Vai trò<select name="role" defaultValue="user">
      <option value="user">User</option><option value="reviewer">Reviewer</option><option value="admin">Admin</option>
    </select></label>
    <label>Mật khẩu (12–128 ký tự)<input type="password" name="password" required
      minLength={12} maxLength={128} autoComplete="new-password"/></label>
    {error && <div role="alert">{error}</div>}
    <button disabled={busy}>{busy?"Đang xử lý…":"Tạo tài khoản"}</button>
  </form>
}

export function Accounts({access}:{access:Access}){
  const [list,setList]=useState<Account[]>([])
  const [search,setSearch]=useState("")
  const [pending,setPending]=useState(false)
  const [notice,setNotice]=useState("")
  const [error,setError]=useState("")
  async function refresh(){
    try {setList(await request("admin/accounts"));setError("")}
    catch {setError("Chưa tải được danh sách tài khoản.")}
  }
  useEffect(()=>{void refresh()},[])
  async function toggle(a:Account){
    if(a.active && !window.confirm("Khóa tài khoản "+(a.email||a.username)+" và kết thúc các phiên đăng nhập?")) return
    setPending(true)
    setNotice("")
    try {
      await request("admin/accounts/"+encodeURIComponent(a.username)+"/active?active="+!a.active,"PUT")
      setNotice((a.active?"Đã khóa ":"Đã mở khóa ")+(a.email||a.username))
      await refresh()
    } catch {setError("Không thể đổi trạng thái tài khoản.")}
    finally {setPending(false)}
  }
  const matches=list.filter(a=>(a.username+" "+(a.email||"")).includes(search.trim().toLowerCase()))
  return <section>
    <h1>Quản lý tài khoản</h1>
    <p>{list.filter(a=>a.active).length} đang hoạt động · {list.filter(a=>!a.active).length} đã khóa</p>
    <details className="setup"><summary><KeyRound/> Phương thức đăng nhập</summary>
      <p>Email xác minh · {access.email_signup?"Đã cấu hình":"Chưa bật"}<br/>Google · {access.google_client_id?"Đã cấu hình":"Chưa bật"}</p>
      {!access.auth_ready && <p>Dừng máy chủ và chạy <code>.\setup-postgres.cmd</code> để cập nhật cơ sở dữ liệu. Không thêm <code>--admin</code>.</p>}
      <p>Chạy <code>.\setup-signin.cmd</code> trong thư mục dự án để cấu hình dịch vụ gửi email và Google Client ID, rồi khởi động lại máy chủ.</p>
    </details>
    <details className="create"><summary><UserPlus/> Thêm tài khoản</summary>
      <p>User xem lịch sử cá nhân. Reviewer có thể chấm kết quả của mình. Admin có quyền quản lý toàn hệ thống.</p>
      <Credentials onDone={result=>{setNotice("Đã tạo tài khoản "+result.username);setSearch("");void refresh()}}/>
    </details>
    <p role="status">{notice}</p>
    {error && <p role="alert">{error}</p>}
    <article>
      <input type="search" aria-label="Tìm tài khoản" placeholder="Tìm tên đăng nhập hoặc email" value={search} onChange={e=>setSearch(e.target.value)}/>
      {matches.length===0 && !error && <p>Không có tài khoản phù hợp.</p>}
      {matches.map(a=><div className="person" key={a.username}>
        <div><strong>{a.email||a.username}</strong>{a.username===access.username && " (Bạn)"}<div>{names[a.role]}</div></div>
        <small className={a.active?"":"blocked"}>{a.active?"Hoạt động":"Đã khóa"}</small>
        {a.username!==access.username && <button className="secondary" disabled={pending} onClick={()=>toggle(a)}>{a.active?"Khóa":"Mở khóa"}</button>}
      </div>)}
    </article>
  </section>
}

export function Profile({access}:{access:Access}){
  const [failed,setFailed]=useState(false)
  async function logout(){
    try {await request("auth/logout","POST"); location.reload()}
    catch {setFailed(true)}
  }
  const name=access.email||access.username
  if(!access.role||!name) return null
  return <div className="profile">
    <span className="avatar">{name.charAt(0).toUpperCase()}</span>
    <span title={name}><strong>{name}</strong>{names[access.role]}</span>
    <button className="icon" onClick={logout} aria-label="Đăng xuất" title="Đăng xuất"><LogOut/></button>
    {failed && <span role="alert">Chưa đăng xuất được. Hãy thử lại.</span>}
  </div>
}

export function Session({children}:{children:(access:Access)=>ReactNode}){
  const [state,setState]=useState<Access>()
  const [error,setError]=useState("")
  useEffect(()=>{
    const expire=()=>setState(s=>({...s,enabled:true,role:null,username:null,email:null}))
    window.addEventListener("expired",expire)
    request("auth/me").then(setState).catch(()=>setError("Không kiểm tra được phiên. Vui lòng tải lại trang."))
    return ()=>window.removeEventListener("expired",expire)
  },[])
  if(!state) return <main><p>{error||"Đang kết nối…"}</p></main>
  if(state.enabled && !state.username) return <SignIn config={state} onDone={setState}/>
  return <>{children(state)}</>
}
