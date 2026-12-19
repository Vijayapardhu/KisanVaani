import React, { useCallback, useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { Plus, Search, RefreshCw } from "lucide-react"
import { request } from "./Tracking"

type Session = { api: string; token: string }

type MetricEntry = {
  id: number
  user_id: number
  metric_type: string
  metric_value: number
  period_start: string
  period_end: string
  created_at: string
}

export function AdminPerformance({ api, token }: Session) {
  const { t } = useTranslation()
  const [data, setData] = useState<MetricEntry[]>([])
  const [error, setError] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [form, setForm] = useState<{
    user_id: string
    metric_type: string
    metric_value: string
    period_start: string
    period_end: string
  }>({ user_id: "", metric_type: "", metric_value: "", period_start: "", period_end: "" })
  const [creating, setCreating] = useState(false)

  const fetchMetrics = useCallback(() => {
    let active = true
    setError(false)
    setData([])
    request(api + "/admin/performance-metrics", token)
      .then((r) => r.json())
      .then((result) => { if (active) setData(result) })
      .catch(() => { if (active) setError(true) })
    return () => { active = false }
  }, [api, token, refresh])

  useEffect(() => { fetchMetrics() }, [fetchMetrics])

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!form.user_id || !form.metric_type || !form.metric_value || !form.period_start || !form.period_end) return
    setCreating(true)
    try {
      const res = await fetch(api + "/admin/performance-metrics", {
        method: "POST",
        headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" },
        body: JSON.stringify({
          user_id: parseInt(form.user_id),
          metric_type: form.metric_type,
          metric_value: parseFloat(form.metric_value),
          period_start: form.period_start,
          period_end: form.period_end,
        }),
      })
      if (!res.ok) throw new Error("createFailed")
      setRefresh((v) => v + 1)
      setForm({ user_id: "", metric_type: "", metric_value: "", period_start: "", period_end: "" })
      setCreating(false)
    } catch {
      setCreating(false)
    }
  }

  return (
    <div className="adminRegistry">
      <div className="adminPageHead">
        <h2>{t("adminPerformance")}</h2>
        <button onClick={() => setRefresh((v) => v + 1)}><RefreshCw size={16} /> {t("refresh")}</button>
      </div>

      <form className="adminForm" onSubmit={handleCreate}>
        <h3>{t("adminRecordMetric")}</h3>
        <div className="adminFormGrid">
          <div className="adminField">
            <label>{t("adminUserId")}</label>
            <input type="number" value={form.user_id} onChange={(e) => setForm((f) => ({ ...f, user_id: e.target.value }))} required />
          </div>
          <div className="adminField">
            <label>{t("adminMetricType")}</label>
            <input value={form.metric_type} onChange={(e) => setForm((f) => ({ ...f, metric_type: e.target.value }))} required />
          </div>
          <div className="adminField">
            <label>{t("adminMetricValue")}</label>
            <input type="number" step="0.01" value={form.metric_value} onChange={(e) => setForm((f) => ({ ...f, metric_value: e.target.value }))} required />
          </div>
          <div className="adminField">
            <label>{t("adminPeriodStart")}</label>
            <input type="date" value={form.period_start} onChange={(e) => setForm((f) => ({ ...f, period_start: e.target.value }))} required />
          </div>
          <div className="adminField">
            <label>{t("adminPeriodEnd")}</label>
            <input type="date" value={form.period_end} onChange={(e) => setForm((f) => ({ ...f, period_end: e.target.value }))} required />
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
              <th>{t("adminUserId")}</th>
              <th>{t("adminMetricType")}</th>
              <th>{t("adminMetricValue")}</th>
              <th>{t("adminPeriodStart")}</th>
              <th>{t("adminPeriodEnd")}</th>
              <th>{t("adminCreated")}</th>
            </tr>
          </thead>
          <tbody>
            {data.map((m) => (
              <tr key={m.id}>
                <td>{m.user_id}</td>
                <td>{m.metric_type}</td>
                <td>{m.metric_value}</td>
                <td>{m.period_start}</td>
                <td>{m.period_end}</td>
                <td>{m.created_at}</td>
              </tr>
            ))}
            {data.length === 0 && <tr><td colSpan={6}>{t("adminNoMetrics")}</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  )
}
