import {SortedSelect} from "./SortedSelect"
import React, { useCallback, useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { Search, FileText, RefreshCw, Filter, User, Clock, File } from "lucide-react"
import { request } from "./Tracking"

type Session = { api: string; token: string }

type AuditRow = {
  id: number
  at: string | null
  actor: string | null
  role: string | null
  action: string
  target: string | null
  claim_id: string | null
  ip: string | null
}

export function AdminAudit({ api, token }: Session) {
  const { t } = useTranslation()
  const [data, setData] = useState<AuditRow[]>([])
  const [page, setPage] = useState(1)
  const [pages, setPages] = useState(1)
  const [loading, setLoading] = useState(true)
  const [actors,setActors] = useState<string[]>([])
  useEffect(()=>{
    let active=true
    request(api+"/admin/registry/officers",token).then(r=>r.json()).then(rows=>{
      if(active) setActors(rows.map((u:{username:string})=>u.username).filter(Boolean).sort())
    }).catch(()=>{if(active)setError(true)})
    return ()=>{active=false}
  },[api,token])
  const [total, setTotal] = useState(0)
  const [error, setError] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [filters, setFilters] = useState({
    actor: "",
    action: "",
    target: "",
    claim_id: "",
    from_date: "",
    to_date: "",
  })

  const fetchAudit = useCallback(() => {
    let active = true
    setError(false)
    const params = new URLSearchParams()
    if (filters.actor) params.set("actor", filters.actor)
    if (filters.action) params.set("action", filters.action)
    if (filters.target) params.set("target", filters.target)
    if (filters.claim_id) params.set("claim_id", filters.claim_id)
    if (filters.from_date) params.set("from_date", filters.from_date)
    if (filters.to_date) params.set("to_date", filters.to_date)
    setLoading(true)
    params.set("page", String(page))
    request(api + "/admin/audit/page?" + params.toString(), token)
      .then((r) => r.json())
      .then((result) => { if (active) { setData(result.items); setTotal(result.total); setPages(result.pages) } })
      .catch(() => { if (active) setError(true) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [api, token, filters, refresh, page])

  useEffect(fetchAudit, [fetchAudit])
  useEffect(() => setPage(1), [filters])

  const handleExport = async () => {
    const params = new URLSearchParams()
    if (filters.actor) params.set("actor", filters.actor)
    if (filters.action) params.set("action", filters.action)
    if (filters.target) params.set("target", filters.target)
    if (filters.claim_id) params.set("claim_id", filters.claim_id)
    if (filters.from_date) params.set("from_date", filters.from_date)
    if (filters.to_date) params.set("to_date", filters.to_date)
    try {
      const res = await fetch(api + "/admin/audit.csv?" + params.toString(), {
        headers: { Authorization: "Bearer " + token },
      })
      if (!res.ok) throw new Error("exportFailed")
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement("a")
      a.href = url
      a.download = "admin-audit.csv"
      a.click()
      URL.revokeObjectURL(url)
    } catch {
      setError(true)
    }
  }

  return (
    <div className="adminAudit">
      <div className="adminPageHead">
        <h2>{t("adminAudit")}</h2>
        <div className="adminAuditBar">
          <SortedSelect aria-label={t("adminActor")} value={filters.actor} onChange={e=>setFilters(f=>({...f,actor:e.target.value}))}>
            <option value="">{t("adminActor")} · {t("mdAll")}</option>
            {actors.map(a=><option key={a}>{a}</option>)}
          </SortedSelect>
          <div className="adminFilters">
            <SortedSelect value={filters.action} onChange={(e) => setFilters((f) => ({ ...f, action: e.target.value }))}>
              <option value="">{t("adminAllActions")}</option>
              <option value="login">{t("adminAction_login")}</option>
              <option value="vaa_village_assign">{t("adminAction_vaa_assign")}</option>
              <option value="vaa_village_remove">{t("adminAction_vaa_remove")}</option>
              <option value="village_boundary_upload">{t("adminAction_boundary_upload")}</option>
              <option value="parcel_upload">{t("adminAction_parcel_upload")}</option>
              <option value="officer_create">{t("adminAction_officer_create")}</option>
              <option value="officer_update">{t("adminAction_officer_update")}</option>
              <option value="officer_appoint">{t("adminAction_officer_appoint")}</option>
              <option value="officer_appointment_update">{t("adminAction_officer_appointment_update")}</option>
              <option value="vaa_assignment_confirm">{t("adminAction_vaa_assign")}</option>
              <option value="coverage_request_create">{t("adminAction_coverage_create")}</option>
              <option value="coverage_request_approved">{t("adminAction_coverage_approve")}</option>
              <option value="coverage_request_declined">{t("adminAction_coverage_decline")}</option>
              <option value="admin_reopen">{t("adminAction_reopen")}</option>
              <option value="admin_route_correction">{t("adminAction_route_correction")}</option>
              <option value="report_csv">{t("adminAction_report_csv")}</option>
              <option value="report_pdf">{t("adminAction_report_pdf")}</option>
            </SortedSelect>
            <SortedSelect value={filters.claim_id} onChange={(e) => setFilters((f) => ({ ...f, claim_id: e.target.value }))}>
              <option value="">{t("adminAllClaims")}</option>
              {Array.from(new Set(data.map((r) => r.claim_id).filter(Boolean) as string[])).slice(0, 50).map((cid) => (
                <option key={cid} value={cid}>{cid}</option>
              ))}
            </SortedSelect>
            <input
              placeholder={t("adminFromDate")}
              type="date"
              value={filters.from_date}
              onChange={(e) => setFilters((f) => ({ ...f, from_date: e.target.value }))}
            />
            <input
              placeholder={t("adminToDate")}
              type="date"
              value={filters.to_date}
              onChange={(e) => setFilters((f) => ({ ...f, to_date: e.target.value }))}
            />
            <button className="adminRefresh" onClick={() => setRefresh((v) => v + 1)}>
              <Filter size={18} />
            </button>
            <button className="adminBtnPrimary" onClick={handleExport}>
              <FileText size={16} /> {t("adminExportCSV")}
            </button>
          </div>
        </div>
      </div>

      {error || loading ? (
        <p role="status">{t(error ? "unavailable" : "loading")}</p>
      ) : data.length === 0 ? (
        <div className="adminEmpty">
          <File size={48} />
          <p>{t("adminNoAudit")}</p>
        </div>
      ) : (
        <>
          <div className="adminStats">
            <span><b>{total}</b> {t("adminTotalAuditRecords")}</span>
          </div>
          {pages > 1 && <div className="adminPagination">
            <button disabled={page <= 1} onClick={() => setPage(page-1)}>←</button>
            <span>{t("adminPage",{page,total:pages})}</span>
            <button disabled={page >= pages} onClick={() => setPage(page+1)}>→</button>
          </div>}
          <div className="adminTableWrap">
            <table className="adminTable">
              <thead>
                <tr>
                  <th>{t("adminAt")}</th>
                  <th>{t("adminActor")}</th>
                  <th>{t("adminRole")}</th>
                  <th>{t("adminAction")}</th>
                  <th>{t("adminTarget")}</th>
                  <th>{t("adminClaimId")}</th>
                  <th>{t("adminIP")}</th>
                </tr>
              </thead>
              <tbody>
                {data.map((a) => (
                  <tr key={a.id}>
                    <td>{a.at || "\u2014"}</td>
                    <td>{a.actor || t("adminUnknown")}</td>
                    <td>{a.role || "\u2014"}</td>
                    <td>{a.action}</td>
                    <td>{a.target || "\u2014"}</td>
                    <td>{a.claim_id || "\u2014"}</td>
                    <td>{a.ip || "\u2014"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  )
}
