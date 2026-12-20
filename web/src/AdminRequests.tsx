import {SortedSelect} from "./SortedSelect"
import {mandalName,villageName} from "./District"
import React, { useCallback, useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { RefreshCw, Inbox, Clock } from "lucide-react"
import { request } from "./Tracking"

type Session = { api: string; token: string }

type CoverageRequest = {
  id: number
  requester_id: number
  target_user_id: number | null
  village_keys: string[]
  mandal_code: string | null
  proposed_vaa_id: number | null
  start_date: string
  end_date: string | null
  reason: string
  state: string
  decided_by: number | null
  decided_at: string | null
  created_at: string
}

export function AdminRequests({ api, token }: Session) {
  const { t } = useTranslation()
  const [data, setData] = useState<CoverageRequest[]>([])
  const [reasons,setReasons]=useState<Record<number,string>>({})
  const [error, setError] = useState(false)
  const [refresh, setRefresh] = useState(0)

  const fetchRequests = useCallback(() => {
    let active = true
    setError(false)
    setData([])
    request(api + "/admin/registry/coverage/requests", token)
      .then((r) => r.json())
      .then((result) => { if (active) setData(result) })
      .catch(() => { if (active) setError(true) })
    return () => { active = false }
  }, [api, token, refresh])

  useEffect(fetchRequests, [fetchRequests])

  const handleDecide = async (id: number, state: "approved" | "declined" | "cancelled") => {
    const reason = reasons[id]
    try {
      const response = await fetch(api + `/admin/registry/coverage/requests/${id}`, {
        method: "PATCH",
        headers: {
          Authorization: "Bearer " + token,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ state, reason: reason || undefined }),
      })
      if (!response.ok) throw new Error("unavailable")
      setRefresh((v) => v + 1)
    } catch {
      setError(true)
    }
  }

  return (
    <div className="adminRegistry">
      {error && <p role="alert">{t("unavailable")}</p>}
      <div className="adminPageHead">
        <h2>{t("adminRequests")}</h2>
        <button onClick={() => setRefresh((v) => v + 1)}><RefreshCw size={16} /> {t("refresh")}</button>
      </div>

      {!data ? (
        <p role="status">{t(error ? "unavailable" : "loading")}</p>
      ) : data.length === 0 ? (
        <div className="adminEmpty">
          <Inbox size={48} />
          <p>{t("adminNoRequests")}</p>
        </div>
      ) : (
        <div className="adminTableWrap">
          <table className="adminTable">
            <thead>
              <tr>
                <th>{t("adminRequestId")}</th>
                <th>{t("adminRequester")}</th>
                <th>{t("adminVillages")}</th>
                <th>{t("adminMandalLgd")}</th>
                <th>{t("adminProposedVaa")}</th>
                <th>{t("adminReason")}</th>
                <th>{t("adminState")}</th>
                <th>{t("adminCreated")}</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {data.map((r) => (
                <tr key={r.id}>
                  <td>#{r.id}</td>
                  <td>{t("adminRequester")}</td>
                  <td>{r.village_keys.map(villageName).join(", ")}</td>
                  <td>{mandalName(r.mandal_code || "") || "\u2014"}</td>
                  <td>{r.proposed_vaa_id ?? t("adminNone")}</td>
                  <td>{r.reason || "\u2014"}</td>
                  <td>
                    <span className={`adminStateBadge adminState_${r.state}`}>
                      {r.state}
                    </span>
                  </td>
                  <td>{r.created_at}</td>
                  <td>
                    {r.state === "pending" && (
                      <>
                        <SortedSelect aria-label={t("adminDecisionReason")} value={reasons[r.id] || ""} onChange={e=>setReasons(prev=>({...prev,[r.id]:e.target.value}))}>
                          <option value="">{t("adminDecisionReason")}</option>
                          {["Verified","Temporary coverage","Duplicate request","Outside jurisdiction","Incomplete information"].map(reason=><option key={reason}>{reason}</option>)}
                        </SortedSelect>
                        <button
                          onClick={() => handleDecide(r.id, "approved")}
                          className="adminBtnSuccess"
                          disabled={r.state !== "pending"}
                        >
                          {t("adminApprove")}
                        </button>
                        <button
                          onClick={() => handleDecide(r.id, "declined")}
                          className="adminBtnDanger"
                          disabled={r.state !== "pending"}
                        >
                          {t("adminDecline")}
                        </button>
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
