import React, { useCallback, useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { Bell, RefreshCw } from "lucide-react"
import { reason, request } from "./Tracking"
import { istTime } from "./VaaQueue"
import "./vaa.css"

type NotificationOut = {
  id: number
  claim_id: string | null
  kind: string
  body: string | null
  created_at: string
  read_at: string | null
}

export function Mao({ api, token }: { api: string; token: string }) {
  const { t } = useTranslation()
  const [items, setItems] = useState<NotificationOut[]>([])
  const [error, setError] = useState("")
  const [loading, setLoading] = useState(true)
  const [reload, setReload] = useState(0)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const data: NotificationOut[] = await (
        await request(api + "/vaa/notifications", token)
      ).json()
      setItems(data)
      setError("")
    } catch (failure) {
      setError(reason(failure))
    } finally {
      setLoading(false)
    }
  }, [api, token])

  useEffect(() => {
    void load()
  }, [load, reload])

  useEffect(() => {
    const timer = setInterval(() => setReload((value) => value + 1), 30_000)
    return () => clearInterval(timer)
  }, [])

  async function markRead() {
    try {
      await fetch(api + "/vaa/notifications/read", {
        method: "POST",
        headers: { Authorization: "Bearer " + token },
      })
      await load()
    } catch {
      setError("unavailable")
    }
  }

  const unread = items.filter((item) => !item.read_at).length

  return (
    <div className="vaaApp">
      <header className="vaaTop">
        <div className="vaaTitle">
          <h1>{t("maoTitle")}</h1>
          <p>{t("maoNote")}</p>
        </div>
        <div className="vaaTools">
          <button
            type="button"
            className="vaaBell"
            aria-label={t("vaaNotifications")}
            onClick={() => void markRead()}
            disabled={!unread}
          >
            <Bell size={20} />
            {unread > 0 && <span className="vaaBadge">{unread}</span>}
          </button>
        </div>
      </header>
      <main className="vaaBody portalScroll" tabIndex={0}>
        <div className="vaaQueue">
          {error && (
            <p role="alert" className="vaaError">
              {t(error)}
            </p>
          )}
          <div className="vaaDetailBar">
            <p className="vaaShown">{t("maoCount", { count: items.length })}</p>
            <button
              type="button"
              className="plain"
              onClick={() => setReload((value) => value + 1)}
              disabled={loading}
            >
              <RefreshCw size={16} /> {t("refresh")}
            </button>
          </div>
          {!items.length && !loading && (
            <p className="vaaEmpty">{t("noNotifications")}</p>
          )}
          <div className="vaaList">
            {items.map((item) => (
              <article
                key={item.id}
                className={"vaaCase" + (item.read_at ? "" : " isOverdue")}
                style={{ cursor: "default" }}
              >
                <div className="vaaCaseTop">
                  <strong>{item.claim_id || t("vaaNotif_" + item.kind)}</strong>
                  {!item.read_at && <span className="vaaChip new">{t("vaaState_new")}</span>}
                </div>
                <div className="vaaCaseMid">
                  <span>
                    {t("vaaNotif_" + item.kind, { defaultValue: item.kind })}
                    <small>{istTime(item.created_at)}</small>
                  </span>
                </div>
              </article>
            ))}
          </div>
        </div>
      </main>
    </div>
  )
}
