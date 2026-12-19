import { useState } from "react"
import { useTranslation } from "react-i18next"
import { operation, State, useRows, type Session } from "./FieldWork"

type Officer={id:number;name:string;username:string;villages?:string[];open?:number;tasks?:number;scope_codes?:string[]}
type Farmer={id:number;name:string|null;villages:string[];latest:string;open:number;total:number}
type Case={id:string;village:string;crop:string;loss_date:string;status:string}
type Alert={id:string;key:string;village:string;mandal:string;kind:string;since:string;read:boolean;escalated:boolean}
type Note={id:number;message:string;kind:string;read:boolean}

export function Staff({s,register}:{s:Session;register:(id:number)=>void}){
  const {t}=useTranslation()
  const {rows,error,refresh}=useRows<Officer>(s,"/mao/vaas")
  const legacy=rows?.some(r=>!Array.isArray(r.villages))
  const gaps=useRows<{village:string;mandal:string}>(s,rows && !legacy ? "/mao/coverage" : "")
  const [q,search]=useState("")
  const [message,write]=useState("")
  const [status,setStatus]=useState("")
  const [busy,setBusy]=useState(false)
  const match=rows?.filter(r=>[r.name,r.username,...(r.villages??[])].join(" ").toLowerCase().includes(q.toLowerCase()))
  async function submit(){
    setBusy(true)
    try{await operation(s,"/mao/coverage",{note:message});write("");setStatus("opSent")}
    catch{setStatus("unavailable")}finally{setBusy(false)}
  }
  return <div className="fw">
    <div className="fwLine"><h1>{t("opStaff")}</h1><button onClick={()=>{refresh();gaps.refresh()}}>{t("refresh")}</button></div>
    <div className="fwLine"><input type="search" placeholder={t("opStaffSearch")} aria-label={t("opStaffSearch")} value={q} onChange={e=>search(e.target.value)}/>
      {!legacy && <button onClick={()=>register(0)}>{t("maoUnassigned")} →</button>}</div>
    {legacy && <p role="status">{t("opLegacyStaff")}</p>}
    <State rows={match} error={error}/>
    <div className="fwGrid">{match?.map(v=><article className="fwItem" key={v.id}>
      <div className="fwLine"><strong>{v.name}</strong><span className="fwTag">LGD {v.scope_codes?.join(", ")||"—"}</span></div>
      <small>@{v.username}</small><p>{v.villages ? v.villages.join(", ")||t("noVillageAssigned") : "—"}</p>
      <div className="fwLine"><span>{t("opOpen")} <b>{v.open??"—"}</b> · {t("opTasks")} <b>{v.tasks??"—"}</b></span>
        <button onClick={()=>register(v.id)}>{t("mdRegister")} →</button></div>
    </article>)}</div>
    {!legacy && <div className="fwItem"><h2>{t("opGaps")}</h2>
      <p>{gaps.error?t("unavailable"):gaps.rows?.map(g=>g.village+" · "+g.mandal).join(", ")|| (gaps.rows?t("opEmpty"):t("loading"))}</p>
      <details><summary>{t("opCoverage")}</summary><form onSubmit={e=>{e.preventDefault();void submit()}}>
        <label>{t("opInstructions")}<textarea required maxLength={800} value={message} onChange={e=>write(e.target.value)}/></label>
        <button className="fwPrimary" disabled={busy||message.trim().length<3}>{t("opSend")}</button>
        {status && <p role="status">{t(status)}</p>}
      </form></details>
    </div>}
  </div>
}

export function Farmers({s,open}:{s:Session;open:(id:string)=>void}){
  const {t}=useTranslation()
  const {rows,error,refresh}=useRows<Farmer>(s,"/mao/farmers")
  const [q,search]=useState("")
  const [filter,setFilter]=useState("all")
  const [limit,more]=useState(30)
  const [selected,pick]=useState<Farmer>()
  const history=useRows<Case>(s,selected?"/mao/farmers/"+selected.id:"")
  const choices:Record<string,(r:Farmer)=>boolean>={all:()=>true,open:r=>r.open>0,repeat:r=>r.total>1,missing:r=>!r.name}
  const match=rows?.filter(r=>choices[filter](r)&&["F"+r.id,r.name,...r.villages].join(" ").toLowerCase().includes(q.toLowerCase()))
  return <div className="fw">
    <div className="fwLine"><h1>{t("opFarmers")}</h1><button onClick={()=>{pick(undefined);refresh()}}>{t("refresh")}</button></div>
    <div className="fwCounters">{Object.entries(choices).map(([k,test])=>
      <button key={k} aria-pressed={filter===k} onClick={()=>{setFilter(k);pick(undefined)}}>{t("opFarmer_"+k)} <b>{rows?.filter(test).length??"—"}</b></button>)}</div>
    <input type="search" aria-label={t("opFarmerSearch")} placeholder={t("opFarmerSearch")} value={q} onChange={e=>{search(e.target.value);pick(undefined)}}/>
    {selected && <div className="fwItem">
      <div className="fwLine"><h2>F{selected.id} · {selected.name||t("opFarmer_missing")}</h2>
        <button onClick={()=>pick(undefined)}>{t("mdClose")}</button></div>
      <p>{t("opHistory")}</p><State rows={history.rows} error={history.error}/>
      {history.rows?.map(c=><button className="fwCase" key={c.id} onClick={()=>open(c.id)}>
        <b>{c.id}</b> {c.village} · {c.crop} · {c.loss_date} · {t(c.status,{defaultValue:c.status})} →</button>)}
    </div>}
    <State rows={match} error={error}/>
    <div className="maTable"><table><thead><tr>{["maoFarmer","maoVillage","maoTotalClaims","opOpen","lossDate"].map(k=><th key={k}>{t(k)}</th>)}</tr></thead>
    <tbody>{match?.slice(0,limit).map(r=><tr key={r.id}><td><button className="fwLink" onClick={()=>{pick(r);window.scrollTo(0,0)}}>F{r.id} · {r.name||t("opFarmer_missing")} →</button></td>
      <td>{r.villages.join(", ")}</td><td>{r.total}</td><td>{r.open}</td><td>{r.latest}</td></tr>)}</tbody></table></div>
    {(match?.length||0)>limit && <button onClick={()=>more(limit+30)}>{t("mdNext")}</button>}
  </div>
}

export function Alerts({s,open,admin=false}:{s:Session;open?:(id:string)=>void;admin?:boolean}){
  const {t}=useTranslation()
  const {rows,error,refresh}=useRows<Alert>(s,"/operations/alerts")
  const inbox=useRows<Note>(s,admin?"/notifications?unread_only=true":"")
  const [filter,choose]=useState("unread")
  const [failure,report]=useState(false)
  const [limit,more]=useState(25)
  const match=rows?.filter(r=>filter==="all"|| (filter==="unread"?!r.read:r.escalated))
  async function ack(key:string,id?:number){
    try{
      report(false)
      if(id){await operation(s,"/notifications/"+id+"/read",{});inbox.refresh()}
      else {await operation(s,"/operations/alerts/ack",{note:key});refresh()}
    }catch{report(true)}
  }
  return <div className="fw">
    <div className="fwLine"><h2>{t(admin?"opEscalated":"opAlerts")}</h2><button onClick={()=>{refresh();inbox.refresh()}}>{t("refresh")}</button></div>
    {admin && inbox.rows?.filter(r=>r.kind==="coverage_request").map(n=><article key={n.id} className="fwItem"><b>{t("opCoverage")}</b><p>{n.message}</p><button onClick={()=>ack("",n.id)}>{t("opAck")}</button></article>)}
    <div className="fwCounters">{["unread","escalated","all"].map(k=><button key={k} aria-pressed={filter===k} onClick={()=>choose(k)}>{t("opAlert_"+k)} <b>{rows?.filter(r=>k==="all"||(k==="unread"?!r.read:r.escalated)).length??"—"}</b></button>)}</div>
    {failure && <p role="alert">{t("unavailable")}</p>}
    <State rows={match} error={error||inbox.error}/>
    {match?.slice(0,limit).map(a=><article key={a.key} className="fwItem">
      <div className="fwLine"><strong>{t("opAlert_"+a.kind)}</strong>
        {a.escalated && <span className="fwTag late">{t("opEscalated")}</span>}</div>
      <div className="fwLine">{open?<button className="fwLink" onClick={()=>open(a.id)}>{a.id} →</button>:a.id}
        <span>{a.village} · LGD {a.mandal} · {a.since.slice(0,10)}</span>
        {!a.read && <button onClick={()=>ack(a.key)}>{t("opAck")}</button>}</div>
    </article>)}
    {(match?.length||0)>limit && <button onClick={()=>more(limit+25)}>{t("mdNext")}</button>}
  </div>
}
