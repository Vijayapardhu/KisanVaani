import React, { useCallback, useEffect, useRef, useState } from "react"
import { useTranslation } from "react-i18next"
import { Bell, MapPin, WifiOff } from "lucide-react"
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
  const [tasks, showTasks]=useState(false)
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

  return (
    <div className="vaaApp">
      <header className="vaaTop">
        <div className="vaaTitle">
          <h1>{t("vaaTitle")}</h1>
          <p>
            {me?.username}
            {me?.villages.length ? (
              <>
                {" · "}
                <MapPin size={14} />
                {me.villages.map((village) => village.village).join(", ")}
              </>
            ) : (
              " · " + t("vaaNoVillages")
            )}
          </p>
        </div>
        <div className="vaaTools">
          <button className="fwVisitButton" onClick={()=>showTasks(!tasks)}>{t(tasks?"maoQueue":"opTasks")}</button>
          {!online && (
            <span className="vaaOfflinePill" role="status">
              <WifiOff size={15} /> {t("offlineMode")}
              {queueCount > 0 && ` · ${queueCount}`}
            </span>
          )}
          {online && queueCount > 0 && (
            <span className="vaaSyncPill" role="status">
              {t("vaaQueueCount", { count: queueCount })}
            </span>
          )}
          <button
            type="button"
            className="vaaBell"
            aria-label={t("vaaNotifications")}
            aria-expanded={showNotes}
            onClick={() => void toggleNotes()}
          >
            <Bell size={20} />
            {unread > 0 && <span className="vaaBadge">{unread}</span>}
          </button>
        </div>
      </header>

      {(error || notice) && (
        <div className="vaaMessages">
          {error && (
            <p role="alert" className="vaaError">
              {t(error)}
            </p>
          )}
          {notice && (
            <p role="status" className="vaaNotice">
              {t(notice)}
            </p>
          )}
        </div>
      )}

      {showNotes && (
        <aside className="vaaNotesPanel">
          <div className="vaaNotesHead">
            <h2>{t("vaaNotifications")}</h2>
            <button
              type="button"
              className="plain"
              onClick={() => setShowNotes(false)}
            >
              {t("close")}
            </button>
          </div>
          {typeof Notification !== "undefined" &&
            Notification.permission !== "granted" && (
              <button
                type="button"
                className="vaaBtn secondary"
                disabled={Notification.permission === "denied"}
                onClick={() => void enableAlerts()}
              >
                {Notification.permission === "denied"
                  ? t("alertsBlocked")
                  : t("enableAlerts")}
              </button>
            )}
          {!notifications.length && (
            <p className="vaaEmpty">{t("noNotifications")}</p>
          )}
          <ul className="vaaNotesList">
            {notifications.map((item) => (
              <li key={item.id} className={item.read_at ? "" : "unread"}>
                <button
                  type="button"
                  onClick={() => {
                    showTasks(item.kind==="field_task")
                    if (item.claim_id) setSelected(item.claim_id)
                    setShowNotes(false)
                  }}
                >
                  <b>
                    {t("vaaNotif_" + item.kind, { defaultValue: item.kind })}
                  </b>
                  <span>
                    {item.claim_id ? item.claim_id + " · " : ""}
                    {istTime(item.created_at)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </aside>
      )}

      <main className="vaaBody portalScroll" tabIndex={0}>
        {tasks ? <FieldWork s={{api,token}} vaa open={id=>{showTasks(false);setSelected(id)}}/> : selected ? (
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
        ) : (
          <VaaQueue
            me={
              me || {
                id: 0,
                username: "",
                villages: [],
                counters,
              }
            }
            items={items}
            total={total}
            filters={filters}
            setFilters={setFilters}
            loading={loading}
            refresh={refresh}
            onSelect={(id) => setSelected(id)}
          />
        )}
      </main>
    </div>
  )
}
