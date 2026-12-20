import {SortedSelect} from "./SortedSelect"
import {mandalName, MandalSelect} from "./District"
import React, { useCallback, useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { Plus, Search, RefreshCw, UserPlus, Loader2 } from "lucide-react"
import { request } from "./Tracking"

type Session = { api: string; token: string }

type VaaAssignment = {
  id: number
  user_id: number
  village_key: string
  mandal_code: string | null
  start_date: string
  end_date: string | null
  active: boolean
  reason: string | null
  created_at: string
}

type Officer = { id: number; username: string; name: string | null }
type Village = { mandal_code: string; village_key: string; village_name: string }

export function AdminVaas({ api, token }: Session) {
  const { t } = useTranslation()
  const [assignments, setAssignments] = useState<VaaAssignment[]>([])
  const [officers, setOfficers] = useState<Officer[]>([])
  const [villages, setVillages] = useState<Village[]>([])
  const [error, setError] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [previewing, setPreviewing] = useState(false)
  const [previews, setPreviews] = useState<any[]>([])
  const [form, setForm] = useState<{
    user_id: string; village_key: string; mandal_code: string; start_date: string; end_date: string; reason: string
  }>({ user_id: "", village_key: "", mandal_code: "", start_date: new Date().toLocaleDateString("sv-SE",{timeZone:"Asia/Kolkata"}), end_date: "", reason: "" })
  const [creating, setCreating] = useState(false)

  const fetchAll = useCallback(() => {
    let active = true
    setError(false)
    Promise.all([
      request(api + "/admin/registry/vaa/assignments", token).then((r) => r.json()),
      request(api + "/admin/registry/officers", token).then((r) => r.json()),
      request(api + "/admin/registry/villages", token).then((r) => r.json()),
    ])
      .then(([a, o, v]) => {
        if (active) {
          setAssignments(a)
          setOfficers(o.filter((x: any) => x.role === "vaa"))
          setVillages(v.sort((a:Village,b:Village)=>a.village_name.localeCompare(b.village_name)))
        }
      })
      .catch(() => { if (active) setError(true) })
    return () => { active = false }
  }, [api, token, refresh])

  useEffect(fetchAll, [fetchAll])

  const handlePreview = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!form.user_id || !form.village_key || !form.start_date) return
    setError(false)
    setPreviewing(true)
    try {
      const res = await fetch(api + "/admin/registry/vaa/assignments/preview", {
        method: "POST",
        headers: {
          Authorization: "Bearer " + token,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          client_id: "preview-" + Date.now(),
          changes: [{
            user_id: parseInt(form.user_id),
            village_key: form.village_key,
            mandal_code: form.mandal_code || undefined,
            start_date: form.start_date,
            end_date: form.end_date || undefined,
            reason: form.reason || undefined,
          }],
        }),
      })
      if (!res.ok) throw new Error("previewFailed")
      const result = await res.json()
      setPreviews(result)
    } catch {
      setError(true)
      setPreviews([])
    } finally {
      setPreviewing(false)
    }
  }

  const handleConfirm = async () => {
    if (!form.user_id || !form.village_key || !form.start_date) return
    setCreating(true)
    try {
      const res = await fetch(api + "/admin/registry/vaa/assignments/confirm", {
        method: "POST",
        headers: {
          Authorization: "Bearer " + token,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          client_id: "confirm-" + Date.now(),
          changes: [{
            user_id: parseInt(form.user_id),
            village_key: form.village_key,
            mandal_code: form.mandal_code || undefined,
            start_date: form.start_date,
            end_date: form.end_date || undefined,
            reason: form.reason || undefined,
          }],
        }),
      })
      if (!res.ok) throw new Error("confirmFailed")
      setRefresh((v) => v + 1)
      setForm({ user_id: "", village_key: "", mandal_code: "", start_date: new Date().toLocaleDateString("sv-SE",{timeZone:"Asia/Kolkata"}), end_date: "", reason: "" })
      setPreviews([])
      setCreating(false)
    } catch {
      setError(true)
      setCreating(false)
    }
  }

  return (
    <div className="adminRegistry">
      {error && <p role="alert">{t("unavailable")}</p>}
      <div className="adminPageHead">
        <h2>{t("adminVaas")}</h2>
        <button onClick={() => setRefresh((v) => v + 1)}><RefreshCw size={16} /> {t("refresh")}</button>
      </div>

      <form onChange={()=>setPreviews([])} className="adminForm" onSubmit={handlePreview}>
        <h3>{t("adminAssignVaa")}</h3>
        <div className="adminFormGrid">
          <div className="adminField">
            <label>{t("adminVaa")}</label>
            <SortedSelect
              value={form.user_id}
              onChange={(e) => setForm((f) => ({ ...f, user_id: e.target.value }))}
              required
            >
              <option value="">{t("adminSelectVaa")}</option>
              {officers.map((o) => (
                <option key={o.id} value={String(o.id)}>
                  {o.name || o.username}
                </option>
              ))}
            </SortedSelect>
          </div>
          <div className="adminField">
            <label>{t("adminMandal")}</label>
            <MandalSelect value={form.mandal_code} change={code=>setForm(f=>({...f,mandal_code:code,village_key:""}))}/>
          </div>
          <div className="adminField">
            <label>{t("adminVillage")}</label>
            <SortedSelect required aria-label={t("adminVillage")} value={form.village_key}
              onChange={e=>{const key=e.target.value;setForm(f=>({...f,village_key:key,mandal_code:villages.find(v=>v.village_key===key)?.mandal_code || f.mandal_code}))}}>
              <option value="">{t("adminSelectVillage")}</option>
              {villages.filter(v=>!form.mandal_code || v.mandal_code===form.mandal_code).map(v=>
                <option key={v.village_key} value={v.village_key}>{v.village_name} · {mandalName(v.mandal_code)} · {v.village_key}</option>)}
            </SortedSelect>
          </div>
          <div className="adminField">
            <label>{t("adminStartDate")}</label>
            <input type="date"
              value={form.start_date}
              onChange={(e) => setForm((f) => ({ ...f, start_date: e.target.value }))}
              required
            />
          </div>
          <div className="adminField">
            <label>{t("adminEndDate")}</label>
            <input type="date" min={form.start_date}
              value={form.end_date}
              onChange={(e) => setForm((f) => ({ ...f, end_date: e.target.value }))}
            />
          </div>
          <div className="adminField">
            <label>{t("adminReason")}</label>
            <SortedSelect aria-label={t("adminReason")} value={form.reason} onChange={e=>setForm(f=>({...f,reason:e.target.value}))}>
              <option value="">{t("adminNone")}</option>
              {["Initial assignment","Vacancy","Transfer","Temporary coverage","Workload balancing","Boundary update"].map(r=><option key={r}>{r}</option>)}
            </SortedSelect>
          </div>
          <button type="submit" disabled={previewing} className="adminBtnPrimary">
            {previewing ? <Loader2 size={16} /> : <Plus size={16} />}
            {previewing ? t("adminPreviewing") : t("adminPreview")}
          </button>
        </div>
      </form>

      {previews.length > 0 && (
        <div className="adminPreview">
          <h4>{t("adminPreviewChanges")}</h4>
          {previews.map((p: any, i: number) => (
            <div key={i} className={`adminPreviewCard ${p.conflicting ? "adminPreviewConflict" : ""}`}>
              <p><b>{t("adminVillage")}:</b> {p.village_name} ({p.village_key})</p>
              <p><b>{t("adminCurrentOwner")}:</b> {p.current_owner || t("adminNone")}</p>
              <p><b>{t("adminProposedOwner")}:</b> {p.proposed_owner}</p>
              <p><b>{t("adminWorkloadBefore")}:</b> {p.workload_before}</p>
              {p.conflicting && <span className="adminConflictBadge">{t("adminConflict")}</span>}
            </div>
          ))}
          {!previews.some((p: any) => p.conflicting) && (
            <button onClick={handleConfirm} className="adminBtnPrimary">
              <UserPlus size={16} /> {t("adminConfirm")}
            </button>
          )}
        </div>
      )}

      <div className="adminTableWrap">
        <table className="adminTable">
          <thead>
            <tr>
              <th>{t("adminVaa")}</th>
              <th>{t("adminVillage")}</th>
              <th>{t("adminMandalLgd")}</th>
              <th>{t("adminStartDate")}</th>
              <th>{t("adminEndDate")}</th>
              <th>{t("adminActive")}</th>
            </tr>
          </thead>
          <tbody>
            {assignments.map((a) => {
              const officer = officers.find((o) => o.id === a.user_id)
              const village = villages.find((v) => v.village_key === a.village_key)
              return (
                <tr key={a.id}>
                  <td>{officer?.name || officer?.username || a.user_id}</td>
                  <td>{village?.village_name || a.village_key}</td>
                  <td>{mandalName(a.mandal_code || "") || "\u2014"}</td>
                  <td>{a.start_date}</td>
                  <td>{a.end_date || "\u2014"}</td>
                  <td>{a.active ? t("adminYes") : t("adminNo")}</td>
                </tr>
              )
            })}
            {assignments.length === 0 && (
              <tr><td colSpan={6}>{t("adminNoAssignments")}</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
