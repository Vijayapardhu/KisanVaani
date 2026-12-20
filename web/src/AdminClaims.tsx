import {SortedSelect} from "./SortedSelect"
import {district, mandalName, MandalSelect} from "./District"
import React, { useCallback, useEffect, useMemo, useState } from "react"
import { useTranslation } from "react-i18next"
import { Search, Filter, Calendar, ChevronLeft, ChevronRight } from "lucide-react"
import { request } from "./Tracking"

type Session = { api: string; token: string }
type Row = {
  id: string
  village: string
  village_key: string
  mandal_lgd: string | null
  crop: string
  damage_type: string
  loss_date: string
  status: string
  assigned_vaa_id: number | null
  owner: string | null
  hours: number | null
  delayed: boolean
  point: number[] | null
  source: string
}

export function AdminClaims({ api, token, onOpenClaim }: Session & { onOpenClaim: (id: string) => void }) {
  const { t } = useTranslation()
  const [data, setData] = useState<any>()
  const [error, setError] = useState(false)
  const [page, setPage] = useState(1)
  const [filters, setFilters] = useState({
    mandal: "",
    village: "",
    crop: "",
    damage: "",
    status: "",
    q: "",
  })
  const [version, setVersion] = useState(0)

  const fetchClaims = useCallback(() => {
    let active = true
    setError(false)
    setData(undefined)
    const params = new URLSearchParams()
    params.set("page", String(page))
    if (filters.mandal) params.set("mandal", filters.mandal)
    const village = district.find(m=>m.code===filters.mandal)?.villages.find(v=>v.code===filters.village)
    if (village) params.set("village", village.name.toLowerCase().trim().replace(/\s+/g," "))
    if (filters.crop) params.set("crop", filters.crop)
    if (filters.damage) params.set("damage", filters.damage)
    if (filters.status) params.set("status", filters.status)
    if (filters.q) params.set("q", filters.q)
    request(api + "/admin/claims?" + params.toString(), token)
      .then((r) => r.json())
      .then((result) => { if (active) setData(result) })
      .catch(() => { if (active) setError(true) })
    return () => { active = false }
  }, [api, token, page, filters])

  useEffect(() => {
    return fetchClaims()
  }, [fetchClaims, version])

  const totalPages = data?.pages ?? 1
  const items = data?.items ?? []

  return (
    <div className="adminClaims">
      <div className="adminPageHead">
        <h2>{t("adminClaims")}</h2>
        <div className="adminClaimsBar">
          <div className="adminSearch">
            <Search size={16} />
            <input
              placeholder={t("adminSearchClaims")}
              maxLength={100} value={filters.q}
              onChange={(e) => { setPage(1); setFilters((f) => ({ ...f, q: e.target.value })) }}
            />
          </div>
          <div className="adminFilters">
            <MandalSelect value={filters.mandal} extra={data?.mandals} change={mandal=>{setPage(1);setFilters(f=>({...f,mandal,village:""}))}}/>
            <SortedSelect aria-label={t("adminVillage")} value={filters.village} onChange={e=>{
              const village=e.target.value
              setPage(1)
              setFilters(f=>({...f,village,mandal:district.find(m=>m.villages.some(v=>v.code===village))?.code || f.mandal}))
            }}>
              <option value="">{t("adminSelectVillage")}</option>
              {district.filter(m=>!filters.mandal || m.code===filters.mandal).map(m=>
                <optgroup key={m.code} label={m.name}>{m.villages.map(v=>
                  <option key={v.code} value={v.code}>{v.name} · {v.code}</option>)}</optgroup>)}
            </SortedSelect>
            <SortedSelect value={filters.status} onChange={(e) => { setPage(1); setFilters((f) => ({ ...f, status: e.target.value })) }}>
              <option value="">{t("adminAllStatus")}</option>
              {(data?.options?.statuses ?? []).map((s: string) => <option key={s} value={s}>{t(s)}</option>)}
            </SortedSelect>
            <SortedSelect value={filters.crop} onChange={(e) => { setPage(1); setFilters((f) => ({ ...f, crop: e.target.value })) }}>
              <option value="">{t("adminAllCrops")}</option>
              {(data?.options?.crops ?? []).map((c: string) => <option key={c} value={c}>{c}</option>)}
            </SortedSelect>
            <button aria-label={t("refresh")} className="adminRefresh" onClick={() => setVersion((v) => v + 1)}>
              <Filter size={18} />
            </button>
          </div>
        </div>
      </div>

      {!data ? (
        <p role="status">{t(error ? "unavailable" : "loading")}</p>
      ) : items.length === 0 ? (
        <p>{t("opEmpty")}</p>
      ) : (
        <>
          <div className="adminStats">
            <span><b>{data.stats.total}</b> {t("adminTotalClaims")}</span>
            <span><b>{data.stats.farmers}</b> {t("adminFarmers")}</span>
            <span><b>{data.stats.waiting}</b> {t("adminWaiting48h")}</span>
            <span><b>{data.stats.unresolved}</b> {t("adminUnresolved")}</span>
          </div>
          <div className="adminTableWrap">
            <table className="adminTable">
              <thead>
                <tr>
                  <th>{t("adminClaimId")}</th>
                  <th>{t("adminVillage")}</th>
                  <th>{t("adminMandalLgd")}</th>
                  <th>{t("adminCrop")}</th>
                  <th>{t("adminStatus")}</th>
                  <th>{t("adminOwner")}</th>
                  <th>{t("adminDelay")}</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {items.map((r: Row) => (
                  <tr key={r.id} onClick={() => onOpenClaim(r.id)}>
                    <td>{r.id}</td>
                    <td>{r.village}</td>
                    <td>{mandalName(r.mandal_lgd || "") || t("adminUnrouted")}</td>
                    <td>{r.crop}</td>
                    <td><span className={`adminStatus adminStatus_${r.status.replace(/ /g, "_")}`}>{t(r.status)}</span></td>
                    <td>{r.owner || t("adminUnassigned")}</td>
                    <td>
                      {r.delayed ? <span className="adminOverdue">{t("adminWaiting48h")}</span> : r.hours != null ? `${r.hours}h` : "\u2014"}
                    </td>
                    <td>
                      <button className="adminOpen" onClick={(e) => { e.stopPropagation(); onOpenClaim(r.id) }}>{t("adminOpen")}</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="adminPagination">
            <button disabled={page <= 1} onClick={() => setPage((p) => p - 1)}><ChevronLeft size={16} /></button>
            <span>{t("adminPage", { page, total: totalPages })}</span>
            <button disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)}><ChevronRight size={16} /></button>
          </div>
        </>
      )}
    </div>
  )
}
