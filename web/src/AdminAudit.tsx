import React, { useCallback, useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { Search, FileText } from "lucide-react"
import { request } from "./Tracking"

type Session = { api: string; token: string }

export function AdminAudit({ api, token }: Session) {
  const { t } = useTranslation()
  const [data, setData] = useState<any[]>()
  const [error, setError] = useState(false)
  const [q, setQ] = useState("")
  const [refresh, setRefresh] = useState(0)

  useEffect(() => {
    let active = true
    setError(false)
    setData(undefined)
    request(api + "/operations/alerts", token)
      .then((r) => r.json())
      .then((result) => { if (active) setData(result) })
      .catch(() => { if (active) setError(true) })
    return () => { active = false }
  }, [api, token, refresh])

  const items = (data ?? []).filter((a: any) =>
    !q ||
    a.id.toLowerCase().includes(q.toLowerCase()) ||
    (a.mandal || "").toLowerCase().includes(q.toLowerCase()) ||
    (a.village || "").toLowerCase().includes(q.toLowerCase()) ||
    (a.kind || "").toLowerCase().includes(q.toLowerCase())
  )

  return (
    <div className="adminAudit">
      <div className="adminPageHead">
        <h2>{t("adminAudit")}</h2>
        <div className="adminAuditBar">
          <Search size={16} />
          <input
            placeholder={t("adminSearchAudit")}
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <button className="adminRefresh" onClick={() => setRefresh((v) => v + 1)}>
            <FileText size={18} />
          </button>
        </div>
      </div>

      {!data ? (
        <p role="status">{t(error ? "unavailable" : "loading")}</p>
      ) : items.length === 0 ? (
        <p>{t("adminNoAudit")}</p>
      ) : (
        <div className="adminTableWrap">
          <table className="adminTable">
            <thead>
              <tr>
                <th>{t("adminKey")}</th>
                <th>{t("adminKind")}</th>
                <th>{t("adminClaimId")}</th>
                <th>{t("adminMandalLgd")}</th>
                <th>{t("adminVillage")}</th>
                <th>{t("adminSince")}</th>
                <th>{t("adminEscalated")}</th>
                <th>{t("adminRead")}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((a: any) => (
                <tr key={a.key}>
                  <td>{a.key}</td>
                    <td>{a.kind}</td>
                    <td>{a.id}</td>
                    <td>{a.mandal || t("adminUnrouted")}</td>
                    <td>{a.village}</td>
                    <td>{a.since}</td>
                    <td>{a.escalated ? t("adminYes") : t("adminNo")}</td>
                    <td>{a.read ? t("adminYes") : t("adminNo")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
      )}
    </div>
  )
}
