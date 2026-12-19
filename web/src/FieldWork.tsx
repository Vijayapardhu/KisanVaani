import { useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import "./fieldWork.css"

export type Session = {api:string;token:string}
type Task = {
  id:number; claim:string; owner:string|null; village:string; state:string; kind:string;
  reason:string; due:string|null; overdue:boolean; completed:string|null; reviewed:string|null
  observations:string|null; review_note:string|null; photo:boolean; evidence:number[]
}
export async function operation<T>(s:Session, path:string, body?:unknown, signal?:AbortSignal):Promise<T>{
  const response=await fetch(s.api+path,{method:body?"POST":"GET",cache:"no-store",signal,
    headers:{Authorization:"Bearer "+s.token,...(body?{"Content-Type":"application/json"}:{})},
    body:body?JSON.stringify(body):undefined})
  if(!response.ok){
    const detail=await response.json().catch(()=>({}))
    throw Error(typeof detail.detail==="string"?detail.detail:"unavailable")
  }
  return response.json()
}

export function useRows<T>(s:Session,path:string){
  const [rows,setRows]=useState<T[]>()
  const [error,setError]=useState("")
  const [version,bump]=useState(0)
  useEffect(()=>{
    const controller=new AbortController()
    setError("")
    setRows(undefined)
    if(path) operation<T[]>(s,path,undefined,controller.signal).then(result=>{
      if(!controller.signal.aborted)setRows(result)
    }).catch(e=>{if(!controller.signal.aborted)setError(e.message)})
    return ()=>controller.abort()
  },[s.api,s.token,path,version])
  return {rows,error,refresh:()=>bump(n=>n+1)}
}

export function State({rows,error}:{rows:unknown[]|undefined;error:string}){
  const {t}=useTranslation()
  if(error)return <p role="alert">{t(error,{defaultValue:t("unavailable")})}</p>
  if(!rows)return <p role="status">{t("loading")}</p>
  if(!rows.length)return <p className="fwEmpty">{t("opEmpty")}</p>
  return null
}

function VisitPhoto({s,id}:{s:Session;id:number}){
  const [url,setUrl]=useState("")
  const {t}=useTranslation()
  useEffect(()=>{
    let active=true, image=""
    fetch(s.api+"/field-tasks/"+id+"/photo",{headers:{Authorization:"Bearer "+s.token},cache:"no-store"})
      .then(r=>{if(!r.ok) throw Error(); return r.blob()}).then(b=>{
        if(active){image=URL.createObjectURL(b);setUrl(image)}
      }).catch(()=>{if(active)setUrl("error")})
    return ()=>{active=false;if(image)URL.revokeObjectURL(image)}
  },[id,s.api,s.token])
  return url==="error"?<p>{t("unavailable")}</p>:url?<img className="fwImage" src={url} alt={t("opPhoto")}/>:null
}

async function encode(file:File|null){
  if(!file)return null
  if(file.size>3000000)throw Error("invalidPhoto")
  return new Promise<string>((resolve,reject)=>{
    const reader=new FileReader()
    reader.onload=()=>resolve(String(reader.result).split(",")[1])
    reader.onerror=()=>reject(Error("invalidPhoto"))
    reader.readAsDataURL(file)
  })
}

function WorkItem({s,task,vaa,refresh,open}:{s:Session;task:Task;vaa:boolean;refresh:()=>void;open?:(id:string)=>void}){
  const {t}=useTranslation()
  const [note,setNote]=useState("")
  const [file,setFile]=useState<File|null>(null)
  const [error,setError]=useState("")
  const [busy,setBusy]=useState(false)
  const [photo,show]=useState(false)
  const submit=async()=>{
    setBusy(true)
    setError("")
    try{
      const body=vaa?{observations:note,photo:await encode(file)}:{note}
      await operation(s,"/field-tasks/"+task.id+(vaa?"/complete":"/review"),body)
      refresh()
    }catch(e){setError((e as Error).message)}finally{setBusy(false)}
  }
  return <article className="fwItem">
    <div className="fwLine"><strong>{t("op_"+task.kind)} · {task.village}</strong>
      <span className={"fwTag"+(task.overdue?" late":"")}>{task.overdue?t("maoOverdue"):t("op_"+task.state)}</span></div>
    <div className="fwLine">
      {open?<button className="fwLink" onClick={()=>open(task.claim)}>{task.claim} →</button>:<b>{task.claim}</b>}
      <span>{task.owner || t("maoUnassigned")} · {t("maoDue")} {task.due||"—"}</span></div>
    <p>{task.reason}</p>
    {task.observations && <div className="fwResult"><b>{t("opObservations")} · {task.completed?.slice(0,10)}</b><p>{task.observations}</p>
      {task.photo && <button onClick={()=>show(!photo)} aria-expanded={photo}>{t("opPhoto")}</button>}
      {photo && <VisitPhoto s={s} id={task.id}/>}
      {task.review_note && <p><b>{t("op_reviewed")} · {task.reviewed?.slice(0,10)}</b> {task.review_note}</p>}
    </div>}
    {((vaa && task.state==="assigned")||(!vaa && task.state==="visited")) &&
      <form onSubmit={e=>{e.preventDefault();void submit()}}>
        <label>{t(vaa?"opObservations":"opReviewNote")}<textarea required minLength={3} maxLength={vaa?1500:800} value={note} onChange={e=>setNote(e.target.value)}/></label>
        {vaa && <label>{t("opAttach")}<input type="file" accept="image/jpeg,image/png,image/webp" onChange={e=>setFile(e.target.files?.[0]||null)}/></label>}
        <button className="fwPrimary" disabled={busy||note.trim().length<3}>{t(vaa?"opComplete":"opReview")}</button>
        {error && <p role="alert">{t(error,{defaultValue:t("unavailable")})}</p>}
      </form>}
  </article>
}

export function FieldWork({s,vaa=false,open,claim,owner,canSchedule=false}:{s:Session;vaa?:boolean;open?:(id:string)=>void;claim?:string;owner?:number|null;canSchedule?:boolean}){
  const {t}=useTranslation()
  const {rows,error,refresh}=useRows<Task>(s,"/field-tasks"+(claim?"?claim_id="+encodeURIComponent(claim):""))
  const [filter,setFilter]=useState(claim?"":"active")
  const [q,search]=useState("")
  const [kind,setKind]=useState("visit")
  const [reason,setReason]=useState("")
  const [due,setDue]=useState("")
  const [failure,report]=useState("")
  const [busy,setBusy]=useState(false)
  const [limit,more]=useState(20)
  const match=rows?.filter(r=>(!filter || (filter==="active"?r.state!=="reviewed":filter==="late"?r.overdue:r.state===filter)) &&
    [r.claim,r.village,r.owner].join(" ").toLowerCase().includes(q.toLowerCase()))
  const schedule=async()=>{
    setBusy(true);report("")
    try{
      await operation(s,"/mao/claims/"+claim+"/tasks",{kind,due,reason,expected_owner:owner})
      setReason("");setDue("");refresh()
    }catch(e){report((e as Error).message)}finally{setBusy(false)}
  }
  const today=new Date(Date.now()+19800000).toISOString().slice(0,10)
  return <div className="fw">
    <div className="fwLine"><h2>{t("opTasks")}</h2><button onClick={refresh}>{t("refresh")}</button></div>
    {!claim && <>
      <div className="fwCounters">{["requested","assigned","visited","reviewed"].map(k=>
        <button key={k} aria-pressed={filter===k} onClick={()=>setFilter(k)}>{t("op_"+k)} <b>{rows?.filter(r=>r.state===k).length ?? "—"}</b></button>)}</div>
      <div className="fwLine"><input type="search" aria-label={t("opTaskSearch")} placeholder={t("opTaskSearch")} value={q} onChange={e=>search(e.target.value)}/>
        <select aria-label={t("status")} value={filter} onChange={e=>setFilter(e.target.value)}>
          <option value="">{t("mdAll")}</option>{["active","requested","assigned","visited","reviewed","late"].map(k=><option key={k} value={k}>{t("op_"+k)}</option>)}</select></div>
    </>}
    {claim && canSchedule && (owner?<details open={rows?.some(r=>r.state==="requested")}>
      <summary>{t("opSchedule")}</summary>
      <form onSubmit={e=>{e.preventDefault();void schedule()}}>
        <div className="fwLine">
          <label>{t("opType")}<select value={kind} onChange={e=>setKind(e.target.value)}>
            <option value="visit">{t("op_visit")}</option><option value="correction">{t("op_correction")}</option>
          </select></label>
          <label>{t("maoDue")}<input type="date" required min={today} value={due} onChange={e=>setDue(e.target.value)}/></label>
        </div>
        <label>{t("opInstructions")}<textarea required maxLength={800} value={reason} onChange={e=>setReason(e.target.value)}/></label>
        <button className="fwPrimary" disabled={busy||!due||reason.trim().length<3}>{t("opSchedule")}</button>
        {failure && <p role="alert">{t(failure,{defaultValue:t("unavailable")})}</p>}
      </form></details>:<p>{t("opAssignFirst")}</p>)}
    <State rows={match} error={error}/>
    <div className="fwGrid">{match?.slice(0,limit).map(task=><WorkItem key={task.id} s={s} task={task} vaa={vaa} open={open} refresh={refresh}/>)}</div>
    {(match?.length||0)>limit && <button onClick={()=>more(limit+20)}>{t("mdNext")}</button>}
  </div>
}
