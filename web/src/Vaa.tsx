import React, { useCallback, useEffect, useRef, useState } from "react"
import { useTranslation } from "react-i18next"
import { Bell, MapPin, WifiOff, CalendarDays, Search } from "lucide-react"
import { ArrowLeft, Files, RotateCw, ChevronRight } from "lucide-react"
import { reason, request } from "./Tracking"
import {

  type Counters,
  type Filters,
  type Me,
  type QueueRow,
} from "./VaaQueue"
import { VaaDetail } from "./VaaDetail"
import { flushQueue, readQueue, subscribeQueue } from "./vaaOffline"
import { flagLabel, istTime } from "./VaaQueue"
import "./vaa.css"
import { FieldWork } from "./FieldWork"

type NotificationOut = {
  id: number
  claim_id: string | null
  kind: string
  body: string | null
  created_at: string
  read_at: string | null
}

type Props = { api: string; token: string }

const pageSize = 50
const emptyFilters: Filters = { state: "all", q: "", village: "", crop: "", date: "" }
const emptyCounters: Counters = { new: 0, pending: 0, returned: 0, forwarded: 0 }

export function Vaa({ api, token }: Props) {
  const { t } = useTranslation()
  const [me, setMe] = useState<Me>()
  const [items, setItems] = useState<QueueRow[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")
  const [late,L]=useState(false), [status,ST]=useState(""),[activity,A]=useState<any[]|null>(null)
  const [filters, changeFilters] = useState(emptyFilters)
  const [offset, setOffset] = useState(0)
  function setFilters(next: Filters) {
    setOffset(0)
    changeFilters(next)
  }
  const owner = me ? JSON.stringify([api, me.id, me.username]) : ""
  const syncing = useRef(false)
  const [tasks, showTasks] = useState(false)
  const [selected, setSelected] = useState("")
  const [reload, setReload] = useState(0)
  const [revision, setRevision] = useState(0)
  const [online, setOnline] = useState(() => navigator.onLine)
  const [queueCount, setQueueCount] = useState(0)
  const [notifications, setNotifications] = useState<NotificationOut[]>([])
  const [showNotes, setShowNotes] = useState(false)
  const [older, setOlder] = useState<NotificationOut[]>([])
  const [moreNotes, setMoreNotes] = useState(false)
  const [fetchingNotes, setFetchingNotes] = useState(false)
  const inbox = [...notifications, ...older.filter(n => !notifications.some(item => item.id === n.id))]

  async function loadOlder() {
    setFetchingNotes(true)
    try {
      const before = inbox[inbox.length - 1].id
      const data: NotificationOut[] = await (
        await request(api + "/vaa/notifications?before=" + before, token)
      ).json()
      setOlder(previous => [...previous, ...data])
      setMoreNotes(data.length === 50)
    } catch (failure) {
      setError(reason(failure))
    } finally {
      setFetchingNotes(false)
    }
  }
  const lastUnread = useRef<number | null>(null)

  const refresh = useCallback(() => setReload((value) => value + 1), [])

  useEffect(() => {
    let active = true
    request(api + "/vaa/me", token)
      .then((response) => response.json())
      .then((data: Me) => {
        if (active) setMe(data)
      })
      .catch((failure) => {
        if (active) setError(reason(failure))
      })
    return () => {
      active = false
    }
  }, [api, token, reload])

  useEffect(() => {
    let active = true
    setLoading(true)
    const params = new URLSearchParams()
    if(late)params.set("overdue","true")
    if(status)params.set("status",status)
    if (filters.state !== "all") params.set("state", filters.state)
    if (filters.q.trim()) params.set("q", filters.q.trim())
    if (filters.village) params.set("village", filters.village)
    if (filters.crop.trim()) params.set("crop", filters.crop.trim())
    if (filters.date) params.set("date", filters.date)
    params.set("limit", String(pageSize))
    params.set("offset", String(offset))
    request(api + "/vaa/claims?" + params.toString(), token)
      .then((response) => response.json())
      .then(
        (page: {
          items: QueueRow[]
          total: number
          counters: Counters
        }) => {
          if (!active) return
          if (offset && offset >= page.total) {
            setOffset(Math.max(0, Math.floor((page.total - 1) / pageSize) * pageSize))
            return
          }
          setItems(page.items)
          setTotal(page.total)
          setMe((current) =>
            current ? { ...current, counters: page.counters } : current,
          )
          setError("")
        },
      )
      .catch((failure) => {
        if (active) setError(reason(failure))
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [api, token, filters, offset, reload,status,late])

  const loadNotifications = useCallback(async () => {
    try {
      const data: NotificationOut[] = await (
        await request(api + "/vaa/notifications", token)
      ).json()
      setNotifications(data)
      const unread = data.filter((item) => !item.read_at)
      if (
        lastUnread.current !== null &&
        unread.length > lastUnread.current &&
        typeof Notification !== "undefined" &&
        Notification.permission === "granted" &&
        unread[0]
      ) {
        const latest = unread[0]
        const alert = new Notification("KisanVaani", {
          body: `${t("vaaNotif_" + latest.kind, { defaultValue: latest.kind })}${
            latest.claim_id ? " · " + latest.claim_id : ""
          }`,
        })
        alert.onclick = () => {
          if (latest.claim_id) setSelected(latest.claim_id)
          window.focus()
        }
      }
      lastUnread.current = unread.length
    } catch {
      // Notification failures should not block the queue.
    }
  }, [api, token, t])

  useEffect(() => {
    void loadNotifications()
    const timer = setInterval(() => {
      void loadNotifications()
      setReload((value) => value + 1)
    }, 30_000)
    return () => clearInterval(timer)
  }, [loadNotifications])

  const sync = useCallback(async () => {
    if (!owner || syncing.current || !navigator.onLine || !readQueue(owner).length) return
    syncing.current = true
    try {
      const result = await flushQueue(api, token, owner)
      setQueueCount(result.pending)
      if (result.synced > 0) {
        setNotice("syncedOffline")
        setRevision((value) => value + 1)
        refresh()
      }
      if (result.rejected > 0) setNotice("someQueuedFailed")
    } catch (failure) {
      if (failure instanceof Error && failure.message === "expired") {
        setError("expired")
      }
    } finally {
      syncing.current = false
    }
  }, [owner, api, token, refresh])

  useEffect(() => {
    function update() {
      setQueueCount(owner ? readQueue(owner).length : 0)
    }
    update()
    const unsubscribe = subscribeQueue(update)
    function goOnline() {
      setOnline(true)
      void sync()
    }
    function goOffline() {
      setOnline(false)
    }
    window.addEventListener("online", goOnline)
    window.addEventListener("offline", goOffline)
    return () => {
      unsubscribe()
      window.removeEventListener("online", goOnline)
      window.removeEventListener("offline", goOffline)
    }
  }, [sync])

  useEffect(() => {
    if (!online || !queueCount) return
    const timer = setInterval(() => void sync(), 15000)
    return () => clearInterval(timer)
  }, [online, queueCount, sync])

  useEffect(() => {
    if (!notice || notice === "someQueuedFailed") return
    const timer = setTimeout(() => setNotice(""), 6000)
    return () => clearTimeout(timer)
  }, [notice])

  const unread = inbox.filter((item) => !item.read_at).length
  const counters = me?.counters || emptyCounters
  const pages = [
    ["queue", Files],
    ["opTasks", MapPin],
  ] as const

  async function openNote(note: NotificationOut) {
    if (!note.claim_id) return
    setSelected(note.claim_id)
    setShowNotes(false)
    if (note.read_at) return
    try {
      const response = await fetch(api + "/vaa/notifications/read?notification_id=" + note.id, {
        method: "POST",
        headers: { Authorization: "Bearer " + token },
      })
      if (response.ok) await loadNotifications()
    } catch {
      // Keep unread state when the connection is interrupted.
    }
  }

  async function enableAlerts() {
    if (typeof Notification === "undefined") return
    try {
      const permission = await Notification.requestPermission()
      if (permission === "granted") {
        setNotice("alertsEnabled")
      }
    } catch {
      // Permission request can fail in embedded browsers.
    }
  }

  function navigate(key: string) {
    setSelected("")
    setShowNotes(false)
    showTasks(key === "opTasks")
  }

  const section = tasks ? "opTasks" : "queue"
  const totalClaims =
    counters.new +
    counters.pending +
    counters.returned +
    counters.forwarded

  return (
    <div className="desk">
      <aside>
        <strong>{t("vaaTitle")}</strong>
        <nav>
          {pages.map(([key, Icon]) => (
            <button
              key={key}
              aria-pressed={key === section}
              onClick={() => navigate(key)}
            >
              <Icon size={19} />
              {t(key)}
            </button>
          ))}
        </nav>
        {queueCount > 0 && (
          <div className="vaaSyncPill" role="status">
            {t("vaaQueueCount", { count: queueCount })}
          </div>
        )}
      </aside>
      <div className="deskBody portalScroll" key={selected || section}>
        {selected && (
          <button className="plain" onClick={() => setSelected("")}>
            <ArrowLeft size={16} /> {t(section)}
          </button>
        )}
        <div className="line">
          <h1>{selected || t(section)}</h1>
          <button className="plain" onClick={() => { setShowNotes(!showNotes); setOlder([]); setMoreNotes(notifications.length === 50) }} aria-expanded={showNotes}>
            <Bell size={16} /> {t("vaaNotifications")} ({unread}{notifications.length === 50 && (!older.length || moreNotes) ? "+" : ""})
          </button>
          {!selected && !tasks && (
            <button className="plain" onClick={refresh}>
              <RotateCw size={15} /> {t("refresh")}
            </button>
          )}
        </div>
        {error && <p role="alert">{t(error)}</p>}
        {!online && <p className="vaaOfflinePill" role="status"><WifiOff size={16} /> {t("offlineMode")}</p>}
        {notice && <p role={notice === "someQueuedFailed" ? "alert" : "status"}>{t(notice)}</p>}
        <button className="plain" onClick={async()=>{try{A(activity?null:await (await request(api+"/vaa/activity",token)).json())}catch{setError("unavailable")}}}>{t("myActivity")}</button>
        {activity?.map(a=><p key={a.id}>{a.claim_id} · {t(["info_requested","vaa_concern"].includes(a.note)?a.note:a.to_status)} · {a.reason} · {istTime(a.created_at)}</p>)}
        <label><input type="checkbox" checked={late} onChange={e=>{L(e.target.checked);setOffset(0)}}/>{t("overdue")}</label>
        <select value={status} onChange={e=>{ST(e.target.value);setOffset(0)}}>{["","submitted","under_review","vaa_review","returned_to_vaa"].map(s=><option value={s} key={s}>{t(s||"status")}</option>)}</select>
        {showNotes && (
          <section className="vaaInbox">
            <button className="plain" onClick={enableAlerts}>{t("enableAlerts")}</button>
            {!notifications.length && <p>{t("noNotifications")}</p>}
            {inbox.map(note => (
              <button key={note.id} className="plain" disabled={!note.claim_id} onClick={() => openNote(note)}>
                {!note.read_at && <b>●</b>}
                {t("vaaNotif_" + note.kind, { defaultValue: note.kind })} {note.claim_id}
                {note.body && note.body !== note.claim_id && <span>{note.body}</span>}
                <small>{istTime(note.created_at)}</small>
              </button>
            ))}
            {moreNotes && inbox.length > 0 && <button disabled={fetchingNotes} className="plain" onClick={loadOlder}>
              {t("mdNext")}
            </button>}
          </section>
        )}
        {me && !me.villages.length && <p role="status">{t("vaaNoVillages")}</p>}
        {!selected && !tasks && (
          <>
            <div className="metrics">
              <button onClick={() => setFilters(emptyFilters)}>
                <span>{t("all")}</span>
                <b>{totalClaims}</b>
              </button>
              <button onClick={() => setFilters({ ...filters, state: "new" })}>
                <span>{t("vaaState_new")}</span>
                <b>{counters.new}</b>
              </button>
              <button onClick={() => setFilters({ ...filters, state: "pending" })}>
                <span>{t("vaaState_pending")}</span>
                <b>{counters.pending}</b>
              </button>
              <button onClick={() => setFilters({ ...filters, state: "returned" })}>
                <span>{t("vaaState_returned")}</span>
                <b>{counters.returned}</b>
              </button>
              <button onClick={() => setFilters({ ...filters, state: "forwarded" })}>
                <span>{t("vaaState_forwarded")}</span>
                <b>{counters.forwarded}</b>
              </button>
            </div>
            <div className="filters">
              <label className="vaaSearch">
                <span>{t("vaaSearch")}</span>
                <div>
                  <Search size={17} />
                  <input
                    type="search" maxLength={120}
                    value={filters.q}
                    onChange={(e) => setFilters({ ...filters, q: e.target.value })}
                    placeholder={t("vaaSearchHint")}
                  />
                </div>
              </label>
              <label>
                <span>{t("villageName")}</span>
                <select
                  value={filters.village}
                  onChange={(e) => setFilters({ ...filters, village: e.target.value })}
                >
                  <option value="">{t("allVillages")}</option>
                  {me?.villages.map((village) => (
                    <option key={village.village_key} value={village.village_key}>
                      {village.village}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <span>{t("crop")}</span>
                <input
                  maxLength={80} value={filters.crop}
                  onChange={(e) => setFilters({ ...filters, crop: e.target.value })}
                  placeholder={t("vaaCropHint")}
                />
              </label>
              <label>
                <span>{t("lossDate")}</span>
                <input
                  type="date"
                  value={filters.date}
                  onChange={(e) => setFilters({ ...filters, date: e.target.value })}
                />
              </label>
              <button
                type="button"
                className="plain vaaRefresh"
                onClick={refresh}
                disabled={loading}
              >
                <RotateCw size={16} className={loading ? "spin" : ""} />
                {t("refresh")}
              </button>
            </div>
            <div className="vaaPager">
              <span className="vaaShown" aria-live="polite">
                {loading ? t("loading") : t("vaaShown", { count: offset ? (offset + 1) + "–" + (offset + items.length) : items.length, total })}
              </span>
              {total > pageSize && <>
                <button className="plain" disabled={loading || !offset} onClick={() => setOffset(offset - pageSize)}>{t("mdPrev")}</button>
                <button className="plain" disabled={loading || offset + pageSize >= total} onClick={() => setOffset(offset + pageSize)}>{t("mdNext")}</button>
              </>}
            </div>
            <div className="claimTable">
              <div className="caseRow">
                <span>{t("queue")}</span>
                <span>{t("farmer")}</span>
                <span>{t("crop")}</span>
                <span>{t("evidence")}</span>
                <span>{t("status")}</span>
                <span aria-hidden="true" />
              </div>
              {items.map((row) => (
                <button
                  className={
                    "vaaCase caseRow" +
                    (row.overdue ? " isOverdue" : "") +
                    " bucket-" +
                    row.vaa_state
                  }
                  key={row.id}
                  onClick={() => setSelected(row.id)}
                >
                  <strong>{row.id}<small style={{color:row.overdue?"#ae241d":row.hours_remaining<24?"#965300":"#146849"}}>{t("reviewHours")} · {row.hours_remaining} · ⚑ {row.flag_count}</small>{row.parcel_source!=="official"&&<small>{t("demoParcel")}</small>}</strong>
                  <span>
                    {row.farmer_name || t("notShared")}
                    <small>
                      <MapPin size={13} /> {row.village} · {t("survey")}{" "}
                      {row.survey_no}
                    </small>
                  </span>
                  <span>
                    {row.crop} · {t(row.damage_type)}
                    <small>
                      <CalendarDays size={13} /> {t("lossDate")} {row.loss_date} ·{" "}
                      {row.photo_count}/3 {t("photosShort")}
                    </small>
                  </span>
                  <span className={row.overdue || row.flags.length > 0 ? "warning" : ""}>
                    {[...(row.overdue ? [t("overdue")] : []), ...row.flags.map(code => t(flagLabel(code)))].join(" · ") || "—"}
                  </span>
                  <span className={"chip " + row.vaa_state}>
                    {t("vaaState_" + row.vaa_state)}
                  </span>
                  <ChevronRight size={16} />
                </button>
              ))}
              {!loading && !items.length && !error && <p>{t("noCases")}</p>}
            </div>
          </>
        )}
        {selected && owner && (
          <VaaDetail
            owner={owner}
            key={selected}
            api={api}
            token={token}
            id={selected}
            revision={revision}
            onBack={() => setSelected("")}
            onChanged={() => {
              setRevision((value) => value + 1)
              refresh()
            }}
          />
        )}
        {!selected && tasks && (
          <FieldWork s={{ api, token }} vaa open={setSelected} />
        )}
      </div>
    </div>
  )
}
