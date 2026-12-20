import {SortedSelect} from "./SortedSelect"
import {district} from "./District"
import {Satellite} from "./Satellite"
import React, { useCallback, useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import "./mao.css"
import { Dashboard, pages, useMandalNavigation } from "./MaoDashboard"
import { FieldWork } from "./FieldWork"
import { Alerts, Farmers, Staff } from "./MaoPeople"
import { ClaimLocation } from "./MaoMap"

type Session = { api: string; token: string }
type Row = {
  id: string
  status: string
  crop: string
  village: string
  damage_type: string
  loss_date: string
  deadline_at: string | null
  overdue: boolean
  flag_count: number
  parcel_source:string
  parcel_result: string | null
  low_risk: boolean
  assigned_vaa_id: number | null
}
type Flag = { type: string; value: string }
type Photo = {
  id: number
  latitude: number
  longitude: number
  taken_at: string | null
  accuracy_m: number | null
  source: string
  label: string
  confidence: number
}
type Event = {
  id: number
  user_id: number
  from_status: string | null
  to_status: string
  reason: string | null
  note: string | null
  created_at: string | null
}
type Detail = Row & {
  satellite?:{result:string,before?:string,after?:string}
  chain:{ok:boolean,events:number,legacy:number}
  farmer: { id: number; username: string | null; phone: string }
  area_acres: number
  village_lgd: string | null
  mandal_lgd: string | null
  district_lgd: string | null
  survey_no: string
  transcript: string | null
  reported_at: string | null
  pin?: { latitude: number; longitude: number } | null
  photos: Photo[]
  flags: Flag[]
  parcel: { result: string; parcel_id: string | null; accuracy_m: number | null; source: string }
  timeline: Event[]
  can_decide: boolean
  verification: { outcome?: string; reasons?: string[] } | null
}
type Workload = {
  escalated:string[]
  by_vaa: {
    vaa_id: number | null
    vaa_name: string
    pending: number
    returned: number
    total_forwarded: number
    avg_turnaround_hours: number | null
  }[]
  nearing_deadline: {
    id: string
    status: string
    deadline_at: string
    hours_remaining: number
    overdue: boolean
  }[]
  totals: Record<string, number>
}
type Note = {
  id: number
  claim_id: string | null
  kind: string
  message: string
  created_at: string | null
  read: boolean
}
type Report = {
  median_hours:number|null; p90_hours:number|null; decided:number; undecided:number
  repeat_returns:number; unresolved:number; weeks:number[]; week_end:string
  by_vaa:Record<string,number>; owners:Record<string,string>
  generated_at: string
  total: number
  total_area_acres: number
  by_status: Record<string, number>
  by_crop: Record<string, number>
  by_damage_type: Record<string, number>
  by_village: Record<string, number>
}
type Vaa = {
  id: number
  username: string
  name: string
  open:number
  tasks:number
  scope_codes: string[]
}

async function call(url: string, token: string, init?: RequestInit) {
  const res = await fetch(url, {
    ...init,
    headers: {
      Authorization: "Bearer " + token,
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
    },
  })
  if (!res.ok) {
    let detail = String(res.status)
    try {
      const data = await res.json()
      if (data && data.detail) detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail)
    } catch {
      /* ignore */
    }
    throw new Error(detail)
  }
  return res.json()
}

function PhotoView({ api, token, claim, id }: { api: string; token: string; claim: string; id: number }) {
  const [src, setSrc] = useState("")
  const [error, setError] = useState("")
  useEffect(() => {
    let active = true
    let link = ""
    fetch(`${api}/claims/${claim}/photos/${id}`, { headers: { Authorization: "Bearer " + token } })
      .then((r) => (r.ok ? r.blob() : Promise.reject(new Error("unavailable"))))
      .then((blob) => {
        if (active) {
          link = URL.createObjectURL(blob)
          setSrc(link)
        }
      })
      .catch(() => active && setError("unavailable"))
    return () => {
      active = false
      if (link) URL.revokeObjectURL(link)
    }
  }, [api, token, claim, id])
  if (error) return <span role="alert">{error}</span>
  return src ? <img src={src} alt={"photo " + id} /> : <span>…</span>
}

function Photos({ claim, api, token }: { claim: Detail; api: string; token: string }) {
  const { t } = useTranslation()
  return (
    <div className="maoPhotos">
      {claim.photos.length === 0 && <p>{t("maoNoPhotos")}</p>}
      {claim.photos.map((p) => (
        <figure key={p.id}>
          <PhotoView api={api} token={token} claim={claim.id} id={p.id} />
          <figcaption>
            <span>{p.taken_at || "—"}</span>
            <span>
              {p.latitude.toFixed(5)}, {p.longitude.toFixed(5)}
              {p.accuracy_m != null ? ` ±${Math.round(p.accuracy_m)} m` : ""}
            </span>
            <span>
              {p.label} ({(p.confidence * 100).toFixed(0)}%) · {p.source}
            </span>

          </figcaption>
        </figure>
      ))}
    </div>
  )
}

export function Mao(props: Session) {
  const { t } = useTranslation()
  const navigation = useMandalNavigation()
  const { tab, go, claim } = navigation
  const [rows, setRows] = useState<Row[]>([])
  const [counters, setCounters] = useState<Record<string, number>>({})
  const [q, setQ] = useState("")
  const [queueOptions,setQueueOptions]=useState<{mandals:string[];options:{crops:string[];villages:Record<string,string>}}>()
  useEffect(()=>{
    let live=true
    call(props.api+"/mao/overview",props.token).then(data=>{if(live)setQueueOptions(data)}).catch(()=>{if(live)setQueueOptions(undefined)})
    return ()=>{live=false}
  },[props.api,props.token])
  const [village, setVillage] = useState("")
  const [crop, setCrop] = useState("")
  const [parcel, setParcel] = useState("")
  const [onlyOverdue, setOnlyOverdue] = useState(false)
  const [error, setError] = useState("")
  const [selected, setSelected] = useState<Detail | null>(null)
  const [detailError, setDetailError] = useState("")
  const [reason, setReason] = useState("")
  const [note, setNote] = useState("")
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState("")
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
  const [workload, setWorkload] = useState<Workload | null>(null)
  const [workloadError, setWorkloadError] = useState("")
  const [notes, setNotes] = useState<Note[]>([])
  const [notesError, setNotesError] = useState("")
  const [report, setReport] = useState<Report | null>(null)
  const [reportError, setReportError] = useState("")
  const fromDate=navigation.filters.from_date||""
  const toDate=navigation.filters.to_date||""
  const reportQuery=new URLSearchParams(Object.entries(navigation.filters).filter(([k,v])=>v && k!=="page" && k!=="order")).toString()
  const reportVersion=React.useRef(0)
  const reportLabels:Record<string,string>={owner:"maoAssignedVaa",village:"maoVillage",status:"status",mandal:"maoMandalLgd",crop:"maoCrop",location:"mdLocation",damage:"mdDamage",waiting:"mdWaiting",work:"opFollow",q:"mdSearch",farmer:"maoFarmer"}
  const [vaas, setVaas] = useState<Vaa[]>([])
  const [reassignTo, setReassignTo] = useState("")
  const [reassignReason, setReassignReason] = useState("")
  const [reassignMessage, setReassignMessage] = useState("")

  const loadQueue = useCallback(async () => {
    const params = new URLSearchParams()
    if (q) params.set("q", q)
    if (village) params.set("village", village)
    if (crop) params.set("crop", crop)
    if (parcel) params.set("parcel", parcel)
    if (onlyOverdue) params.set("overdue", "true")
    try {
      const [list, counts] = await Promise.all([
        call(props.api + "/mao/claims?" + params.toString(), props.token),
        call(props.api + "/mao/counters", props.token),
      ])
      setSelectedIds(new Set())
      setRows(list)
      setCounters(counts.by_status || {})
      setError("")
    } catch (e) {
      setError(e instanceof Error ? e.message : "unavailable")
    }
  }, [props.api, props.token, q, village, crop, parcel, onlyOverdue])

  const loadNotifications = useCallback(async () => {
    try {
      setNotes(await call(props.api + "/notifications", props.token))
      setNotesError("")
    } catch (e) {
      setNotesError(e instanceof Error ? e.message : "unavailable")
    }
  }, [props.api, props.token])

  const loadWorkload = useCallback(async () => {
    try {
      setWorkload(await call(props.api + "/mao/workload", props.token))
      setWorkloadError("")
    } catch (e) {
      setWorkloadError(e instanceof Error ? e.message : "unavailable")
    }
  }, [props.api, props.token])

  const loadReport = useCallback(async () => {
    const version=++reportVersion.current
    setReport(null)
    setReportError("")
    try {
      const result = await call(props.api + "/mao/reports/summary?" + reportQuery, props.token)
      if(reportVersion.current===version)setReport(result)
    } catch {
      if(reportVersion.current===version)setReportError(t("unavailable"))
    }
  }, [props.api, props.token, reportQuery,t])

  const loadVaas = useCallback(async () => {
    try {
      setVaas(await call(props.api + "/mao/vaas", props.token))
    } catch {
      setVaas([])
    }
  }, [props.api, props.token])

  useEffect(() => {
    if (tab === "queue" && !claim) void loadQueue()
  }, [loadQueue, tab, claim])

  useEffect(() => {
    if (tab === "queue") void loadVaas()
  }, [loadVaas, tab])

  useEffect(() => {
    void loadNotifications()
    const timer = setInterval(() => void loadNotifications(), 30000)
    return () => clearInterval(timer)
  }, [loadNotifications])

  useEffect(() => {
    if (tab === "workload") void loadWorkload()
    if (tab === "notifications") void loadNotifications()
    if (tab === "reports") void loadReport()
  }, [tab, loadWorkload, loadNotifications, loadReport])

  function open(id: string) {
    go("queue", {}, id)
  }

  useEffect(() => {
    setSelected(null)
    setDetailError("")
    if (!claim || tab !== "queue") return
    setMessage("")
    let active = true
    async function read(id: string) {
      try {
        const data = await call(props.api + "/mao/claims/" + id, props.token)
        if (!active) return
        setSelected(data)
        setReason("")
        setNote("")
        setReassignTo("")
        setReassignReason("")
        setReassignMessage("")
        setDetailError("")
      } catch (e) {
        if (active) setDetailError(e instanceof Error ? e.message : "unavailable")
      }
    }
    void read(claim)
    return () => { active = false }
  }, [claim, tab, props.api, props.token])

  async function decide(action: "verify" | "return" | "reject") {
    if (!selected) return
    if (action !== "verify" && !reason.trim()) {
      setMessage(t("maoReasonRequired"))
      return
    }
    if (action === "verify" && (selected.flags.length > 0 || selected.parcel.result !== "inside" || selected.parcel.source !== "official") && !note.trim()) {
      setMessage(t("maoNoteRequired"))
      return
    }
    setBusy(true)
    try {
      await call(props.api + `/claims/${selected.id}/${action}`, props.token, {
        method: "POST",
        body: JSON.stringify({ reason: reason || null, note: note || null }),
      })
      setMessage(t("maoDecisionSaved", { action: t("maoAction_" + action) }))
      setSelected(null)
      navigation.finish()
      await loadNotifications()
    } catch (e) {
      // keep typed reason/note so the officer can retry
      setMessage(e instanceof Error ? e.message : "unavailable")
    } finally {
      setBusy(false)
    }
  }

  async function decideAppeal(action: "verify" | "reject") {
    if (!selected) return
    setBusy(true)
    try {
      await call(props.api + `/claims/${selected.id}/appeal/decide`, props.token, {
        method: "POST",
        body: JSON.stringify({ decision: action, note: note || null }),
      })
      setMessage(t("maoDecisionSaved", { action: t("maoAction_" + action) }))
      setSelected(null)
      navigation.finish()
      await loadNotifications()
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "unavailable")
    } finally {
      setBusy(false)
    }
  }

  function toggleSelect(id: string) {
    setSelectedIds((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  async function bulkVerify() {
    if (selectedIds.size === 0 || !window.confirm(t("opBulk",{count:selectedIds.size}))) return
    setBusy(true)
    setMessage("")
    try {
      const data = await call(props.api + "/mao/claims/bulk-verify", props.token, {
        method: "POST",
        body: JSON.stringify({ claim_ids: Array.from(selectedIds) }),
      })
      const skipped=data.results.filter((r:{ok:boolean})=>!r.ok).map((r:{id:string;error:string})=>r.id+" · "+r.error)
      setMessage([t("maoBulkResult", { count: data.verified.length }),...skipped].join(" / "))
      setSelectedIds(new Set())
      await Promise.all([loadQueue(), loadNotifications()])
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "unavailable")
    } finally {
      setBusy(false)
    }
  }

  async function markRead(id: number) {
    try {
      await call(`${props.api}/notifications/${id}/read`, props.token, { method: "POST" })
      await loadNotifications()
    } catch (e) {
      setNotesError(e instanceof Error ? e.message : "unavailable")
    }
  }

  async function markAllRead() {
    try {
      await call(props.api + "/notifications/read-all", props.token, { method: "POST" })
      await loadNotifications()
    } catch (e) {
      setNotesError(e instanceof Error ? e.message : "unavailable")
    }
  }

  async function downloadReport(format: "csv" | "pdf") {
    try {
      const res = await fetch(`${props.api}/mao/reports/summary.${format}?${reportQuery}`, {
        headers: { Authorization: "Bearer " + props.token },
      })
      if (!res.ok) throw new Error(String(res.status))
      const blob = await res.blob()
      const link = URL.createObjectURL(blob)
      const anchor = document.createElement("a")
      anchor.href = link
      anchor.download = `mao-report.${format}`
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      URL.revokeObjectURL(link)
      setReportError("")
    } catch (e) {
      setReportError(e instanceof Error ? e.message : "unavailable")
    }
  }

  async function reassign() {
    if (!selected) return
    if (!reassignTo) {
      setReassignMessage(t("maoReassignPickVaa"))
      return
    }
    if (!reassignReason.trim()) {
      setReassignMessage(t("maoReassignReasonRequired"))
      return
    }
    setBusy(true)
    setReassignMessage("")
    try {
      await call(props.api + `/claims/${selected.id}/reassign`, props.token, {
        method: "POST",
        body: JSON.stringify({ vaa_id: Number(reassignTo), reason: reassignReason, expected_owner:selected.assigned_vaa_id }),
      })
      setSelected(await call(props.api + "/mao/claims/" + selected.id, props.token))
      setReassignTo("")
      setReassignReason("")
      setReassignMessage(t("maoReassignSaved"))
      await Promise.all([loadVaas(), loadNotifications()])
    } catch (e) {
      setReassignMessage(e instanceof Error ? e.message : "unavailable")
    } finally {
      setBusy(false)
    }
  }

  const unread = notes.filter((n) => !n.read).length
  const lowRiskRows = rows.filter((r) => r.low_risk)
  const assignedVaaName = selected
    ? vaas.find((v) => v.id === selected.assigned_vaa_id)?.name ||
      (selected.assigned_vaa_id ? `#${selected.assigned_vaa_id}` : t("maoUnassigned"))
    : ""

  return (
    <div className="desk">
      <aside>
        <strong>{t("maoTitle")}</strong>
        <nav>
          {(Object.keys(pages) as (keyof typeof pages)[]).map(key => {
            const [label, Icon] = pages[key]
            return <button key={key} aria-current={key === navigation.tab ? "page" : undefined}
              onClick={() => navigation.go(key)}><Icon size={18}/>{t(label)}
              {key === "notifications" && unread > 0 && <em>{unread}</em>}</button>
          })}
        </nav>
      </aside>
      <div className="deskBody portalScroll">
      {tab === "overview" || tab === "map" || tab === "register" ?
        <Dashboard {...props} nav={navigation} /> :
        tab==="staff"? <Staff s={props} register={id=>go("register",{owner:String(id)},undefined,true)} /> :
        tab==="farmers"? <Farmers s={props} open={open}/> :
        tab==="visits"? <FieldWork s={props} open={open}/> :
        tab==="alerts"? <Alerts s={props} open={open}/> :
        <div className="maoPanel">
      <header className="maoHead">
        <h1>{t(tab === "queue" ? "maoQueue" : tab === "reports" ? "maoReports" : tab === "workload" ? "maoWorkload" : "maoNotifications")}</h1>
        {claim && <button className="maBack" onClick={navigation.back}>← {t("mdBack")}</button>}
        {tab === "queue" && !claim &&
        <div className="maoCounters">
          {Object.entries(counters).map(([status, count]) => (
            <span key={status} className={"chip chip-" + status}>
              {t(status, { defaultValue: status.replace(/_/g, " ") })}: <b>{count}</b>
            </span>
          ))}
        </div>}
      </header>

      {tab === "queue" && (
        <div className={claim ? "maDetailOnly" : "maoLayout"}>
          {!claim &&
          <section className="maoQueue">
            <div className="maoFilters">
              <input placeholder={t("maoSearch")} value={q} onChange={(e) => setQ(e.target.value)} />
              <SortedSelect aria-label={t("maoVillage")} value={village} onChange={e=>setVillage(e.target.value)}>
                <option value="">{t("maoVillage")} · {t("mdAll")}</option>
                {Array.from(new Set([...district.filter(m=>queueOptions?.mandals.includes(m.code)).flatMap(m=>m.villages.map(v=>v.name)), ...Object.values(queueOptions?.options.villages || {}), ...rows.map(r=>r.village),village])).filter(Boolean).sort().map(name=><option key={name}>{name}</option>)}
              </SortedSelect>
              <SortedSelect aria-label={t("maoCrop")} value={crop} onChange={e=>setCrop(e.target.value)}>
                <option value="">{t("maoCrop")} · {t("mdAll")}</option>
                {Array.from(new Set([...(queueOptions?.options.crops || []),...rows.map(r=>r.crop),crop])).filter(Boolean).sort().map(name=><option key={name}>{name}</option>)}
              </SortedSelect>
              <SortedSelect value={parcel} onChange={(e) => setParcel(e.target.value)}>
                <option value="">{t("maoAnyParcel")}</option>
                <option value="inside">inside</option>
                <option value="ambiguous">ambiguous</option>
                <option value="outside">outside</option>
                <option value="no_map">no_map</option>
              </SortedSelect>
              <label>
                <input type="checkbox" checked={onlyOverdue} onChange={(e) => setOnlyOverdue(e.target.checked)} /> {t("maoOverdueOnly")}
              </label>
            </div>
            {message && <p role="status" className="maoMessage">{message}</p>}
            {error && <p role="alert">{error}</p>}
            {lowRiskRows.length > 0 && (
              <div className="maoBulkBar">
                <button
                  disabled={busy}
                  onClick={() => setSelectedIds(selectedIds.size === lowRiskRows.length ? new Set() : new Set(lowRiskRows.map((r) => r.id)))}
                >
                  {selectedIds.size === lowRiskRows.length ? t("maoSelectNone") : t("maoSelectLowRisk")}
                </button>
                <button disabled={busy || selectedIds.size === 0} onClick={bulkVerify}>
                  {t("maoBulkVerify", { count: selectedIds.size })}
                </button>
              </div>
            )}
            {rows.length === 0 && <p>{t("maoNoClaims")}</p>}
            <div className="maoRows">
              {rows.map((r) => (
                <div className={"maoRowWrap" + (r.overdue ? " overdue" : "")} key={r.id}>
                  {r.low_risk && (
                    <input
                      type="checkbox"
                      className="maoRowCheck"
                      aria-label={t("maoSelectClaim", { id: r.id })}
                      checked={selectedIds.has(r.id)}
                      onChange={() => toggleSelect(r.id)}
                    />
                  )}
                  <button className={"maoRow" + (r.overdue ? " overdue" : "")} onClick={() => open(r.id)}>
                    <b>{r.id}</b>
                    <span>
                      {r.crop} · {r.damage_type} · {r.village}
                      {r.low_risk && <em className="maoLowRisk">{t("maoLowRisk")}</em>}
                    </span>
                    <span>
                      {t("maoDue")}: {r.deadline_at ? new Date(r.deadline_at).toLocaleString() : "—"} {r.overdue ? "· " + t("maoOverdue") : ""}
                    </span>
                    <span>
                      {t("maoFlags")}: {r.flag_count} · {t("maoParcel")}: {r.parcel_result || "—"} {r.parcel_source!=="official"&&t("demoParcel")}
                    </span>
                  </button>
                </div>
              ))}
            </div>
          </section>}
          <section className="maoDetail">
            {claim && message && <p role="status" className="maoMessage">{message}</p>}
            {detailError && <p role="alert">{detailError}</p>}
            {!selected && !detailError && <p>{t(claim ? "loading" : "maoSelectPrompt")}</p>}
            {selected && (
              <article>
                <h2>
                  <small>{t(!selected.chain.ok?"chainBad":selected.chain.events&&!selected.chain.legacy?"chainOK":"legacyHistory")}</small> {selected.id} <span className={"badge " + selected.status}>{selected.status}</span>
                </h2>
                <dl className="maoMeta">
                  <dt>{t("maoFarmer")}</dt><dd>{selected.farmer.username || selected.farmer.id} ({selected.farmer.phone})</dd>
                  <dt>{t("maoCrop")}</dt><dd>{selected.crop} · {selected.damage_type} · {selected.area_acres} {t("acres")}</dd>
                  <dt>{t("lossDate")}</dt><dd>{selected.loss_date}</dd>
                  <dt>{t("maoVillageSurvey")}</dt><dd>{selected.village} · {selected.survey_no}</dd>
                  <dt>{t("maoMandalLgd")}</dt><dd>{selected.mandal_lgd || "—"}</dd>
                  <dt>{t("maoAssignedVaa")}</dt><dd>{assignedVaaName}</dd>
                  <dt>{t("maoDeadline")}</dt><dd>{selected.deadline_at ? new Date(selected.deadline_at).toLocaleString() : "—"} {selected.overdue && <b> {t("maoOverdue")}</b>}</dd>
                </dl>

                <ClaimLocation photos={selected.photos} pin={selected.pin} />
                <Satellite data={selected.satellite}/>
                <FieldWork key={selected.id+"-"+selected.assigned_vaa_id} s={props} claim={selected.id}
                  owner={selected.assigned_vaa_id} canSchedule={["submitted","under_review","returned","vaa_review","mao_review","returned_to_vaa"].includes(selected.status)}/>
                <h3>{t("maoParcelCheck")}</h3>
                <p>
                  {t("maoResult")}: <b>{selected.parcel.result}</b>
                  {selected.parcel.parcel_id ? ` · ${t("maoParcel")} ${selected.parcel.parcel_id}` : ""}
                  {selected.parcel.accuracy_m != null ? ` · ±${Math.round(selected.parcel.accuracy_m)} m` : ""}
                  {" · "}{t("maoSource")}: {selected.parcel.source} {selected.parcel.source!=="official"&&t("demoParcel")}
                </p>

                <h3>{t("maoAutoFlags")}</h3>
                {selected.flags.length === 0 ? <p>{t("maoNoFlags")}</p> : (
                  <ul className="maoFlags">
                    {selected.flags.map((f, i) => (
                      <li key={i}><b>{t(f.type,{defaultValue:f.type})}</b> · {f.type==="satellite_no_drop"?t("not_consistent"):f.value}</li>
                    ))}
                  </ul>
                )}

                <h3>{t("maoVaaNotes")}</h3>
                <p className="maoNotes">{selected.transcript || "—"}</p>

                <h3>{t("maoPhotosMap")}</h3>
                <Photos claim={selected} api={props.api} token={props.token} />

                <h3>{t("maoTimeline")}</h3>
                <ul className="maoTimeline">
                  {selected.timeline.map((e) => (
                    <li key={e.id}>
                      {e.created_at ? new Date(e.created_at).toLocaleString() : "—"} · user {e.user_id}:{" "}
                      {e.from_status || "—"} → <b>{e.to_status}</b>
                      {e.reason && <> · {t("maoReason")}: {e.reason}</>}
                      {e.note && <> · {t("maoNote")}: {e.note}</>}
                    </li>
                  ))}
                </ul>

                {selected.can_decide ? (
                  <div className="maoDecision">
                    <h3>{t("maoDecision")}</h3>
                    <label>
                      {t("maoReasonLabel")}
                      <textarea value={reason} onChange={(e) => setReason(e.target.value)} rows={2} />
                    </label>
                    <label>
                      {t("maoNoteLabel")}
                      <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2} />
                    </label>
                    {message && <p role="status">{message}</p>}
                    <div className="maoActions">
                      <button disabled={busy} onClick={() => decide("verify")}>{t("maoVerify")}</button>
                      <button disabled={busy} onClick={() => decide("return")}>{t("maoReturn")}</button>
                      <button disabled={busy} className="danger" onClick={() => decide("reject")}>{t("maoReject")}</button>
                      {selected.status === "appeal_review" && (
                        <>
                          <button disabled={busy} onClick={() => decideAppeal("verify")}>{t("appealVerify")}</button>
                          <button disabled={busy} className="danger" onClick={() => decideAppeal("reject")}>{t("appealReject")}</button>
                        </>
                      )}
                    </div>
                  </div>
                ) : (
                  <p>{t("maoCannotDecide")}</p>
                )}

                {!["settled", "withdrawn","approved","rejected"].includes(selected.status) && vaas.length > 0 && (
                  <div className="maoReassign">
                    <h3>{t("maoReassign")}</h3>
                    <label>
                      <span>{t("maoReassignTarget")}</span>
                      <SortedSelect value={reassignTo} onChange={(e) => setReassignTo(e.target.value)}>
                        <option value="">{t("maoReassignPick")}</option>
                        {vaas.filter(v=>v.id!==selected.assigned_vaa_id && v.scope_codes.includes(selected.mandal_lgd||"")).map((v) => (
                          <option key={v.id} value={String(v.id)}>
                            {v.name} ({v.username}) · {v.open} → {v.open+1} {t("opOpen")}
                          </option>
                        ))}
                      </SortedSelect>
                    </label>
                    <label>
                      <span>{t("maoReassignReason")}</span>
                      <textarea value={reassignReason} onChange={(e) => setReassignReason(e.target.value)} rows={2} />
                    </label>
                    {reassignTo && <p>{assignedVaaName} → {vaas.find(v=>String(v.id)===reassignTo)?.name} · {t("opTransfer")}</p>}
                    {reassignMessage && <p role="status">{reassignMessage}</p>}
                    <button className="maoLinkButton" disabled={busy} onClick={reassign}>
                      {t("maoReassignButton")}
                    </button>
                  </div>
                )}
              </article>
            )}
          </section>
        </div>
      )}

      {tab === "workload" && (
        <section className="maoPage">
          {workloadError && <p role="alert">{workloadError}</p>}
          {!workload && !workloadError && <p>{t("loading")}</p>}
          {workload && (
            <>
              <h2>{t("maoWorkloadTitle")}</h2>
              <div className="maoTotals">
                {Object.entries(workload.totals).map(([status, count]) => (
                  <div key={status} className="maoTotalCard">
                    <b>{count}</b>
                    <span>{t(status, { defaultValue: status.replace(/_/g, " ") })}</span>
                  </div>
                ))}
              </div>
              <h3>{t("maoByVaa")}</h3>
              {workload.by_vaa.length === 0 ? <p>{t("maoNoVaa")}</p> : (
                <div className="maoTableWrap">
                  <table className="maoTable">
                    <thead>
                      <tr>
                        <th>{t("maoVaa")}</th>
                        <th>{t("maoPending")}</th>
                        <th>{t("maoReturned")}</th>
                        <th>{t("maoForwarded")}</th>
                        <th>{t("maoTurnaround")}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {workload.by_vaa.map((v) => (
                        <tr key={String(v.vaa_id ?? "unassigned")}>
                          <td>{v.vaa_name}</td>
                          <td>{v.pending}</td>
                          <td>{v.returned}</td>
                          <td>{v.total_forwarded}</td>
                          <td>{v.avg_turnaround_hours != null ? `${v.avg_turnaround_hours} h` : "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <h3>{t("maoDeadlineRisk")}</h3>
              <p>{t("escalatedLevel")} · {workload.escalated.join(", ")||"—"}</p>
              {workload.nearing_deadline.length === 0 ? <p>{t("maoNoDeadlineRisk")}</p> : (
                <ul className="maoDeadlineList">
                  {workload.nearing_deadline.map((item) => (
                    <li key={item.id} className={item.overdue ? "overdue" : ""}>
                      <button className="maoLinkButton" onClick={() => open(item.id)}>{item.id}</button>
                      <span>
                        {item.status.replace(/_/g, " ")} · {new Date(item.deadline_at).toLocaleString()} ·{" "}
                        {item.overdue ? t("maoOverdue") : `${Math.max(1, Math.round(item.hours_remaining))} h`}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
        </section>
      )}

      {tab === "reports" && (
        <section className="maoPage">
          <h2>{t("maoReportTitle")}</h2>
          <div className="fw"><div className="fwLine"><span>{t("opReportFilters")} · {Object.entries(navigation.filters).filter(([k,v])=>v && !["from_date","to_date","page","order"].includes(k)).map(([k,v])=>t(reportLabels[k]||k)+" · "+(k==="owner"?(v==="0"?t("maoUnassigned"):report?.owners[v]||v):k==="work"?t("op_"+v,{defaultValue:v}):k==="status"?t(v,{defaultValue:v}):k==="location"?t("md_"+v,{defaultValue:v}):v)).join(" / ")||t("mdAll")}</span>
            <button onClick={()=>go("register")}>{t("mdFilters")}</button>
            <button onClick={()=>navigation.update({},true)}>{t("mdReset")}</button></div></div>
          <div className="maoReportControls">
            <label>
              <span>{t("maoFromDate")}</span>
              <input type="date" value={fromDate} onChange={(e) => navigation.update({from_date:e.target.value})} />
            </label>
            <label>
              <span>{t("maoToDate")}</span>
              <input type="date" value={toDate} onChange={(e) => navigation.update({to_date:e.target.value})} />
            </label>
            <button className="maoLinkButton" onClick={() => void loadReport()}>{t("maoApply")}</button>
            <button className="maoLinkButton" disabled={!report} onClick={() => void downloadReport("csv")}>{t("maoDownloadCsv")}</button>
            <button className="maoLinkButton" disabled={!report} onClick={() => void downloadReport("pdf")}>{t("maoDownloadPdf")}</button>
          </div>
          {reportError && <p role="alert">{reportError}</p>}
          {!report && !reportError && <p>{t("loading")}</p>}
          {report && (
            <>
              <div className="maoTotals">
                <div className="maoTotalCard">
                  <b>{report.total}</b>
                  <span>{t("maoTotalClaims")}</span>
                </div>
                <div className="maoTotalCard">
                  <b>{report.total_area_acres}</b>
                  <span>{t("maoTotalArea")}</span>
                </div>
              </div>
              <div className="fw">
                <h2>{t("opTime")}</h2>
                <div className="fwCounters">{(["median_hours","p90_hours","decided","undecided","repeat_returns","unresolved"] as const).map(k=>
                  <span key={k}>{t("op_"+k)} <b>{report[k]??"—"}</b></span>)}</div>
                <div className="fwLine"><span>{t("opWeeks")} · {report.week_end}</span><strong>{report.weeks[0]} → {report.weeks[1]}</strong>
                <button onClick={()=>go("register")}>{t("mdRegister")} →</button></div>
              </div>
              {([
                ["maoByStatus", report.by_status],
                ["maoAssignedVaa", report.by_vaa],
                ["maoByCrop", report.by_crop],
                ["maoByDamage", report.by_damage_type],
                ["maoByVillage", report.by_village],
              ] as [string, Record<string, number>][]).map(([titleKey, mapping]) => (
                <div className="maoReportBlock" key={titleKey}>
                  <h3>{t(titleKey)}</h3>
                  {Object.keys(mapping).length === 0 ? (
                    <p>{t("maoNoClaims")}</p>
                  ) : (
                    <div className="maoTableWrap">
                      <table className="maoTable">
                        <thead>
                          <tr>
                            <th>{t("maoValue")}</th>
                            <th>{t("maoCount")}</th>
                          </tr>
                        </thead>
                        <tbody>
                          {Object.entries(mapping)
                            .sort((a, b) => b[1] - a[1])
                            .map(([value, count]) => (
                              <tr key={value}>
                                <td>{titleKey==="maoAssignedVaa"?(report.owners[value]||t("maoUnassigned")):titleKey==="maoByStatus"?t(value,{defaultValue:value}):value}</td>
                                <td>{count}</td>
                              </tr>
                            ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              ))}
            </>
          )}
        </section>
      )}

      {tab === "notifications" && (
        <section className="maoPage">
          {notesError && <p role="alert">{notesError}</p>}
          <div className="maoNotesHead">
            <h2>{t("maoNotifications")}</h2>
            <button className="maoLinkButton" disabled={unread === 0} onClick={markAllRead}>{t("maoMarkAllRead")}</button>
          </div>
          {notes.length === 0 ? <p>{t("maoNoNotifications")}</p> : (
            <ul className="maoNotificationList">
              {notes.map((n) => (
                <li key={n.id} className={n.read ? "read" : "unread"}>
                  <div>
                    <b>{t("maoNotif_" + n.kind, { defaultValue: n.kind.replace(/_/g, " ") })}</b>
                    <p>{n.message}</p>
                    <small>{n.created_at ? new Date(n.created_at).toLocaleString() : ""}</small>
                  </div>
                  <div className="maoNotifActions">
                    {n.claim_id && <button className="maoLinkButton" onClick={() => open(n.claim_id!)}>{t("maoOpenClaim")}</button>}
                    {!n.read && <button className="maoLinkButton" onClick={() => markRead(n.id)}>{t("maoMarkRead")}</button>}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
        </div>}
      </div>
    </div>
  )
}
