import React, { useCallback, useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { request } from "./Tracking"

type Session = { api: string; token: string }

export function AdminMap({ api, token, onOpenClaim }: Session & { onOpenClaim: (id: string) => void }) {
  const { t } = useTranslation()
  const [data, setData] = useState<any>()
  const [error, setError] = useState(false)
  const [refresh, setRefresh] = useState(0)

  useEffect(() => {
    let active = true
    setError(false)
    setData(undefined)
    request(api + "/admin/map", token)
      .then((r) => r.json())
      .then((result) => { if (active) setData(result) })
      .catch(() => { if (active) setError(true) })
    return () => { active = false }
  }, [api, token, refresh])

  const clusters = data?.clusters ?? []
  const points = data?.points ?? []

  return (
    <div className="adminMap">
      <div className="adminPageHead">
        <h2>{t("adminMapTitle")}</h2>
        <button onClick={() => setRefresh((v) => v + 1)}>{t("refresh")}</button>
      </div>

      {!data ? (
        <p role="status">{t(error ? "unavailable" : "loading")}</p>
      ) : (
        <>
          <div className="adminMapLegend">
            <span><b>{data.total}</b> {t("adminTotalClaims")}</span>
            {clusters.map((c: any) => (
              <span key={c.mandal} className="adminMapCluster">
                <b>{c.mandal}</b> {c.total}
              </span>
            ))}
          </div>
          <div className="adminMapWrap">
            <svg className="adminMapSvg" viewBox="0 0 100 60" preserveAspectRatio="none">
              <defs>
                <circle id="adminPoint" cx="0" cy="0" r="2" fill="#b91c1c" />
              </defs>
              {points.map((p: any) => (
                <g key={p.id}>
                  <title>{`${p.id} \u00b7 ${p.village} \u00b7 ${p.status}`}</title>
                  <use
                    href="#adminPoint"
                    x={((p.lon + 80) / 160) * 100}
                    y={((30 - p.lat) / 60) * 60}
                  />
                </g>
              ))}
            </svg>
          </div>
          <div className="adminMapNote">
            {t("adminMapNote")}
          </div>
        </>
      )}
    </div>
  )
}
