import {SortedSelect} from "./SortedSelect"
import {district,mandalName} from "./District"
import { useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { Tractor, Route, CircleAlert, Bell, ChartColumn, ClipboardCheck, Files, LayoutDashboard, MapPinned, Menu, RefreshCw, Users, X, ArrowUpRight } from "lucide-react"
import { IntensityMap } from "./MaoMap"
import "./maoDashboard.css"

export const pages = {  overview: ["mdOverview", LayoutDashboard], map: ["mdMap", MapPinned],
  register: ["mdRegister", Files], queue: ["maoQueue", ClipboardCheck],
  staff: ["opStaff", Users], farmers: ["opFarmers", Tractor], visits: ["opTasks", Route],
  workload: ["maoWorkload", ChartColumn], alerts:["opAlerts",CircleAlert], notifications: ["maoNotifications", Bell],
  reports: ["maoReports", ChartColumn],
} as const
type Tab = keyof typeof pages
type Filters = Record<string, string>
type Route = { tab: Tab; filters: Filters; claim?: string; scroll?: number; internal?: boolean }
export type Item = { id: string; village: string; crop: string; damage: string; loss: string; status: string; owner: string | null; hours: number | null; point: [number, number] | null; source: string }
export type Village = { key: string; village: string; mandal: string; total: number; pending: number; returned: number; geometry: GeoJSON.GeoJsonObject | null }
type Data = {
  stats: Record<string, number>; generated: string; mandals: string[]
  options: { villages: Filters; crops: string[]; damage: string[]; owners: Filters; statuses: string[] }
  villages: Village[]; trend: {day: string; count: number}[]; items: Item[]; pages: number; points: Item[]
}

function initial(): Route {
  const tab = location.hash.split("/")[1] as Tab
  const day = (ago: number) => new Date(Date.now() + 19800000 - ago * 86400000).toISOString().slice(0,10)
  return { tab: Object.hasOwn(pages, tab) ? tab : "overview", filters: {from_date:day(29), to_date:day(0)} }
}

export function useMandalNavigation() {
  const [route, setRoute] = useState<Route>(initial)
  const path = (tab: Tab) => "#mao/" + tab
  useEffect(() => {
    history.replaceState(route, "", path(route.tab))
    function pop() { setRoute(history.state?.filters ? history.state : initial()) }
    window.addEventListener("popstate", pop)
    return () => window.removeEventListener("popstate", pop)
  }, [])
  function go(tab: Tab, patch: Filters = {}, claim?: string, fresh=false) {
    history.replaceState({...route, scroll: window.scrollY}, "", path(route.tab))
    const filters = {...(fresh?{}:route.filters), page: "1", ...patch}
    const next = {tab, filters, claim, internal:true}
    history.pushState(next, "", path(tab))
    setRoute(next)
    window.scrollTo(0,0)
  }
  function update(patch: Filters, reset = false) {
    const next = {...route, scroll:0, filters: reset ? {} : {...route.filters, page:"1", ...patch}}
    history.replaceState(next, "", path(route.tab))
    setRoute(next)
  }
  function finish() {
    const next = {...route, claim:undefined}
    history.replaceState(next, "", path(route.tab))
    setRoute(next)
  }
  return {...route, go, update, finish, back: () => route.internal ? history.back() : go("register")}
}
type Nav = ReturnType<typeof useMandalNavigation>

export function Navigation({nav, unread}: {nav: Nav; unread: number}) {
  const {t} = useTranslation()
  const [expanded, toggle] = useState(false)
  return <aside className={"maRail" + (expanded ? " expanded" : "")}>
    <div><b>MAO</b><span>{t("maoTitle")}</span>
      <button aria-expanded={expanded} aria-label={t("maoPanel")} onClick={() => toggle(!expanded)}>{expanded ? <X/> : <Menu/>}</button>
    </div>
    <nav aria-label={t("maoPanel")}>{(Object.keys(pages) as Tab[]).map(key => {
      const [label, Icon] = pages[key]
      return <button key={key} aria-current={key === nav.tab ? "page" : undefined}
        onClick={() => {toggle(false); nav.go(key)}}><Icon size={18}/>{t(label)}
        {key === "notifications" && unread > 0 && <em>{unread}</em>}</button>
    })}</nav>
  </aside>
}

export function Dashboard({api, token, nav}: {api: string; token: string; nav: Nav}) {
  const {t, i18n} = useTranslation()
  const {filters:f, tab, update, go} = nav
  const [snapshot, setSnapshot] = useState<{key:string; data:Data}>()
  const [failed, fail] = useState(false)
  const [refresh, reload] = useState(0)
  const [expanded, toggle] = useState(false)
  const [search, setSearch] = useState(f.q || "")
  const query = new URLSearchParams(Object.entries(f).filter(([,v]) => v)).toString()
  const key = api + "/mao/" + tab + "?" + query
  const data = snapshot?.key === key ? snapshot.data : undefined
  useEffect(() => { setSearch(f.q || "") }, [f.q])
  useEffect(() => {
    const controller = new AbortController()
    fail(false)
    if (f.from_date && f.to_date && f.from_date > f.to_date) return
    fetch(key, {headers:{Authorization:"Bearer " + token}, signal:controller.signal, cache:"no-store"})
      .then(r => { if (!r.ok) throw Error(); return r.json() })
      .then(data => { if (!controller.signal.aborted) {
        setSnapshot({key, data})
        if (nav.scroll) requestAnimationFrame(() => window.scrollTo(0, nav.scroll!))
      }})
      .catch(() => { if (!controller.signal.aborted) fail(true) })
    return () => controller.abort()
  }, [key, token, refresh])
  const options = snapshot?.data.options
  const select = (name:string, label:string, values:Filters) => <label>{t(label)}
    <SortedSelect value={f[name] || (name==="order" ? "latest" : "")} onChange={e => update(name==="mandal" ? {mandal:e.target.value,village:""} : {[name]:e.target.value})}>
      {name!=="order" && <option value="">{t("mdAll")}</option>}
      {Object.entries(values).map(([id, text]) => <option key={id} value={id}>{text}</option>)}
    </SortedSelect></label>
  const pairs = (arr:string[] = [], translate=false) => Object.fromEntries(arr.map(v => [v, translate ? t(v,{defaultValue:v.replaceAll("_"," ")}) : v]))
  const list = (patch:Filters) => go("register", patch)
  const open = (id:string) => go("queue", {}, id)
  const village = (v:Village) => list({village:v.key, mandal:v.mandal})
  const page = Number(f.page || 1)
  const kpis: [string,string,Filters][] = [
    ["total","maoTotalClaims",{}], ["farmers","mdFarmers",{}],
    ["mao_review","mao_review",{status:"mao_review"}],
    ["returned_to_vaa","returned_to_vaa",{status:"returned_to_vaa"}],
    ["unassigned","maoUnassigned",{owner:"0"}]
  ]
  const actions: [string,string,Filters][] = [
    ["waiting","mdWaiting",{waiting:"true",order:"waiting"}],
    ["conflict","mdConflict",{location:"conflict"}],
    ["unresolved","mdUnresolved",{location:"unresolved"}]
  ]
  return <div className="maDash">
    <div className="maLine"><div><h1>{t(pages[tab][0])}</h1>
      {data && <small>{data.mandals.length===district.length && district.every(m=>data.mandals.includes(m.code)) ? "Kakinada · 21 "+t("adminMandals") : data.mandals.map(mandalName).join(", ") || "—"} · {t("mdUpdated")} {new Date(data.generated).toLocaleString(i18n.language,{timeZone:"Asia/Kolkata"})} IST</small>}
    </div><button onClick={() => reload(refresh+1)}><RefreshCw size={15}/>{t("refresh")}</button></div>
    <button className="maFilterToggle" aria-expanded={expanded} onClick={()=>toggle(!expanded)}>
      {t("mdFilters")} · {Object.entries(f).filter(([k,v])=>v && k!=="page" && k!=="order").length}
      <span>{expanded ? "−" : "+"}</span>
    </button>
    <div className={"maFilters"+(expanded?" expanded":"")}>
      {["from_date","to_date"].map((k,i) => <label key={k}>{t(i ? "maoToDate" : "maoFromDate")}
        <input type="date" value={f[k] || ""} onChange={e => update({[k]:e.target.value})}/></label>)}
      {((snapshot?.data.mandals.length || 0)>1 || f.mandal) && select("mandal","maoMandalLgd",Object.fromEntries((snapshot?.data.mandals || []).map(code=>[code,mandalName(code)])))}
      <label>{t("maoVillage")}
        <SortedSelect value={f.village ? (f.mandal || "")+"|"+f.village : ""} onChange={e=>{
          const [mandal,...parts]=e.target.value.split("|")
          update({mandal:mandal || f.mandal || "",village:parts.join("|")})
        }}>
          <option value="">{t("mdAll")}</option>
          {district.filter(m=>(!f.mandal || f.mandal===m.code) && snapshot?.data.mandals.includes(m.code)).map(m=>
            <optgroup key={m.code} label={m.name}>{m.villages.map(v=>
              <option key={v.code} value={m.code+"|"+v.name.trim().toLowerCase().replace(/\s+/g," ")}>{v.name} · {v.code}</option>)}</optgroup>)}
          {Object.entries(options?.villages || {}).filter(([key])=>!district.find(m=>m.code===f.mandal)?.villages.some(v=>v.name.trim().toLowerCase()===key)).map(([key,name])=>
            <option key={key} value={(f.mandal || "")+"|"+key}>{name}</option>)}
        </SortedSelect>
      </label>
      {select("crop","maoCrop",pairs(options?.crops))}
      {select("damage","mdDamage",pairs(options?.damage))}
      {select("owner","maoAssignedVaa",{"0":t("maoUnassigned"), ...options?.owners})}
      {select("status","status",pairs(options?.statuses,true))}
      {select("location","mdLocation",Object.fromEntries(["mapped","unresolved","missing","invalid","conflict"].map(v => [v,t("md_"+v)])))}
      {select("work","opFollow",{visit:t("op_visit"),correction:t("op_correction"),flagged:t("maoFlags")})}
      {f.farmer && <button onClick={()=>update({farmer:""})}>F{f.farmer} ×</button>}
      {f.waiting && <button onClick={() => update({waiting:""})}>{t("mdWaiting")} ×</button>}
      {tab !== "register" && f.q && <button onClick={() => update({q:""})}>{f.q} ×</button>}
      <button onClick={() => {update({},true);setSearch("")}}>{t("mdReset")}</button>
    </div>
    {f.from_date && f.to_date && f.from_date > f.to_date ? <p role="alert">{t("mdDates")}</p> :
     failed ? <p role="alert">{t("unavailable")}</p> : !data ? <p role="status">{t("loading")}</p> : <>
      {!data.mandals.length && <p role="alert">{t("mdScope")}</p>}
      {tab === "overview" && <div className="maKpis">{kpis.map(([k,label,patch]) =>
        <button key={k} disabled={!data.stats[k]} onClick={() => list(patch)}><span>{t(label)}</span><strong>{data.stats[k]}</strong><ArrowUpRight size={16}/></button>)}</div>}
      {tab !== "register" && <>
        <div className={tab === "overview" ? "maOverview" : ""}>
          <div className="maCard"><div className="maLine"><h2>{t("mdMap")}</h2>
            {tab === "overview" && <button onClick={() => go("map")}>{t("mdExpand")} ↗</button>}</div>
            <div className="maCounts">{data.stats.mapped} {t("md_mapped")} · <button onClick={() => list({location:"unresolved"})}>{data.stats.unresolved} {t("md_unresolved")}</button> · {data.stats.total} {t("maoTotalClaims")}</div>
            <IntensityMap points={data.points} villages={data.villages} full={tab === "map"} open={open} village={village}/>
          </div>
          {tab === "overview" && <div className="maSide">
            <div className="maCard"><h2>{t("mdAttention")}</h2>
              {actions.map(([k,label,patch]) => <button className="maAction" key={k} disabled={!data.stats[k]} onClick={() => list(patch)}>{t(label)}<b>{data.stats[k]}</b></button>)}
            </div>
            <div className="maCard"><h2>{t("mdTrend")}</h2>
              <div className="maTrend">{data.trend.map(d => <div key={d.day} title={d.day}>
                <b>{d.count}</b><i style={{height:Math.max(2,72*d.count/Math.max(1,...data.trend.map(v=>v.count)))}}/>
                <small>{d.day.slice(8)}</small></div>)}</div>
              <small>{data.trend[0].day} – {data.trend[6].day}</small>
            </div>
          </div>}
        </div>
        <div className="maCard"><div className="maLine"><h2>{t("mdVillages")}</h2>
          <button onClick={() => list({})}>{t("mdRegister")} →</button></div>
          <div className="maTable"><table><thead><tr>{["maoVillage","maoMandalLgd","maoTotalClaims","mao_review","returned_to_vaa"].map(k=><th key={k}>{t(k)}</th>)}</tr></thead>
          <tbody>{data.villages.map(v => <tr key={v.mandal+"-"+v.key}><td><button onClick={() => village(v)}>{v.village} →</button></td><td>{mandalName(v.mandal)}</td><td>{v.total}</td><td>{v.pending}</td><td>{v.returned}</td></tr>)}</tbody></table></div>
          {!data.villages.length && <p>{t("mdEmpty")}</p>}
        </div>
      </>}
      {tab === "register" && <div className="maCard">
        <div className="maLine"><h2>{t("maoTotalClaims")} · {data.stats.total}</h2>
          <form onSubmit={e=>{e.preventDefault();update({q:search.trim()})}}>
            <input type="search" aria-label={t("mdSearch")} placeholder={t("mdSearch")} maxLength={100} value={search} onChange={e=>setSearch(e.target.value)}/>
            <button>{t("mdFind")}</button>
          </form>
          {select("order","mdSort",{latest:t("mdLatest"),oldest:t("mdOldest"),waiting:t("mdLongest")})}
        </div>
        <div className="maTable"><table><thead><tr>{["mdClaim","lossDate","maoVillage","maoCrop","status","maoAssignedVaa","mdLocation","mdAge"].map(k=><th key={k}>{t(k)}</th>)}</tr></thead>
        <tbody>{data.items.map(r => <tr key={r.id}><td><button onClick={() => open(r.id)}>{r.id}</button></td><td>{r.loss}</td><td>{r.village}</td>
          <td>{r.crop}<br/><small>{r.damage}</small></td><td>{t(r.status,{defaultValue:r.status})}</td><td>{r.owner || "—"}</td><td>{t("md_"+r.source)}</td><td>{r.hours ?? "—"}</td></tr>)}</tbody></table></div>
        {!data.items.length && <p>{t("mdEmpty")}</p>}
        {data.pages>1 && <div className="maLine"><button disabled={page===1} onClick={()=>update({page:String(page-1)})}>← {t("mdPrev")}</button>{page} / {data.pages}
          <button disabled={page>=data.pages} onClick={()=>update({page:String(page+1)})}>{t("mdNext")} →</button></div>}
      </div>}
    </>}
  </div>
}
