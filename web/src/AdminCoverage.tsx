import {mandalName, MandalSelect} from "./District"
import React, { useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { RefreshCw, AlertCircle } from "lucide-react"
import { request } from "./Tracking"

type Session = { api: string; token: string }

type CoverageGap = { code:string; mandal: string; village: string }

export async function loadNetwork(api: string, token: string) {
  const get = (path: string) => request(api + "/admin/registry/" + path, token).then(r => r.json())
  const [villages, assignments, mandals] = await Promise.all([
    get("villages"), get("vaa/assignments"), get("mandals")
  ])
  const today = new Date().toLocaleDateString("sv-SE", {timeZone: "Asia/Kolkata"})
  const covered = new Set(assignments.filter((a: {active:boolean; start_date:string; end_date:string|null}) =>
    a.active && a.start_date <= today && (!a.end_date || today <= a.end_date)
  ).map((a: {village_key:string}) => a.village_key))
  const gaps: CoverageGap[] = villages
    .filter((v: {village_key:string}) => !covered.has(v.village_key))
    .map((v: {mandal_code:string; village_name:string; village_key:string}) => ({code:v.village_key,mandal:v.mandal_code || "—", village:v.village_name}))
  return { gaps, villages: villages.length, mandals: mandals.length }
}

export function AdminCoverage({ api, token }: Session) {
  const { t } = useTranslation()
  const [data, setData] = useState<Awaited<ReturnType<typeof loadNetwork>>>()
  const [mandal,setMandal]=useState("")
  const gaps=data?.gaps.filter(g=>!mandal || g.mandal===mandal) ?? []
  const [error, setError] = useState(false)
  const [refresh, setRefresh] = useState(0)

  useEffect(() => {
    let active = true
    setError(false)
    setData(undefined)
    loadNetwork(api, token)
      .then((result) => { if (active) setData(result) })
      .catch(() => { if (active) setError(true) })
    return () => { active = false }
  }, [api, token, refresh])



  return (
    <div className="adminRegistry">
      <div className="adminPageHead">
        <h2>{t("adminCoverage")}</h2>
        <button onClick={() => setRefresh((v) => v + 1)}><RefreshCw size={16} /> {t("refresh")}</button>
      </div>

      <div className="adminStats">
        <MandalSelect value={mandal} change={setMandal}/>
        <span><b>{data ? gaps.length : "—"}</b> {t("adminCoverageGaps")}</span>
      </div>

      {!data ? (
        <p role="status">{t(error ? "unavailable" : "loading")}</p>
      ) : gaps.length === 0 ? (
        <div className="adminEmpty">
          <AlertCircle size={48} />
          <p>{t(data.villages ? "adminNoCoverageGaps" : "adminNoVillages")}</p>
        </div>
      ) : (
        <div className="adminTableWrap">
          <table className="adminTable">
            <thead>
              <tr>
                <th>{t("adminMandal")}</th>
                <th>{t("adminVillage")}</th>
              </tr>
            </thead>
            <tbody>
              {gaps.map((g) => (
                <tr key={g.code}>
                  <td>{mandalName(g.mandal)}</td>
                  <td>{g.village} · {g.code}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
