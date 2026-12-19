import React,{useState,useEffect} from "react"
import {useTranslation} from "react-i18next"
import {MapContainer,TileLayer,Circle,CircleMarker,Tooltip} from "react-leaflet"
import "leaflet/dist/leaflet.css"
import "./trust.css"

export async function read(api:string,token:string,path:string,body?:object){
 const r=await fetch(api+path,{headers:{Authorization:"Bearer "+token,"Content-Type":"application/json"},method:body?"POST":"GET",body:body?JSON.stringify(body):undefined})
 if(!r.ok)throw Error("unavailable")
 return r.json()
}
export function Command({api,token}:{api:string,token:string}){
 const {t}=useTranslation()
 const [data,D]=useState<any[]>(),[error,E]=useState(false),[rev,R]=useState(0)
 useEffect(()=>{let live=true
 const load=()=>Promise.all(["summary","map","clusters","sla"].map(x=>read(api,token,"/command/"+x))).then(x=>{if(live){D(x);E(false)}}).catch(()=>live&&E(true))
 load();const timer=setInterval(load,60000);return()=>{live=false;clearInterval(timer)}
 },[api,token,rev])
 if(!data)return <p>{t(error?"unavailable":"loading")}</p>
 const [s,points,groups,late]=data
 const center=points[0]||groups[0]?.centroid
 return <div className="trust"><h1>{t("commandTitle")}</h1>
 {error&&<p role="alert">{t("unavailable")}</p>}
 <div className="metrics">{Object.entries({...s.by_status,overdue:s.overdue,escalated:s.escalated}).map(([k,v])=><article key={k}>{t(k)}<b>{String(v)}</b></article>)}</div>
 <div className="trustGrid"><article>
 {center&&<MapContainer style={{height:370}} center={[center.lat,center.lon]} zoom={10}>
 <TileLayer url="https://tile.openstreetmap.org/{z}/{x}/{y}.png" attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'/>
 {points.map((p:any)=><CircleMarker key={p.village+p.lon} center={[p.lat,p.lon]} radius={5+Math.sqrt(p.count)*3} pathOptions={{color:"#006657",fillOpacity:.55}}><Tooltip>{p.village} · {p.count} {p.source==="demo"&&t("demoData")}</Tooltip></CircleMarker>)}
 {groups.map((g:any)=><Circle key={g.id} center={[g.centroid.lat,g.centroid.lon]} radius={Math.max(100,g.radius*1000)} pathOptions={{color:"#be4817",dashArray:"6 4"}}/>)}
 </MapContainer>}
 {groups.map((g:any)=><section key={g.id}><h2>{t(g.damage_type)} · {g.count}</h2><p>{g.villages.join(", ")} · {t("weatherMatch")} {Math.round(g.weather_share*100)}%</p><p>{t("areaSignal")}</p>
 <button disabled={g.alerted} onClick={()=>read(api,token,"/command/alerts",{cluster_id:g.id}).then(()=>R(rev+1)).catch(()=>E(true))}>{t(g.alerted?"alertDone":"newAlert")}</button></section>)}
 </article><article><h2>{t("ageingTitle")}</h2>
 {s.ageing.map((n:number,i:number)=><div key={i}>{["0–24","24–48","48+"][i]} · {n}<svg width="100%" height="16"><rect width={100*n/Math.max(1,...s.ageing)+"%"} height="10" fill={["#197364","#cf8417","#b03920"][i]}/></svg></div>)}
 <h2>{t("stageMedian")}</h2>{Object.entries(s.median_hours).map(([k,v])=><p key={k}>{t(k)} · {String(v)}</p>)}
 <h2>{t("breaches")}</h2>{late.map((b:any)=><p key={b.id}>{b.id} · {t(b.stage)} · {b.hours_in_stage}/{b.limit_hours} · {t("escalatedLevel")} {b.escalated_level}</p>)}
 </article></div></div>
}
