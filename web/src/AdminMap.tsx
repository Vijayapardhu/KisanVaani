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

  const bounds = points.reduce((b: number[], p: {lon:number; lat:number}) => [
    Math.min(b[0], p.lon), Math.max(b[1], p.lon),
    Math.min(b[2], p.lat), Math.max(b[3], p.lat),
  ], [Infinity, -Infinity, Infinity, -Infinity])
  const [west, east, south, north] = bounds
  const scale = Math.min(92 / Math.max(east - west, .001), 52 / Math.max(north - south, .001))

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
            {!points.length && <p>{t("noMapData")}</p>}
            <svg className="adminMapSvg" viewBox="0 0 100 60" preserveAspectRatio="xMidYMid meet">
              <defs>
                <circle id="adminPoint" cx="0" cy="0" r="1" fill="#b91c1c" />
              </defs>
              {points.map((p: any) => (
                <g key={p.id} role="button" tabIndex={0} aria-label={p.id} style={{cursor:"pointer"}}
                  onClick={() => onOpenClaim(p.id)}
                  onKeyDown={event => {
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault()
                      onOpenClaim(p.id)
                    }
                  }}>
                  <title>{`${p.id} \u00b7 ${p.village} \u00b7 ${p.status}`}</title>
                  <use
                    href="#adminPoint"
                    x={50 + (p.lon - (west + east) / 2) * scale}
                    y={30 - (p.lat - (south + north) / 2) * scale}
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
