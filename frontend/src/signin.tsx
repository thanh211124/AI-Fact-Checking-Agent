import {useEffect, useRef, useState, type FormEvent} from "react"
import {ArrowLeft, ArrowRight, Eye, EyeOff, KeyRound, LoaderCircle, LockKeyhole, Mail, UserRound} from "lucide-react"
import type {Access} from "./auth"
import {request} from "./api"
import coast from "./coast.svg"

export function Brand(){
  return <span className="brand"><img src="/mark.svg" alt=""/>FactCheck<span>AI</span></span>
}

type GoogleResult = {credential:string}
type GoogleId = {
  initialize:(config:{client_id:string, callback:(result:GoogleResult)=>void})=>void,
  renderButton:(target:HTMLElement, config:Record<string,string|number>)=>void
}
declare global { interface Window { google?:{accounts?:{id?:GoogleId}} } }

function GoogleButton({clientId,onToken}:{clientId:string,onToken:(value:string)=>void}) {
  const box=useRef<HTMLDivElement>(null)
  const callback=useRef(onToken)
  callback.current=onToken
  const [failed,setFailed]=useState(false)
  useEffect(()=>{
    const element=box.current
    if(!element) return
    const show=()=>{
      const id=window.google?.accounts?.id
      if(!id) {setFailed(true); return}
      id.initialize({client_id:clientId,callback:result=>callback.current(result.credential)})
      id.renderButton(element,{type:"standard",theme:"outline",size:"large",shape:"rectangular",
        text:"continue_with",locale:"vi",width:Math.min(element.clientWidth,400)})
    }
    if(window.google?.accounts?.id) {show(); return}
    const script=document.createElement("script")
    script.src="https://accounts.google.com/gsi/client?hl=vi"
    script.async=true
    script.onload=show
    script.onerror=()=>setFailed(true)
    document.head.appendChild(script)
    return ()=>{script.onload=null;script.onerror=null;script.remove()}
  },[clientId])
  return failed?<p role="alert">Không tải được nút Google. Hãy kiểm tra kết nối và tải lại trang.</p>:<div className="google" ref={box}/>
}

type Step="login"|"register"|"verify"
export function SignIn({config,onDone}:{config:Access,onDone:(value:Access)=>void}){
  const [step,setStep]=useState<Step>("login")
  const [email,setEmail]=useState("")
  const [error,setError]=useState("")
  const [busy,setBusy]=useState(false)
  const [visible,setVisible]=useState(false)
  const [seconds,setSeconds]=useState(0)
  const [sentAgain,setSentAgain]=useState(false)
  const login=step==="login", verify=step==="verify"
  useEffect(()=>{
    if(seconds<=0) return
    const timer=setTimeout(()=>setSeconds(s=>s-1),1000)
    return ()=>clearTimeout(timer)
  },[seconds])
  function change(next:Step){
    setStep(next);setVisible(false);setError("");setSentAgain(false)
  }
  async function send(action:Step|"google",fields:Record<string,string>){
    if(busy) return
    setError("");setBusy(true);setSentAgain(false)
    try {
      const result=await request("auth/"+action,"POST",fields)
      if(action==="register"){
        setEmail(fields.email)
        change("verify")
        setSentAgain(verify)
        setSeconds(60)
      } else onDone(result)
    }catch(e){
      setError(e instanceof Error?e.message:"Kết nối bị gián đoạn. Vui lòng thử lại.")
    }finally{setBusy(false)}
  }
  function submit(event:FormEvent<HTMLFormElement>){
    event.preventDefault()
    const data=new FormData(event.currentTarget)
    if(login) void send("login",{username:String(data.get("username")).trim(),password:String(data.get("password"))})
    else if(verify) void send("verify",{email,code:String(data.get("code")),password:String(data.get("password"))})
    else void send("register",{email:String(data.get("email")).trim()})
  }
  return <main className="signin">
    <aside className="scene">
      <img className="coast" src={coast} alt=""/>
      <Brand/>
      <div className="slogan">Kiểm chứng thông tin<br/><em>trước khi chia sẻ.</em></div>
    </aside>
    <div className="entry">
      <div className="entry-body">
        {verify && <button className="text-link" disabled={busy} onClick={()=>change("register")}><ArrowLeft/> Đổi email</button>}
        <h1>{login?"Đăng nhập":verify?"Xác minh email":"Tạo tài khoản"}</h1>
        <p>{login?"Đăng nhập để kiểm chứng và xem lại lịch sử của bạn.":verify?
          <>Nhập mã 6 chữ số gửi tới <strong>{email}</strong>. Mã có hiệu lực trong 10 phút.</>:
          config.email_signup?"Dùng email của bạn để tạo tài khoản FactCheck AI.":
          config.google_client_id?"Tiếp tục với Google để tạo tài khoản.":"Liên hệ quản trị viên để được cấp tài khoản."}</p>
        {!verify && config.google_client_id && <div inert={busy}>
          <GoogleButton clientId={config.google_client_id} onToken={credential=>void send("google",{credential})}/>
          {(login||config.email_signup) && <div className="or">hoặc</div>}
        </div>}
        {login || config.email_signup ? <form key={step} className="credentials signin-form" onSubmit={submit}>
          {verify ? <label>Mã xác minh
            <span className="field"><KeyRound/><input autoFocus name="code" required pattern="[0-9]{6}" maxLength={6} placeholder="6 chữ số" inputMode="numeric" autoComplete="one-time-code"/></span>
          </label> : login ? <label>Email hoặc tên đăng nhập
            <span className="field"><UserRound/><input required autoComplete="username" name="username" maxLength={254} placeholder="Nhập email hoặc tên đăng nhập" autoCapitalize="none"/></span>
          </label>:<label>Địa chỉ email
            <span className="field"><Mail/><input autoFocus type="email" name="email" defaultValue={email} autoComplete="email" maxLength={254} placeholder="ban@example.com" required/></span>
          </label>}
          {(login||verify) && <div>
            <label htmlFor="password">{login?"Mật khẩu":"Tạo mật khẩu"}</label>
            <div className="field"><LockKeyhole/><input type={visible?"text":"password"} id="password" name="password" required
              minLength={12} maxLength={128} placeholder={login?"Nhập mật khẩu":"Từ 12 đến 128 ký tự"} autoComplete={login?"current-password":"new-password"}/>
              <button type="button" className="icon" aria-label={visible?"Ẩn mật khẩu":"Hiện mật khẩu"} onClick={()=>setVisible(!visible)}>{visible?<EyeOff/>:<Eye/>}</button>
            </div>
          </div>}
          {verify && <button className="text-link" type="button" disabled={busy||seconds>0}
            onClick={()=>void send("register",{email})}>{seconds>0?"Gửi lại mã sau "+seconds+" giây":"Gửi lại mã"}</button>}
          {sentAgain && <span role="status">Vui lòng kiểm tra lại hộp thư.</span>}
          <button disabled={busy} className="primary">{busy?<><LoaderCircle className="spin"/>Đang xử lý…</>:<>
            {login?"Đăng nhập":verify?"Hoàn tất đăng ký":"Gửi mã xác minh"}<ArrowRight/></>}</button>
        </form>:<p className="info">Đăng ký qua email chưa được bật.</p>}
        {verify && <p className="hint">Nếu chưa nhận được mã, hãy kiểm tra thư rác. Email đã đăng ký sẽ không nhận mã mới.</p>}
        {error && <p role="alert">{error}</p>}
        <div className="switch">{login?"Chưa có tài khoản?":"Đã có tài khoản?"}{" "}
          <button disabled={busy} className="text-link" onClick={()=>change(login?"register":"login")}>{login?"Đăng ký":"Đăng nhập"}</button>
        </div>
      </div>
    </div>
  </main>
}
