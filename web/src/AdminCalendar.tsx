import React, { useCallback, useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { Plus, Search, RefreshCw } from "lucide-react"
import { request } from "./Tracking"

type Session = { api: string; token: string }

type CalendarEntry = {
  id: number
  crop?: string
  district?: string | null
  state?: string | null
  planting_start?: string | null
  planting_end?: string | null
  harvest_start?: string | null
  harvest_end?: string | null
  active: boolean
  created_at: string
}

type HolidayEntry = {
  id: number
  holiday_name: string
  holiday_date: string
  district?: string | null
  state?: string | null
  active: boolean
  created_at: string
}

export function AdminCalendar({ api, token }: Session) {
  const { t } = useTranslation()
  const [crops, setCrops] = useState<CalendarEntry[]>([])
  const [holidays, setHolidays] = useState<HolidayEntry[]>([])
  const [error, setError] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [tab, setTab] = useState<"crops" | "holidays">("crops")
  const [form, setForm] = useState<{
    crop: string
    district: string
    state: string
    planting_start: string
    planting_end: string
    harvest_start: string
    harvest_end: string
  }>({ crop: "", district: "", state: "", planting_start: "", planting_end: "", harvest_start: "", harvest_end: "" })
  const [creating, setCreating] = useState(false)

  const fetchCrops = useCallback(() => {
    let active = true
    setError(false)
    request(api + "/admin/calendar/crops", token)
      .then((r) => r.json())
      .then((result) => { if (active) setCrops(result) })
      .catch(() => { if (active) setError(true) })
    return () => { active = false }
  }, [api, token, refresh])

  const fetchHolidays = useCallback(() => {
    let active = true
    setError(false)
    request(api + "/admin/calendar/holidays", token)
      .then((r) => r.json())
      .then((result) => { if (active) setHolidays(result) })
      .catch(() => { if (active) setError(true) })
    return () => { active = false }
  }, [api, token, refresh])

  useEffect(() => { fetchCrops() }, [fetchCrops])
  useEffect(() => { fetchHolidays() }, [fetchHolidays])

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!form.crop) return
    setCreating(true)
    try {
      const res = await fetch(api + "/admin/calendar/crops", {
        method: "POST",
        headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" },
        body: JSON.stringify({
          crop: form.crop,
          district: form.district || undefined,
          state: form.state || undefined,
          planting_start: form.planting_start || undefined,
          planting_end: form.planting_end || undefined,
          harvest_start: form.harvest_start || undefined,
          harvest_end: form.harvest_end || undefined,
        }),
      })
      if (!res.ok) throw new Error("createFailed")
      setRefresh((v) => v + 1)
      setForm({ crop: "", district: "", state: "", planting_start: "", planting_end: "", harvest_start: "", harvest_end: "" })
      setCreating(false)
    } catch {
      setCreating(false)
    }
  }

  const handleCreateHoliday = async (e: React.FormEvent) => {
    e.preventDefault()
    setCreating(true)
    try {
      const res = await fetch(api + "/admin/calendar/holidays", {
        method: "POST",
        headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" },
        body: JSON.stringify(form),
      })
      if (!res.ok) throw new Error("createFailed")
      setRefresh((v) => v + 1)
      setCreating(false)
    } catch {
      setCreating(false)
    }
  }

  return (
    <div className="adminRegistry">
      <div className="adminPageHead">
        <h2>{t("adminCalendar")}</h2>
        <div className="adminTabs">
          <button className={`adminTab ${tab === "crops" ? "active" : ""}`} onClick={() => setTab("crops")}>
            {t("adminCrops")}
          </button>
          <button className={`adminTab ${tab === "holidays" ? "active" : ""}`} onClick={() => setTab("holidays")}>
            {t("adminHolidays")}
          </button>
        </div>
        <button onClick={() => setRefresh((v) => v + 1)}><RefreshCw size={16} /> {t("refresh")}</button>
      </div>

      {tab === "crops" ? (
        <>
          <form className="adminForm" onSubmit={handleCreate}>
            <h3>{t("adminAddCrop")}</h3>
            <div className="adminFormGrid">
              <div className="adminField">
                <label>{t("adminCrop")}</label>
                <input value={form.crop} onChange={(e) => setForm((f) => ({ ...f, crop: e.target.value }))} required />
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
                <label>{t("adminPlantingStart")}</label>
                <input type="month" value={form.planting_start} onChange={(e) => setForm((f) => ({ ...f, planting_start: e.target.value }))} />
              </div>
              <div className="adminField">
                <label>{t("adminPlantingEnd")}</label>
                <input type="month" value={form.planting_end} onChange={(e) => setForm((f) => ({ ...f, planting_end: e.target.value }))} />
              </div>
              <div className="adminField">
                <label>{t("adminHarvestStart")}</label>
                <input type="month" value={form.harvest_start} onChange={(e) => setForm((f) => ({ ...f, harvest_start: e.target.value }))} />
              </div>
              <div className="adminField">
                <label>{t("adminHarvestEnd")}</label>
                <input type="month" value={form.harvest_end} onChange={(e) => setForm((f) => ({ ...f, harvest_end: e.target.value }))} />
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
                  <th>{t("adminCrop")}</th>
                  <th>{t("adminDistrict")}</th>
                  <th>{t("adminState")}</th>
                  <th>{t("adminPlanting")}</th>
                  <th>{t("adminHarvest")}</th>
                  <th>{t("adminActive")}</th>
                </tr>
              </thead>
              <tbody>
                {crops.map((c) => (
                  <tr key={c.id}>
                    <td>{c.crop}</td>
                    <td>{c.district || "\u2014"}</td>
                    <td>{c.state || "\u2014"}</td>
                    <td>{c.planting_start || "\u2014"}</td>
                    <td>{c.harvest_start || "\u2014"}</td>
                    <td>{c.active ? t("adminYes") : t("adminNo")}</td>
                  </tr>
                ))}
                {crops.length === 0 && <tr><td colSpan={6}>{t("adminNoCrops")}</td></tr>}
              </tbody>
            </table>
          </div>
        </>
      ) : (
        <>
          <form className="adminForm" onSubmit={handleCreateHoliday}>
            <h3>{t("adminAddHoliday")}</h3>
            <div className="adminFormGrid">
              <div className="adminField">
                <label>{t("adminHolidayName")}</label>
                <input value={form.crop} onChange={(e) => setForm((f) => ({ ...f, crop: e.target.value }))} required />
              </div>
              <div className="adminField">
                <label>{t("adminHolidayDate")}</label>
                <input type="date" value={form.planting_start} onChange={(e) => setForm((f) => ({ ...f, planting_start: e.target.value }))} required />
              </div>
              <div className="adminField">
                <label>{t("adminDistrict")}</label>
                <input value={form.district} onChange={(e) => setForm((f) => ({ ...f, district: e.target.value }))} />
              </div>
              <div className="adminField">
                <label>{t("adminState")}</label>
                <input value={form.state} onChange={(e) => setForm((f) => ({ ...f, state: e.target.value }))} />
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
                  <th>{t("adminHolidayName")}</th>
                  <th>{t("adminHolidayDate")}</th>
                  <th>{t("adminDistrict")}</th>
                  <th>{t("adminState")}</th>
                  <th>{t("adminActive")}</th>
                </tr>
              </thead>
              <tbody>
                {holidays.map((h) => (
                  <tr key={h.id}>
                    <td>{h.holiday_name}</td>
                    <td>{h.holiday_date}</td>
                    <td>{h.district || "\u2014"}</td>
                    <td>{h.state || "\u2014"}</td>
                    <td>{h.active ? t("adminYes") : t("adminNo")}</td>
                  </tr>
                ))}
                {holidays.length === 0 && <tr><td colSpan={5}>{t("adminNoHolidays")}</td></tr>}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  )
}
