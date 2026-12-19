import React, { useCallback, useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { Plus, Search, RefreshCw } from "lucide-react"
import { request } from "./Tracking"

type Session = { api: string; token: string }

export function AdminBulk({ api, token }: Session) {
  const { t } = useTranslation()
  const [data, setData] = useState<any>(null)
  const [error, setError] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [form, setForm] = useState<{
    claim_ids: string
    action: string
    reason: string
    note: string
    target_vaa_id: string
  }>({ claim_ids: "", action: "approve", reason: "", note: "", target_vaa_id: "" })
  const [creating, setCreating] = useState(false)

  const fetchActions = useCallback(() => {
    let active = true
    setError(false)
    setData(null)
    request(api + "/admin/claims/bulk-action", token)
      .then((r) => r.json())
      .then((result) => { if (active) setData(result) })
      .catch(() => { if (active) setError(true) })
    return () => { active = false }
  }, [api, token, refresh])

  useEffect(() => { fetchActions() }, [fetchActions])

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!form.claim_ids) return
    setCreating(true)
    try {
      const res = await fetch(api + "/admin/claims/bulk-action", {
        method: "POST",
        headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" },
        body: JSON.stringify({
          claim_ids: form.claim_ids.split(",").map((s) => s.trim()).filter(Boolean),
          action: form.action,
          reason: form.reason || undefined,
          note: form.note || undefined,
          target_vaa_id: form.target_vaa_id ? parseInt(form.target_vaa_id) : undefined,
        }),
      })
      if (!res.ok) throw new Error("createFailed")
      const result = await res.json()
      setRefresh((v) => v + 1)
      setData(result)
      setForm({ claim_ids: "", action: "approve", reason: "", note: "", target_vaa_id: "" })
      setCreating(false)
    } catch {
      setCreating(false)
    }
  }

  const actionLabels: Record<string, string> = {
    approve: "adminApprove",
    reject: "adminDecline",
    return: "adminAction_return",
    forward: "adminForward",
    reassign: "adminReassign",
  }

  return (
    <div className="adminRegistry">
      <div className="adminPageHead">
        <h2>{t("adminBulk")}</h2>
        <button onClick={() => setRefresh((v) => v + 1)}><RefreshCw size={16} /> {t("refresh")}</button>
      </div>

      <form className="adminForm" onSubmit={handleCreate}>
        <h3>{t("adminBulkAction")}</h3>
        <div className="adminFormGrid">
          <div className="adminField">
            <label>{t("adminClaimIds")}</label>
            <textarea value={form.claim_ids} onChange={(e) => setForm((f) => ({ ...f, claim_ids: e.target.value }))} rows={3} required placeholder="KV-2026-000001, KV-2026-000002" />
          </div>
          <div className="adminField">
            <label>{t("adminAction")}</label>
            <select value={form.action} onChange={(e) => setForm((f) => ({ ...f, action: e.target.value }))}>
              <option value="approve">{t("adminApprove")}</option>
              <option value="reject">{t("adminDecline")}</option>
              <option value="return">{t("adminAction_return")}</option>
              <option value="forward">{t("adminForward")}</option>
              <option value="reassign">{t("adminReassign")}</option>
            </select>
          </div>
          <div className="adminField">
            <label>{t("adminReason")}</label>
            <input value={form.reason} onChange={(e) => setForm((f) => ({ ...f, reason: e.target.value }))} />
          </div>
          <div className="adminField">
            <label>{t("adminNote")}</label>
            <input value={form.note} onChange={(e) => setForm((f) => ({ ...f, note: e.target.value }))} />
          </div>
          <div className="adminField">
            <label>{t("adminTargetVaa")}</label>
            <input type="number" value={form.target_vaa_id} onChange={(e) => setForm((f) => ({ ...f, target_vaa_id: e.target.value }))} />
          </div>
          <button type="submit" disabled={creating} className="adminBtnPrimary">
            <Plus size={16} /> {creating ? t("adminCreating") : t("adminExecute")}
          </button>
        </div>
      </form>

      {data && (
        <div className="adminCard">
          <h3>{t("adminResults")}</h3>
          <p>{t("adminProcessed")}: {data.processed}</p>
          <div className="adminTableWrap">
            <table className="adminTable">
              <thead>
                <tr>
                  <th>{t("adminClaimId")}</th>
                  <th>{t("adminOldStatus")}</th>
                  <th>{t("adminNewStatus")}</th>
                  <th>{t("adminError")}</th>
                </tr>
              </thead>
              <tbody>
                {data.results.map((r: any) => (
                  <tr key={r.claim_id}>
                    <td>{r.claim_id}</td>
                    <td>{r.old_status || "\u2014"}</td>
                    <td>{r.new_status || "\u2014"}</td>
                    <td>{r.error || "\u2014"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}
