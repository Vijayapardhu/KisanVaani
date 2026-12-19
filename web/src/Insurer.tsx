import React,{useEffect,useState} from "react"
import {useTranslation} from "react-i18next"
import {read} from "./Command"

export function Insurer({api,token}:{api:string,token:string}){
 const {t}=useTranslation()
 const [rows,Q]=useState<any[]>([]),[c,C]=useState<any>(),[error,E]=useState(false),[images,I]=useState<string[]>([])
 const base=api+"/insurer/claims"
 const load=()=>read(base,token,"").then(Q).catch(()=>E(true))
 useEffect(()=>{load()},[base,token])
 useEffect(()=>{
  let active=true;const urls:string[]=[];I([])
  c?.photos.forEach(async(p:any)=>{
   try{
    const r=await fetch(base+"/"+c.id+"/photos/"+p.id,{headers:{Authorization:"Bearer "+token}})
    if(!r.ok)throw Error()
    const b=await r.blob()
    if(active){urls.push(URL.createObjectURL(b));I([...urls])}
   }catch{if(active)E(true)}
  })
  return()=>{active=false;urls.forEach(url=>URL.revokeObjectURL(url))}
 },[c,token,base])
 return <div className="trust"><h1>{t("insurer_assessment")}</h1><p>{t("jointDemo")}</p>
 {error&&<p role="alert">{t("unavailable")}</p>}
 <div className="trustGrid"><article>{!rows.length&&t("noCases")}{rows.map(r=><button key={r.id} onClick={()=>read(base,token,"/"+r.id).then(v=>{C(v);E(false)}).catch(()=>E(true))}>{r.id} · {r.crop} · {r.village}</button>)}</article>
 {c&&<article><h2>{c.id} · {c.crop} · {t(c.damage_type)}</h2><p>{c.village} · {c.loss_date} · {c.area_acres} {t("acres")}</p>
 {images.map(url=><img key={url} src={url} alt={c.id}/>)}
 {c.history.map((e:any,i:number)=><p key={i}>{t(e.status)} · {e.at}</p>)}
 <form key={c.id} onSubmit={async e=>{e.preventDefault()
 const body=Object.fromEntries(new FormData(e.currentTarget))
 if(body.decision==="reject"&&!String(body.notes).trim()){E(true);return}
 try{await read(base,token,"/"+c.id+"/assess",body);C(undefined);E(false);load()}catch{E(true)}
 }}>
 <label>{t("lossPct")}<input required name="loss_percent" type="number" step="0.1" min="0" max="100"/></label>
 <select required name="decision" defaultValue=""><option value="" disabled>{t("status")}</option><option value="approve">{t("approved")}</option><option value="reject">{t("rejected")}</option></select>
 <label>{t("vaaNote")}<textarea required name="notes" maxLength={1000}/></label><button>{t("recordDecision")}</button></form></article>}</div></div>
}
