import {SortedSelect} from "./SortedSelect"
import {district, mandalName, MandalSelect} from "./District"
import React, { useCallback, useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { Plus, Search, RefreshCw, UserPlus } from "lucide-react"
import { request } from "./Tracking"

type Session = { api: string; token: string }

type Officer = {
  id: number
  username: string
  role: string
  name: string | null
  phone: string | null
  active: boolean
  scope_codes: string | null
  scope_type: string | null
  mandals: string[]
  appointments: {
    id: number
    mandal_code: string
    role_type: string
    start_date: string
    end_date: string | null
    active: boolean
    reason: string | null
    created_at: string
  }[]
}

export function AdminMaos({ api, token }: Session) {
  const { t } = useTranslation()
  const [data, setData] = useState<Officer[]>([])
  const [error, setError] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [form, setForm] = useState<{
    password: string; username: string; role: string; name: string; phone: string; scope_codes: string; scope_type: string
  }>({ password: "", username: "", role: "vaa", name: "", phone: "", scope_codes: "", scope_type: "" })
  const [creating, setCreating] = useState(false)

  const fetchOfficers = useCallback(() => {
    let active = true
    setError(false)
    setData([])
    request(api + "/admin/registry/officers", token)
      .then((r) => r.json())
      .then((result) => { if (active) setData(result.filter((o: Officer) => ["mao","vaa","officer"].includes(o.role))) })
      .catch(() => { if (active) setError(true) })
    return () => { active = false }
  }, [api, token, refresh])

  useEffect(fetchOfficers, [fetchOfficers])

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!form.username) return
    setCreating(true)
    try {
      const res = await fetch(api + "/admin/registry/officers", {
        method: "POST",
        headers: {
          Authorization: "Bearer " + token,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          username: form.username,
          password: form.password,
          role: form.role,
          name: form.name || undefined,
          phone: form.phone || undefined,
          scope_codes: JSON.stringify(form.scope_type==="district" ? district.map(m=>m.code) : [form.scope_codes]),
          scope_type: form.scope_type || undefined,
        }),
      })
      if (!res.ok) throw new Error("createFailed")
      setRefresh((v) => v + 1)
      setForm({ password: "", username: "", role: "vaa", name: "", phone: "", scope_codes: "", scope_type: "" })
      setCreating(false)
    } catch {
      setError(true)
      setCreating(false)
    }
  }

  const handleToggle = async (id: number, active: boolean) => {
    try {
      const response = await fetch(api + `/admin/registry/officers/${id}`, {
        method: "PATCH",
        headers: {
          Authorization: "Bearer " + token,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ active: !active }),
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
        <h2>{t("adminOfficers")}</h2>
        <button onClick={() => setRefresh((v) => v + 1)}><RefreshCw size={16} /> {t("refresh")}</button>
      </div>

      <form className="adminForm" onSubmit={handleCreate}>
        <h3>{t("adminAddOfficer")}</h3>
        <div className="adminFormGrid">
          <div className="adminField">
            <label>{t("adminUsername")}</label>
            <input
              value={form.username}
              onChange={(e) => setForm((f) => ({ ...f, username: e.target.value }))}
              placeholder="e.g. rao_mao"
              required
            />
          </div>
          <div className="adminField">
            <label htmlFor="officerPassword">{t("password")}</label>
            <input id="officerPassword" required type="password" autoComplete="new-password" minLength={8} maxLength={72}
              value={form.password} onChange={e => setForm(f => ({...f, password:e.target.value}))}/>
          </div>
          <div className="adminField">
            <label>{t("adminRole")}</label>
            <SortedSelect
              value={form.role}
              onChange={(e) => setForm((f) => ({ ...f, role: e.target.value, scope_type:"",scope_codes:"" }))}
            >
              <option value="mao">MAO</option>
              <option value="vaa">VAA</option>
              <option value="officer">Officer (legacy)</option>
            </SortedSelect>
          </div>
          <div className="adminField">
            <label>{t("adminName")}</label>
            <input
              value={form.name}
              onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
            />
          </div>
          <div className="adminField">
            <label>{t("adminPhone")}</label>
            <input
              value={form.phone}
              onChange={(e) => setForm((f) => ({ ...f, phone: e.target.value }))}
            />
          </div>
          <div className="adminField">
            <label>{t("adminScopeType")}</label>
            <SortedSelect required aria-label={t("adminScopeType")} value={form.scope_type}
              onChange={e=>setForm(f=>({...f,scope_type:e.target.value,scope_codes:""}))}>
              <option value="">{t("adminScopeType")}</option>
              <option value="mandal">{t("adminMandal")}</option>
              {form.role==="mao" && <option value="district">{t("adminDistrict")} · Kakinada</option>}
            </SortedSelect>
          </div>
          {form.scope_type==="mandal" && <div className="adminField">
            <label>{t("adminMandal")}</label>
            <MandalSelect required value={form.scope_codes} change={code=>setForm(f=>({...f,scope_codes:code}))}/>
          </div>}
          <button type="submit" disabled={creating} className="adminBtnPrimary">
            <UserPlus size={16} /> {creating ? t("adminCreating") : t("adminCreate")}
          </button>
        </div>
      </form>

      <div className="adminTableWrap">
        <table className="adminTable">
          <thead>
            <tr>
              <th>{t("adminUsername")}</th>
              <th>{t("adminRole")}</th>
              <th>{t("adminName")}</th>
              <th>{t("adminMandals")}</th>
              <th>{t("adminActive")}</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {data.map((o) => (
              <tr key={o.id}>
                <td>{o.username}</td>
                <td>{o.role}</td>
                <td>{o.name || "\u2014"}</td>
                <td>{o.mandals.length===district.length && district.every(m=>o.mandals.includes(m.code)) ? "Kakinada · 21 "+t("adminMandals") : o.mandals.map(mandalName).join(", ") || t("adminNone")}</td>
                <td>{o.active ? t("adminYes") : t("adminNo")}</td>
                <td>
                  <button
                    onClick={() => handleToggle(o.id, o.active)}
                    className="adminBtnDanger"
                  >
                    {o.active ? t("adminSuspend") : t("adminReactivate")}
                  </button>
                </td>
              </tr>
            ))}
            {data.length === 0 && (
              <tr><td colSpan={6}>{t("adminNoOfficers")}</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
