import React, { useCallback, useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { Plus, Search, RefreshCw } from "lucide-react"
import { request } from "./Tracking"

type Session = { api: string; token: string }

type AlertEntry = {
  id: number
  alert_type: string
  severity: string
  message: string
  effective_from: string
  effective_to: string | null
  district?: string | null
  state?: string | null
  created_at: string
}

export function AdminWeatherAlerts({ api, token }: Session) {
  const { t } = useTranslation()
  const [data, setData] = useState<AlertEntry[]>([])
  const [error, setError] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [form, setForm] = useState<{
    alert_type: string
    severity: string
    message: string
    effective_from: string
    effective_to: string
    district: string
    state: string
  }>({ alert_type: "heavy_rain", severity: "medium", message: "", effective_from: "", effective_to: "", district: "", state: "" })
  const [creating, setCreating] = useState(false)

  const fetchAlerts = useCallback(() => {
    let active = true
    setError(false)
    setData([])
    request(api + "/admin/weather-alerts", token)
      .then((r) => r.json())
      .then((result) => { if (active) setData(result) })
      .catch(() => { if (active) setError(true) })
    return () => { active = false }
  }, [api, token, refresh])

  useEffect(() => { fetchAlerts() }, [fetchAlerts])

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!form.message || !form.effective_from) return
    setCreating(true)
    try {
      const res = await fetch(api + "/admin/weather-alerts", {
        method: "POST",
        headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" },
        body: JSON.stringify({
          alert_type: form.alert_type,
          severity: form.severity,
          message: form.message,
          effective_from: form.effective_from,
          effective_to: form.effective_to || undefined,
          district: form.district || undefined,
          state: form.state || undefined,
        }),
      })
      if (!res.ok) throw new Error("createFailed")
      setRefresh((v) => v + 1)
      setForm({ alert_type: "heavy_rain", severity: "medium", message: "", effective_from: "", effective_to: "", district: "", state: "" })
      setCreating(false)
    } catch {
      setCreating(false)
    }
  }

  const severityColor = (s: string) => {
    switch (s) {
      case "critical": return "#dc2626"
      case "high": return "#ea580c"
      case "medium": return "#d97706"
      case "low": return "#65a30d"
      default: return "#6b7280"
    }
  }

  return (
    <div className="adminRegistry">
      <div className="adminPageHead">
        <h2>{t("adminWeatherAlerts")}</h2>
        <button onClick={() => setRefresh((v) => v + 1)}><RefreshCw size={16} /> {t("refresh")}</button>
      </div>

      <form className="adminForm" onSubmit={handleCreate}>
        <h3>{t("adminAddWeatherAlert")}</h3>
        <div className="adminFormGrid">
          <div className="adminField">
            <label>{t("adminAlertType")}</label>
            <select value={form.alert_type} onChange={(e) => setForm((f) => ({ ...f, alert_type: e.target.value }))}>
              <option value="heavy_rain">{t("adminHeavyRain")}</option>
              <option value="drought">{t("adminDrought")}</option>
              <option value="hail">{t("adminHail")}</option>
              <option value="frost">{t("adminFrost")}</option>
              <option value="flood">{t("adminFlood")}</option>
            </select>
          </div>
          <div className="adminField">
            <label>{t("adminSeverity")}</label>
            <select value={form.severity} onChange={(e) => setForm((f) => ({ ...f, severity: e.target.value }))}>
              <option value="low">{t("adminLow")}</option>
              <option value="medium">{t("adminMedium")}</option>
              <option value="high">{t("adminHigh")}</option>
              <option value="critical">{t("adminCritical")}</option>
            </select>
          </div>
          <div className="adminField">
            <label>{t("adminDistrict")}</label>
            <input value={form.district} onChange={(e) => setForm((f) => ({ ...f, district: e.target.value }))} />
          </div>
          <div className="adminField">
            <label>{t("adminState")}</label>
            <input value={form.state} onChange={(e) => setForm((f) => ({ ...f, state: e.target.value }))} />
          </div>
          <div className="adminField">
            <label>{t("adminEffectiveFrom")}</label>
            <input type="datetime-local" value={form.effective_from} onChange={(e) => setForm((f) => ({ ...f, effective_from: e.target.value }))} />
          </div>
          <div className="adminField">
            <label>{t("adminEffectiveTo")}</label>
            <input type="datetime-local" value={form.effective_to} onChange={(e) => setForm((f) => ({ ...f, effective_to: e.target.value }))} />
          </div>
          <div className="adminField">
            <label>{t("adminMessage")}</label>
            <textarea value={form.message} onChange={(e) => setForm((f) => ({ ...f, message: e.target.value }))} rows={3} required />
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
              <th>{t("adminAlertType")}</th>
              <th>{t("adminSeverity")}</th>
              <th>{t("adminMessage")}</th>
              <th>{t("adminEffectiveFrom")}</th>
              <th>{t("adminEffectiveTo")}</th>
              <th>{t("adminDistrict")}</th>
              <th>{t("adminState")}</th>
            </tr>
          </thead>
          <tbody>
            {data.map((a) => (
              <tr key={a.id}>
                <td>{a.alert_type}</td>
                <td><span style={{ color: severityColor(a.severity), fontWeight: 600 }}>{a.severity}</span></td>
                <td>{a.message}</td>
                <td>{a.effective_from}</td>
                <td>{a.effective_to || "\u2014"}</td>
                <td>{a.district || "\u2014"}</td>
                <td>{a.state || "\u2014"}</td>
              </tr>
            ))}
            {data.length === 0 && <tr><td colSpan={7}>{t("adminNoAlerts")}</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  )
}
