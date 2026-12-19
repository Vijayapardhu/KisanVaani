import React, { useCallback, useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { Plus, Search, RefreshCw } from "lucide-react"
import { request } from "./Tracking"

type Session = { api: string; token: string }

type PaymentEntry = {
  id: number
  claim_id: string
  payment_status: string
  transaction_id?: string | null
  amount?: number | null
  payment_date?: string | null
  failure_reason?: string | null
  created_at: string
}

export function AdminPayments({ api, token }: Session) {
  const { t } = useTranslation()
  const [data, setData] = useState<PaymentEntry[]>([])
  const [error, setError] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [form, setForm] = useState<{
    claim_id: string
    payment_status: string
    transaction_id: string
    amount: string
    failure_reason: string
  }>({ claim_id: "", payment_status: "pending", transaction_id: "", amount: "", failure_reason: "" })
  const [creating, setCreating] = useState(false)

  const fetchPayments = useCallback(() => {
    let active = true
    setError(false)
    setData([])
    request(api + "/admin/payments", token)
      .then((r) => r.json())
      .then((result) => { if (active) setData(result) })
      .catch(() => { if (active) setError(true) })
    return () => { active = false }
  }, [api, token, refresh])

  useEffect(() => { fetchPayments() }, [fetchPayments])

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!form.claim_id) return
    setCreating(true)
    try {
      const res = await fetch(api + "/admin/payments", {
        method: "POST",
        headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" },
        body: JSON.stringify({
          claim_id: form.claim_id,
          payment_status: form.payment_status,
          transaction_id: form.transaction_id || undefined,
          amount: form.amount ? parseFloat(form.amount) : undefined,
          failure_reason: form.failure_reason || undefined,
        }),
      })
      if (!res.ok) throw new Error("createFailed")
      setRefresh((v) => v + 1)
      setForm({ claim_id: "", payment_status: "pending", transaction_id: "", amount: "", failure_reason: "" })
      setCreating(false)
    } catch {
      setCreating(false)
    }
  }

  const statusColor = (s: string) => {
    switch (s) {
      case "completed": return "#16a34a"
      case "pending": return "#d97706"
      case "initiated": return "#2563eb"
      case "failed": return "#dc2626"
      default: return "#6b7280"
    }
  }

  return (
    <div className="adminRegistry">
      <div className="adminPageHead">
        <h2>{t("adminPayments")}</h2>
        <button onClick={() => setRefresh((v) => v + 1)}><RefreshCw size={16} /> {t("refresh")}</button>
      </div>

      <form className="adminForm" onSubmit={handleCreate}>
        <h3>{t("adminRecordPayment")}</h3>
        <div className="adminFormGrid">
          <div className="adminField">
            <label>{t("adminClaimId")}</label>
            <input value={form.claim_id} onChange={(e) => setForm((f) => ({ ...f, claim_id: e.target.value }))} required />
          </div>
          <div className="adminField">
            <label>{t("adminPaymentStatus")}</label>
            <select value={form.payment_status} onChange={(e) => setForm((f) => ({ ...f, payment_status: e.target.value }))}>
              <option value="pending">{t("adminPending")}</option>
              <option value="initiated">{t("adminInitiated")}</option>
              <option value="completed">{t("adminCompleted")}</option>
              <option value="failed">{t("adminFailed")}</option>
            </select>
          </div>
          <div className="adminField">
            <label>{t("adminTransactionId")}</label>
            <input value={form.transaction_id} onChange={(e) => setForm((f) => ({ ...f, transaction_id: e.target.value }))} />
          </div>
          <div className="adminField">
            <label>{t("adminAmount")}</label>
            <input type="number" value={form.amount} onChange={(e) => setForm((f) => ({ ...f, amount: e.target.value }))} />
          </div>
          <div className="adminField">
            <label>{t("adminFailureReason")}</label>
            <input value={form.failure_reason} onChange={(e) => setForm((f) => ({ ...f, failure_reason: e.target.value }))} />
          </div>
          <button type="submit" disabled={creating} className="adminBtnPrimary">
            <Plus size={16} /> {creating ? t("adminCreating") : t("adminCreate")}
          </button>
        </div>
      </form>

      <div className="adminTableWrap">
        <table className="adminTable">
          <thead>
            <tr>
              <th>{t("adminClaimId")}</th>
              <th>{t("adminStatus")}</th>
              <th>{t("adminTransactionId")}</th>
              <th>{t("adminAmount")}</th>
              <th>{t("adminPaymentDate")}</th>
              <th>{t("adminFailureReason")}</th>
            </tr>
          </thead>
          <tbody>
            {data.map((p) => (
              <tr key={p.id}>
                <td>{p.claim_id}</td>
                <td><span style={{ color: statusColor(p.payment_status), fontWeight: 600 }}>{p.payment_status}</span></td>
                <td>{p.transaction_id || "\u2014"}</td>
                <td>{p.amount !== null && p.amount !== undefined ? p.amount.toString() : "\u2014"}</td>
                <td>{p.payment_date || "\u2014"}</td>
                <td>{p.failure_reason || "\u2014"}</td>
              </tr>
            ))}
            {data.length === 0 && <tr><td colSpan={6}>{t("adminNoPayments")}</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  )
}
