import React, { useCallback, useEffect, useRef, useState } from "react"
import { useTranslation } from "react-i18next"
import { Bell, MapPin, WifiOff, CalendarDays, Search } from "lucide-react"
import { ArrowLeft, Files, RotateCw, ChevronRight } from "lucide-react"
import { reason, request } from "./Tracking"
import {
  VaaQueue,
  type Counters,
  type Filters,
  type Me,
  type QueueRow,
} from "./VaaQueue"
import { VaaDetail } from "./VaaDetail"
import { flushQueue, readQueue, subscribeQueue } from "./vaaOffline"
import { istTime } from "./VaaQueue"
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

const emptyCounters: Counters = { new: 0, pending: 0, returned: 0, forwarded: 0 }

export function Vaa({ api, token }: Props) {
  const { t } = useTranslation()
  const [me, setMe] = useState<Me>()
  const [items, setItems] = useState<QueueRow[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")
  const [filters, setFilters] = useState<Filters>({
    state: "all",
    q: "",
    village: "",
    crop: "",
    date: "",
  })
  const [tasks, showTasks] = useState(false)
  const [selected, setSelected] = useState("")
  const [reload, setReload] = useState(0)
  const [revision, setRevision] = useState(0)
  const [online, setOnline] = useState(() => navigator.onLine)
  const [queueCount, setQueueCount] = useState(() => readQueue().length)
  const [notifications, setNotifications] = useState<NotificationOut[]>([])
  const [showNotes, setShowNotes] = useState(false)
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
    if (filters.state !== "all") params.set("state", filters.state)
    if (filters.q.trim()) params.set("q", filters.q.trim())
    if (filters.village) params.set("village", filters.village)
    if (filters.crop.trim()) params.set("crop", filters.crop.trim())
    if (filters.date) params.set("date", filters.date)
    params.set("limit", "200")
    request(api + "/vaa/claims?" + params.toString(), token)
      .then((response) => response.json())
      .then(
        (page: {
          items: QueueRow[]
          total: number
          counters: Counters
        }) => {
          if (!active) return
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
  }, [api, token, filters, reload])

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
    if (!navigator.onLine || !readQueue().length) return
    try {
      const result = await flushQueue(api, token)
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
    }
  }, [api, token, refresh])

  useEffect(() => {
    function update() {
      setQueueCount(readQueue().length)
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
    const timer = setTimeout(() => void sync(), 6000)
    return () => clearTimeout(timer)
  }, [online, queueCount, sync])

  useEffect(() => {
    if (!notice) return
    const timer = setTimeout(() => setNotice(""), 6000)
    return () => clearTimeout(timer)
  }, [notice])

  const unread = notifications.filter((item) => !item.read_at).length
  const counters = me?.counters || emptyCounters
  const pages = [
    ["queue", Files],
    ["opTasks", MapPin],
  ] as const

  async function toggleNotes() {
    const opening = !showNotes
    setShowNotes(opening)
    if (opening && unread > 0) {
      try {
        await fetch(api + "/vaa/notifications/read", {
          method: "POST",
          headers: { Authorization: "Bearer " + token },
        })
        await loadNotifications()
      } catch {
        // Leave the badge until the next poll.
      }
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
  }

  const home = !selected
  const totalClaims =
    me?.counters.new +
    me?.counters.pending +
    me?.counters.returned +
    me?.counters.forwarded

  return (
    <div className="desk">
      <aside>
        <strong>{t("vaaTitle")}</strong>
        <nav>
          {pages.map(([key, Icon]) => (
            <button
              key={key}
              aria-pressed={home && key === "queue" || (!selected && key === "queue")}
              onClick={() => navigate(key)}
            >
              <Icon size={19} />
              {t(key)}
            </button>
          ))}
        </nav>
        {online && queueCount > 0 && (
          <div className="vaaSyncPill" role="status">
            {t("vaaQueueCount", { count: queueCount })}
          </div>
        )}
      </aside>
      <div className="deskBody portalScroll" key={selected || "queue"}>
        {selected && (
          <button className="plain" onClick={() => setSelected("")}>
            <ArrowLeft size={16} /> {t("queue")}
          </button>
        )}
        <div className="line">
          <h1>{selected || t("queue")}</h1>
          {!selected && (
            <button className="plain" onClick={refresh}>
              <RotateCw size={15} /> {t("refresh")}
            </button>
          )}
        </div>
        {error && <p role="alert">{t(error)}</p>}
        {!selected && (
          <>
            <div className="metrics">
              <button onClick={() => {}}>
                <span>{t("all")}</span>
                <b>{totalClaims}</b>
              </button>
              <button onClick={() => setFilters({ ...filters, state: "new" })}>
                <span>{t("new")}</span>
                <b>{me?.counters.new ?? 0}</b>
              </button>
              <button onClick={() => setFilters({ ...filters, state: "pending" })}>
                <span>{t("pending")}</span>
                <b>{me?.counters.pending ?? 0}</b>
              </button>
              <button onClick={() => setFilters({ ...filters, state: "returned" })}>
                <span>{t("returned")}</span>
                <b>{me?.counters.returned ?? 0}</b>
              </button>
              <button onClick={() => setFilters({ ...filters, state: "forwarded" })}>
                <span>{t("forwarded")}</span>
                <b>{me?.counters.forwarded ?? 0}</b>
              </button>
            </div>
            <div className="filters">
              <label className="vaaSearch">
                <span>{t("vaaSearch")}</span>
                <div>
                  <Search size={17} />
                  <input
                    type="search"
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
                  value={filters.crop}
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
            <p className="vaaShown">
              {t("vaaShown", { count: items.length, total })}
            </p>
            <div className="claimTable">
              <div className="caseRow">
                <span>{t("queue")}</span>
                <span>{t("farmer")}</span>
                <span>{t("crop")}</span>
                <span>{t("lossDate")}</span>
                <span>{t("evidence")}</span>
                <span>{t("status")}</span>
              </div>
              {items.map((row) => (
                <button
                  className={
                    "caseRow" +
                    (row.overdue ? " isOverdue" : "") +
                    " bucket-" +
                    row.vaa_state
                  }
                  key={row.id}
                  onClick={() => setSelected(row.id)}
                >
                  <strong>{row.id}</strong>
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
                  <span className={row.overdue || row.outcome === "flag" ? "warning" : ""}>
                    {t(row.overdue ? "overdue" : "pending")}
                  </span>
                  <span className={"chip " + row.vaa_state}>
                    {t("vaaState_" + row.vaa_state)}
                  </span>
                  <ChevronRight size={16} />
                </button>
              ))}
              {!items.length && !error && <p>{t("noCases")}</p>}
            </div>
          </>
        )}
        {selected && (
          <VaaDetail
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
          <FieldWork s={{ api, token }} vaa open={id => { setSelected("") }} />
        )}
      </div>
    </div>
  )
}
