import React, { useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { request } from "./Tracking"

type Session = { api: string; token: string }
type Kpi = { label: string; value: number | string }

export function AdminOverview({ api, token, onOpenClaim }: Session & { onOpenClaim: (id: string) => void }) {
  const { t } = useTranslation()
  const [data, setData] = useState<Record<string, number | string>>()
  const [error, setError] = useState(false)
  const [refresh, setRefresh] = useState(0)

  useEffect(() => {
    let active = true
    setError(false)
    setData(undefined)
    request(api + "/admin/overview", token)
      .then((r) => r.json())
      .then((result) => { if (active) setData(result) })
      .catch(() => { if (active) setError(true) })
    return () => { active = false }
  }, [api, token, refresh])

  const kpis: Kpi[] = [
    { label: t("adminMandals"), value: data?.mandals ?? "--" },
    { label: t("adminMaos"), value: data?.maos ?? "--" },
    { label: t("adminVaas"), value: data?.vaas ?? "--" },
    { label: t("adminVillages"), value: data?.villages ?? "--" },
    { label: t("adminCoverageGaps"), value: data?.coverage_gaps ?? "--" },
    { label: t("adminClaimVolume"), value: data?.claim_volume ?? "--" },
    { label: t("adminPendingMao"), value: data?.pending_mao_review ?? "--" },
    { label: t("adminWaiting48h"), value: data?.waiting_48h ?? "--" },
    { label: t("adminEscalations"), value: data?.escalations ?? "--" },
  ]

  return (
    <div className="adminOverview">
      <div className="adminPageHead">
        <h2>{t("adminOverview")}</h2>
        <button onClick={() => setRefresh((v) => v + 1)}>{t("refresh")}</button>
      </div>

      {!data ? (
        <p role="status">{t(error ? "unavailable" : "loading")}</p>
      ) : (
        <>
          <div className="adminKpis">
            {kpis.map((k) => (
              <article key={k.label} className="adminKpi">
                <div className="adminKpiValue">{k.value}</div>
                <div className="adminKpiLabel">{k.label}</div>
              </article>
            ))}
          </div>

          <div className="adminTableWrap">
            <table className="adminTable">
              <thead>
                <tr>
                  <th>{t("adminMandal")}</th>
                  <th>{t("adminTotalClaims")}</th>
                  <th>{t("adminPendingMao")}</th>
                  <th>{t("adminWaiting48h")}</th>
                  <th>{t("adminCoverageGaps")}</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>{t("adminAllMandals")}</td>
                  <td>{data.claim_volume}</td>
                  <td>{data.pending_mao_review}</td>
                  <td>{data.waiting_48h}</td>
                  <td>{data.coverage_gaps}</td>
                  <td>
                    <button onClick={() => onOpenClaim("")}>{t("adminViewAll")}</button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  )
}
