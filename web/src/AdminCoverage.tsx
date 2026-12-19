import React, { useCallback, useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { RefreshCw, MapPin, AlertCircle } from "lucide-react"
import { request } from "./Tracking"

type Session = { api: string; token: string }

type CoverageGap = { mandal: string; village: string }

export function AdminCoverage({ api, token }: Session) {
  const { t } = useTranslation()
  const [data, setData] = useState<CoverageGap[]>([])
  const [error, setError] = useState(false)
  const [refresh, setRefresh] = useState(0)

  const fetchCoverage = useCallback(() => {
    let active = true
    setError(false)
    setData([])
    request(api + "/mao/coverage", token)
      .then((r) => r.json())
      .then((result) => { if (active) setData(result) })
      .catch(() => { if (active) setError(true) })
    return () => { active = false }
  }, [api, token, refresh])

  useEffect(() => { fetchCoverage() }, [fetchCoverage])

  return (
    <div className="adminRegistry">
      <div className="adminPageHead">
        <h2>{t("adminCoverage")}</h2>
        <button onClick={() => setRefresh((v) => v + 1)}><RefreshCw size={16} /> {t("refresh")}</button>
      </div>

      <div className="adminStats">
        <span><b>{data.length}</b> {t("adminCoverageGaps")}</span>
      </div>

      {!data ? (
        <p role="status">{t(error ? "unavailable" : "loading")}</p>
      ) : data.length === 0 ? (
        <div className="adminEmpty">
          <AlertCircle size={48} />
          <p>{t("adminNoCoverageGaps")}</p>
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
              {data.map((g) => (
                <tr key={`${g.mandal}:${g.village}`}>
                  <td>{g.mandal}</td>
                  <td>{g.village}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
