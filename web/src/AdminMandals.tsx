import {district, LocationFields} from "./District"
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
  const [mandal, setMandal] = useState("")
  const [village, setVillage] = useState("")
  const visible = data.filter(m=>!mandal || m.mandal_code===mandal)
  const villages = district.filter(m=>m.code===mandal).flatMap(m=>m.villages).filter(v=>!village || v.code===village)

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

  const handleToggle = async (m: Mandal) => {
    if (!window.confirm(t("adminDeactivate")+" · "+m.mandal_name+"?")) return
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

      <div className="adminForm">
        <div className="adminFormGrid">
          <LocationFields mandal={mandal} village={village} change={(m,v)=>{setMandal(m);setVillage(v)}}/>
        </div>
        {mandal && <><h3>{t("adminVillages")} · {villages.length}</h3>
          <div className="kvVillageList">{villages.map(v=><button key={v.code} onClick={()=>setVillage(v.code)}>{v.name} · {v.code}</button>)}</div></>}
      </div>

      <div className="adminTableWrap">
        <table className="adminTable">
          <thead>
            <tr>
              <th>{t("adminMandalCode")}</th>
              <th>{t("adminMandalName")}</th>
              <th>{t("adminVillages")}</th>
              <th>{t("adminDistrict")}</th>
              <th>{t("adminState")}</th>
              <th>{t("adminActive")}</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {visible.map((m) => (
              <tr key={m.mandal_code}>
                <td>{m.mandal_code}</td>
                <td>{m.mandal_name}</td>
                <td><button onClick={()=>{setMandal(m.mandal_code);setVillage("")}}>{district.find(x=>x.code===m.mandal_code)?.villages.length ?? "—"} {t("adminVillages")}</button></td>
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
            {visible.length === 0 && (
              <tr><td colSpan={7}>{t("adminNoMandals")}</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
