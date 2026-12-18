import React,{useEffect,useState} from "react"
import {useTranslation} from "react-i18next"
import {Report,type Check} from "./Report"

export type Session = {api:string,token:string}
type Row = {id:string,status:string,crop:string,village:string,damage_type:string,deadline:string,overdue:boolean,outcome:string|null,loss_date:string}
type Detail = Row & {area_acres:number,survey_no:string,transcript:string|null,history:{timestamp:string,status:string}[],actions:string[],verification:Check|null}
type Access = Session & {id:string,officer?:boolean,refresh?:()=>void,revision?:number}
const statuses=["submitted","under_review","verified","approved","rejected","settled"]

export async function request(url:string,token:string,status?:string) {
  const response=await fetch(url,{method:status?"POST":"GET",
    headers:{Authorization:"Bearer "+token,...(status?{"Content-Type":"application/json"}:{})},
    body:status?JSON.stringify({status}):undefined})
  if(!response.ok) throw new Error(response.status===401?"expired":response.status===409?"conflict":"unavailable")
  return response
}

export function reason(error:unknown) {
  return error instanceof Error && ["expired","conflict"].includes(error.message)?error.message:"unavailable"
}

function Photo({url,token,index}:{url:string,token:string,index:number}) {
  const {t}=useTranslation()
  const [src,setSrc]=useState("")
  const [error,setError]=useState("")
  useEffect(()=>{
    let active=true, link=""
    request(url,token).then(r=>r.blob()).then(blob=>{
      if(active) {link=URL.createObjectURL(blob);setSrc(link)}
    }).catch(e=>setError(reason(e)))
    return ()=>{active=false;if(link) URL.revokeObjectURL(link)}
  },[url,token])
  return error?<span role="alert">{t(error)}</span>:src?
    <a href={src} target="_blank" rel="noreferrer"><img src={src} alt={t("imageNumber",{index})}/></a>:null
}

function Deadline({claim}:{claim:Detail}) {
  const {t}=useTranslation()
  const [now,setNow]=useState(Date.now())
  useEffect(()=>{
    const timer=setInterval(()=>setNow(Date.now()),1000)
    return ()=>clearInterval(timer)
  },[])
  if(claim.outcome) return null
  const left=Math.max(0,Math.ceil((Date.parse(claim.deadline)-now)/1000))
  const clock=[Math.floor(left/3600),Math.floor(left/60)%60,left%60].map(n=>String(n).padStart(2,"0")).join(":")
  return <div className={left<=86400?"urgent":"deadline"}>
    <strong>{left?t("remaining",{clock}):t("overdue")}</strong>
    <div>{t("dueAt")} {claim.deadline.slice(0,10)} · 00:00 IST</div>
    {left>0 && left<=86400 && <p>{t(left<=21600?"finalReminder":"reminder")}</p>}
  </div>
}

export function Track({api,token,id,officer,refresh,revision}:Access){
  const {t,i18n}=useTranslation()
  const [claim,setClaim]=useState<Detail>()
  const [error,setError]=useState("")
  const [busy,setBusy]=useState(false)
  const [reload,setReload]=useState(0)
  const [next,setNext]=useState("")
  const url=api+"/claims/"+id
  useEffect(()=>{
    let active=true
    async function read(){
      try {
        const data:Detail=await (await request(url,token)).json()
        if(active){setClaim(data);setError("")}
      } catch(e){if(active)setError(reason(e))}
    }
    void read()
    const interval=setInterval(read,30000)
    return ()=>{active=false;clearInterval(interval)}
  },[url,token,reload,revision])
  async function update(){
    setBusy(true)
    try{
      const fresh:Detail=await (await request(url+"/status",token,next)).json()
      setClaim(fresh);setError("");setNext("");refresh?.()
    }catch(e){setError(reason(e))}
    finally{setBusy(false)}
  }
  return <div className="tracking">
    {error && <p role="alert">{t(error)}</p>}
    {claim && <>
      <div className="line"><span className="badge">{t(claim.status)}</span>
        <button className="plain" onClick={()=>setReload(n=>n+1)}>{t("refresh")}</button></div>
      <h3>{claim.crop} · {t(claim.damage_type)}</h3>
      <p>{claim.village} · {claim.area_acres} {t("acres")} · {t("survey")} {claim.survey_no}</p>
      <p>{t("lossDate")} · {claim.loss_date}</p>
      <Deadline claim={claim}/>
      <h3>{t("history")}</h3>
      <ol className="timeline">{claim.history.map(event=>
        <li key={event.status}><b>{t(event.status)}</b>
          <time dateTime={event.timestamp}>{new Date(event.timestamp).toLocaleString(i18n.language+"-IN",{timeZone:"Asia/Kolkata",dateStyle:"medium",timeStyle:"short"})} IST</time>
        </li>)}</ol>
      {officer && <>
        <h3>{t("transcript")}</h3>
        <blockquote>{claim.transcript||t("noTranscript")}</blockquote>
        {claim.verification ? <>
          <div className="gallery">{claim.verification.photos.map((photo,i)=>
            <Photo key={photo.id} index={i+1} token={token} url={url+"/photos/"+photo.id}/>)}</div>
          <Report result={claim.verification}/>
        </>:<p>{t("needsEvidence")}</p>}
        {claim.actions.length>0 && <div className="decision">
          <label>{t("nextStatus")}<select value={next} disabled={busy} onChange={e=>setNext(e.target.value)}>
            <option value="">{t("chooseStatus")}</option>
            {claim.actions.map(s=><option key={s} value={s}>{t(s)}</option>)}
          </select></label>
          <button disabled={busy||!claim.actions.includes(next)} onClick={update}>{t("update")}</button>
        </div>}
      </>}
    </>}
  </div>
}

export function Queue({api,token}:Session){
  const {t}=useTranslation()
  const [rows,setRows]=useState<Row[]>([])
  const [status,setStatus]=useState(""),[query,setQuery]=useState(""),[filter,setFilter]=useState("")
  const [selected,setSelected]=useState("")
  const [error,setError]=useState("")
  const [reload,setReload]=useState(0)
  function refresh(){setReload(n=>n+1)}
  useEffect(()=>{
    let active=true
    async function load(){
      try{
        const data:Row[]=await (await request(api+"/officer/claims",token)).json()
        if(active){setRows(data);setError("")}
      }catch(e){if(active)setError(reason(e))}
    }
    void load()
    const timer=setInterval(load,30000)
    return ()=>{active=false;clearInterval(timer)}
  },[api,token,reload])
  const visible=rows.filter(row=>(!status||status===row.status)&&
    (!filter||(filter==="overdue"?row.overdue:filter===(row.outcome||"pending")))&&
    [row.id,row.crop,row.village,t(row.damage_type)].join(" ").toLowerCase().includes(query.trim().toLowerCase()))
  return <>
    <div className="filters">
      <label>{t("search")}<input type="search" value={query} onChange={e=>setQuery(e.target.value)}/></label>
      <label>{t("status")}<select value={status} onChange={e=>setStatus(e.target.value)}>
        <option value="">{t("all")}</option>
        {statuses.map(s=><option key={s} value={s}>{t(s)}</option>)}</select></label>
      <label>{t("evidence")}<select value={filter} onChange={e=>setFilter(e.target.value)}>
        <option value="">{t("all")}</option>
        {["pass","flag","pending","overdue"].map(s=><option key={s} value={s}>{t(s)}</option>)}</select></label>
    </div>
    <div className="line"><b>{t("shown")} {visible.length} / {rows.length}</b><button className="plain" onClick={refresh}>{t("refresh")}</button></div>
    {error && <p role="alert">{t(error)}</p>}
    <div className="workspace">
      <div className="queue">{visible.map(row=>
        <button key={row.id} aria-pressed={selected===row.id} onClick={()=>setSelected(row.id)}>
          <b>{row.id}</b> · {t(row.status)}
          <div>{row.crop} · {row.village} · {t(row.damage_type)}</div>
          <small className={row.overdue||row.outcome==="flag"?"warning":""}>{t(row.overdue?"overdue":row.outcome||"pending")}</small>
        </button>)}</div>
      <div>{selected?<><h2>{selected}</h2><Track key={selected} api={api} token={token} id={selected} officer refresh={refresh} revision={reload}/></>:<p>{t("choose")}</p>}</div>
    </div>
  </>
}
