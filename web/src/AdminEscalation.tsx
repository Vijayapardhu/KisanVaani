import React, { useCallback, useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { Plus, Search, RefreshCw } from "lucide-react"
import { request } from "./Tracking"

type Session = { api: string; token: string }

type RuleEntry = {
  id: number
  rule_name: string
  trigger_hours: number
  trigger_level: string
  active: boolean
  created_at: string
}

export function AdminEscalation({ api, token }: Session) {
  const { t } = useTranslation()
  const [data, setData] = useState<RuleEntry[]>([])
  const [error, setError] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [form, setForm] = useState<{
    rule_name: string
    trigger_hours: string
    trigger_level: string
  }>({ rule_name: "", trigger_hours: "", trigger_level: "mao" })
  const [creating, setCreating] = useState(false)

  const fetchRules = useCallback(() => {
    let active = true
    setError(false)
    setData([])
    request(api + "/admin/escalation-rules", token)
      .then((r) => r.json())
      .then((result) => { if (active) setData(result) })
      .catch(() => { if (active) setError(true) })
    return () => { active = false }
  }, [api, token, refresh])

  useEffect(() => { fetchRules() }, [fetchRules])

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!form.rule_name || !form.trigger_hours) return
    setCreating(true)
    try {
      const res = await fetch(api + "/admin/escalation-rules", {
        method: "POST",
        headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" },
        body: JSON.stringify({
          rule_name: form.rule_name,
          trigger_hours: parseInt(form.trigger_hours),
          trigger_level: form.trigger_level,
        }),
      })
      if (!res.ok) throw new Error("createFailed")
      setRefresh((v) => v + 1)
      setForm({ rule_name: "", trigger_hours: "", trigger_level: "mao" })
      setCreating(false)
    } catch {
      setCreating(false)
    }
  }

  return (
    <div className="adminRegistry">
      <div className="adminPageHead">
        <h2>{t("adminEscalation")}</h2>
        <button onClick={() => setRefresh((v) => v + 1)}><RefreshCw size={16} /> {t("refresh")}</button>
      </div>

      <form className="adminForm" onSubmit={handleCreate}>
        <h3>{t("adminAddEscalationRule")}</h3>
        <div className="adminFormGrid">
          <div className="adminField">
            <label>{t("adminRuleName")}</label>
            <input value={form.rule_name} onChange={(e) => setForm((f) => ({ ...f, rule_name: e.target.value }))} required />
          </div>
          <div className="adminField">
            <label>{t("adminTriggerHours")}</label>
            <input type="number" value={form.trigger_hours} onChange={(e) => setForm((f) => ({ ...f, trigger_hours: e.target.value }))} required />
          </div>
          <div className="adminField">
            <label>{t("adminTriggerLevel")}</label>
            <select value={form.trigger_level} onChange={(e) => setForm((f) => ({ ...f, trigger_level: e.target.value }))}>
              <option value="vaa">{t("adminVaa")}</option>
              <option value="mao">{t("adminMao")}</option>
              <option value="admin">{t("admin")}</option>
              <option value="department">{t("adminDepartment")}</option>
            </select>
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
              <th>{t("adminRuleName")}</th>
              <th>{t("adminTriggerHours")}</th>
              <th>{t("adminTriggerLevel")}</th>
              <th>{t("adminActive")}</th>
            </tr>
          </thead>
          <tbody>
            {data.map((r) => (
              <tr key={r.id}>
                <td>{r.rule_name}</td>
                <td>{r.trigger_hours}</td>
                <td>{r.trigger_level}</td>
                <td>{r.active ? t("adminYes") : t("adminNo")}</td>
              </tr>
            ))}
            {data.length === 0 && <tr><td colSpan={4}>{t("adminNoRules")}</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  )
}
