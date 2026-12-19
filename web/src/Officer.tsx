import React, { useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { Queue, reason, request, type Session } from "./Tracking"

const dimensions = ["crop", "damage_type", "status"] as const
type Summary = { month: string; total: number } & Record<
  (typeof dimensions)[number],
  Record<string, number>
>

function Monthly({ api, token }: Session) {
  const { t } = useTranslation()
  const [month, setMonth] = useState(() =>
    new Date(Date.now() + 330 * 60000).toISOString().slice(0, 7),
  )
  const [report, setReport] = useState<Summary>()
  const [error, setError] = useState("")
  const url = api + "/reports/monthly"
  useEffect(() => {
    let active = true
    setReport(undefined)
    setError("")
    if (month)
      request(url + "?month=" + month, token)
        .then((r) => r.json())
        .then((data) => {
          if (active) setReport(data)
        })
        .catch((e) => {
          if (active) setError(reason(e))
        })
    return () => {
      active = false
    }
  }, [month, url, token])
  async function download() {
    try {
      const response = await request(url + ".csv?month=" + month, token)
      const link = document.createElement("a")
      link.href = URL.createObjectURL(await response.blob())
      link.download = "claims-" + month + ".csv"
      link.click()
      setTimeout(() => URL.revokeObjectURL(link.href), 1000)
    } catch (e) {
      setError(reason(e))
    }
  }
  return (
    <div className="monthly">
      <div className="line">
        <label>
          {t("month")}
          <input
            type="month"
            min="2000-01"
            max="2099-12"
            value={month}
            onChange={(e) => setMonth(e.target.value)}
          />
        </label>
        <button disabled={!report || report.month !== month} onClick={download}>
          {t("download")}
        </button>
      </div>
      {error && <p role="alert">{t(error)}</p>}
      {report && (
        <>
          <h2>
            {t("officerCount")} · {report.total}
          </h2>
          <div className="breakdowns">
            {dimensions.map((d) => (
              <article key={d}>
                <h3>{t(d)}</h3>
                {Object.entries(report[d])
                  .sort((a, b) => b[1] - a[1])
                  .map(([key, count]) => (
                    <div key={key}>
                      <div className="line">
                        <span>{d === "crop" ? key : t(key)}</span>
                        <b>{count}</b>
                      </div>
                      <div className="bar">
                        <div style={{ width: (100 * count) / report.total + "%" }} />
                      </div>
                    </div>
                  ))}
              </article>
            ))}
          </div>
        </>
      )}
    </div>
  )
}

export function Officer(props: Session) {
  const { t } = useTranslation()
  return <Queue {...props} monthly={<Monthly {...props} />} />
}
