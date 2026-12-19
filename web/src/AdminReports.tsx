import React, { useCallback, useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { FileText, File, RefreshCw, BarChart3, Clock, TrendingUp } from "lucide-react"
import { request } from "./Tracking"

type Session = { api: string; token: string }

type ReportData = {
  generated_at: string
  total: number
  by_status: Record<string, number>
  by_crop: Record<string, number>
  by_damage: Record<string, number>
  by_village: Record<string, number>
  total_area_acres: number
  pending_mao_review: number
  waiting_48h: number
  escalations: number
  median_decision_hours: number | null
  p90_decision_hours: number | null
  decided: number
  undecided: number
  repeat_returns: number
  mandals: string[]
}

export function AdminReports({ api, token }: Session) {
  const { t } = useTranslation()
  const [data, setData] = useState<ReportData | undefined>()
  const [error, setError] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [fromDate, setFromDate] = useState("")
  const [toDate, setToDate] = useState("")
  const [mandal, setMandal] = useState("")

  const fetchReport = useCallback(() => {
    let active = true
    setError(false)
    const params = new URLSearchParams()
    if (fromDate) params.set("from_date", fromDate)
    if (toDate) params.set("to_date", toDate)
    if (mandal) params.set("mandal", mandal)
    request(api + "/admin/reports/summary?" + params.toString(), token)
      .then((r) => r.json())
      .then((result) => { if (active) setData(result) })
      .catch(() => { if (active) setError(true) })
    return () => { active = false }
  }, [api, token, fromDate, toDate, mandal, refresh])

  useEffect(() => { fetchReport() }, [fetchReport])

  const handleExport = async (fmt: "csv" | "pdf") => {
    const params = new URLSearchParams()
    if (fromDate) params.set("from_date", fromDate)
    if (toDate) params.set("to_date", toDate)
    if (mandal) params.set("mandal", mandal)
    try {
      const res = await fetch(api + `/admin/reports/summary.${fmt}?` + params.toString(), {
        headers: { Authorization: "Bearer " + token },
      })
      if (!res.ok) throw new Error("exportFailed")
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement("a")
      a.href = url
      a.download = `admin-report.${fmt}`
      a.click()
      URL.revokeObjectURL(url)
    } catch {
      // ignore
    }
  }

  return (
    <div className="adminReports">
      <div className="adminPageHead">
        <h2>{t("adminReports")}</h2>
        <div className="adminReportsBar">
          <div className="adminFilters">
            <input
              placeholder={t("adminFromDate")}
              type="date"
              value={fromDate}
              onChange={(e) => setFromDate(e.target.value)}
            />
            <input
              placeholder={t("adminToDate")}
              type="date"
              value={toDate}
              onChange={(e) => setToDate(e.target.value)}
            />
            <select value={mandal} onChange={(e) => setMandal(e.target.value)}>
              <option value="">{t("adminAllMandals")}</option>
              {(data?.mandals ?? []).map((m: string) => <option key={m} value={m}>{m}</option>)}
            </select>
            <button className="adminRefresh" onClick={() => setRefresh((v) => v + 1)}>
              <RefreshCw size={16} /> {t("adminRefresh")}
            </button>
          </div>
          <div className="adminExport">
            <button className="adminBtnOutline" onClick={() => handleExport("csv")}>
              <FileText size={16} /> {t("adminExportCSV")}
            </button>
            <button className="adminBtnOutline" onClick={() => handleExport("pdf")}>
              <File size={16} /> {t("adminExportPDF")}
            </button>
          </div>
        </div>
      </div>

      {!data ? (
        <p role="status">{t(error ? "unavailable" : "loading")}</p>
      ) : (
        <>
          <div className="adminKpis">
            <div className="adminKpi">
              <div className="adminKpiValue">{data.total}</div>
              <div className="adminKpiLabel">{t("adminTotalClaims")}</div>
            </div>
            <div className="adminKpi">
              <div className="adminKpiValue">{data.pending_mao_review}</div>
              <div className="adminKpiLabel">{t("adminPendingMao")}</div>
            </div>
            <div className="adminKpi">
              <div className="adminKpiValue">{data.waiting_48h}</div>
              <div className="adminKpiLabel">{t("adminWaiting48h")}</div>
            </div>
            <div className="adminKpi">
              <div className="adminKpiValue">{data.escalations}</div>
              <div className="adminKpiLabel">{t("adminEscalations")}</div>
            </div>
            <div className="adminKpi">
              <div className="adminKpiValue">{data.total_area_acres}</div>
              <div className="adminKpiLabel">{t("adminTotalArea")}</div>
            </div>
            <div className="adminKpi">
              <div className="adminKpiValue">{data.median_decision_hours ?? "\u2014"}</div>
              <div className="adminKpiLabel">{t("adminMedianDecisionHours")}</div>
            </div>
          </div>

          <div className="adminGrid">
            <section className="adminCard">
              <h3>{t("adminByStatus")}</h3>
              <table className="adminSmallTable">
                <tbody>
                  {Object.entries(data.by_status).map(([k, v]) => (
                    <tr key={k}>
                      <td>{k}</td>
                      <td>{v}</td>
                    </tr>
                  ))}
                  {Object.keys(data.by_status).length === 0 && <tr><td colSpan={2}>{t("adminNoData")}</td></tr>}
                </tbody>
              </table>
            </section>
            <section className="adminCard">
              <h3>{t("adminByCrop")}</h3>
              <table className="adminSmallTable">
                <tbody>
                  {Object.entries(data.by_crop).map(([k, v]) => (
                    <tr key={k}>
                      <td>{k}</td>
                      <td>{v}</td>
                    </tr>
                  ))}
                  {Object.keys(data.by_crop).length === 0 && <tr><td colSpan={2}>{t("adminNoData")}</td></tr>}
                </tbody>
              </table>
            </section>
            <section className="adminCard">
              <h3>{t("adminByDamage")}</h3>
              <table className="adminSmallTable">
                <tbody>
                  {Object.entries(data.by_damage).map(([k, v]) => (
                    <tr key={k}>
                      <td>{k}</td>
                      <td>{v}</td>
                    </tr>
                  ))}
                  {Object.keys(data.by_damage).length === 0 && <tr><td colSpan={2}>{t("adminNoData")}</td></tr>}
                </tbody>
              </table>
            </section>
            <section className="adminCard">
              <h3>{t("adminByVillage")}</h3>
              <table className="adminSmallTable">
                <tbody>
                  {Object.entries(data.by_village).slice(0, 10).map(([k, v]) => (
                    <tr key={k}>
                      <td>{k}</td>
                      <td>{v}</td>
                    </tr>
                  ))}
                  {Object.keys(data.by_village).length === 0 && <tr><td colSpan={2}>{t("adminNoData")}</td></tr>}
                </tbody>
              </table>
            </section>
          </div>

          <div className="adminCard">
            <h3>{t("adminReviewIndicators")}</h3>
            <div className="adminStats">
              <span><b>{data.decided}</b> {t("adminDecided")}</span>
              <span><b>{data.undecided}</b> {t("adminUndecided")}</span>
              <span><b>{data.repeat_returns}</b> {t("adminRepeatReturns")}</span>
              <span>{data.median_decision_hours != null ? `${data.median_decision_hours}h` : "\u2014"} {t("adminMedian")}</span>
              <span>{data.p90_decision_hours != null ? `${data.p90_decision_hours}h` : "\u2014"} {t("adminP90")}</span>
            </div>
          </div>

          <div className="adminMapNote">
            {t("adminGeneratedAt", { at: data.generated_at })}
          </div>
        </>
      )}
    </div>
  )
}
