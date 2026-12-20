import React, { useCallback, useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { Plus, Search, RefreshCw } from "lucide-react"
import { request } from "./Tracking"

type Session = { api: string; token: string }

type Mandal = {
  mandal_code: string
  mandal_name: string
  district: string | null
  state: string | null
  active: boolean
  created_at: string
}

export function AdminMandals({ api, token }: Session) {
  const { t } = useTranslation()
  const [data, setData] = useState<Mandal[]>([])
  const [error, setError] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [form, setForm] = useState<{ mandal_code: string; mandal_name: string; district: string; state: string }>({
    mandal_code: "",
    mandal_name: "",
    district: "",
    state: "",
  })
  const [creating, setCreating] = useState(false)

  const fetchMandals = useCallback(() => {
    let active = true
    setError(false)
    setData([])
    request(api + "/admin/registry/mandals", token)
      .then((r) => r.json())
      .then((result) => { if (active) setData(result) })
      .catch(() => { if (active) setError(true) })
    return () => { active = false }
  }, [api, token, refresh])

  useEffect(fetchMandals, [fetchMandals])

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!form.mandal_code || !form.mandal_name) return
    setCreating(true)
    try {
      const res = await fetch(api + "/admin/registry/mandals", {
        method: "POST",
        headers: {
          Authorization: "Bearer " + token,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          mandal_code: form.mandal_code,
          mandal_name: form.mandal_name,
          district: form.district || undefined,
          state: form.state || undefined,
        }),
      })
      if (!res.ok) throw new Error("createFailed")
      setRefresh((v) => v + 1)
      setForm({ mandal_code: "", mandal_name: "", district: "", state: "" })
      setCreating(false)
    } catch {
      setError(true)
      setCreating(false)
    }
  }

  const handleToggle = async (m: Mandal) => {
    try {
      const response = await fetch(api + `/admin/registry/mandals/${encodeURIComponent(m.mandal_code)}`, {
        method: "DELETE",
        headers: { Authorization: "Bearer " + token },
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
        <h2>{t("adminMandals")}</h2>
        <button onClick={() => setRefresh((v) => v + 1)}><RefreshCw size={16} /> {t("refresh")}</button>
      </div>

      <form className="adminForm" onSubmit={handleCreate}>
        <h3>{t("adminAddMandal")}</h3>
        <div className="adminFormGrid">
          <div className="adminField">
            <label>{t("adminMandalCode")}</label>
            <input
              value={form.mandal_code}
              onChange={(e) => setForm((f) => ({ ...f, mandal_code: e.target.value }))}
              placeholder="e.g. MDL01"
              required
            />
          </div>
          <div className="adminField">
            <label>{t("adminMandalName")}</label>
            <input
              value={form.mandal_name}
              onChange={(e) => setForm((f) => ({ ...f, mandal_name: e.target.value }))}
              placeholder="e.g. Rampur Mandal"
              required
            />
          </div>
          <div className="adminField">
            <label>{t("adminDistrict")}</label>
            <input
              value={form.district}
              onChange={(e) => setForm((f) => ({ ...f, district: e.target.value }))}
            />
          </div>
          <div className="adminField">
            <label>{t("adminState")}</label>
            <input
              value={form.state}
              onChange={(e) => setForm((f) => ({ ...f, state: e.target.value }))}
            />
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
              <th>{t("adminMandalCode")}</th>
              <th>{t("adminMandalName")}</th>
              <th>{t("adminDistrict")}</th>
              <th>{t("adminState")}</th>
              <th>{t("adminActive")}</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {data.map((m) => (
              <tr key={m.mandal_code}>
                <td>{m.mandal_code}</td>
                <td>{m.mandal_name}</td>
                <td>{m.district || "\u2014"}</td>
                <td>{m.state || "\u2014"}</td>
                <td>{m.active ? t("adminYes") : t("adminNo")}</td>
                <td>
                  <button
                    onClick={() => handleToggle(m)}
                    className="adminBtnDanger"
                    disabled={!m.active}
                  >
                    {t("adminDeactivate")}
                  </button>
                </td>
              </tr>
            ))}
            {data.length === 0 && (
              <tr><td colSpan={6}>{t("adminNoMandals")}</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
