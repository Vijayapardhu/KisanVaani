import React, { useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { request } from "./Tracking"

type Session = { api: string; token: string }
import { ArrowRight, Building2, Clock3, FileText, Flag, MapPin, RefreshCw, UserCheck, Users, MapPinned, ClipboardList } from "lucide-react"
import { loadNetwork } from "./AdminCoverage"

export function AdminOverview({ api, token, navigate }: Session & { navigate: (id: string) => void }) {
  const { t } = useTranslation()
  const [data, setData] = useState<Record<string, number | string>>()
  const [error, setError] = useState(false)
  const [refresh, setRefresh] = useState(0)

  useEffect(() => {
    let active = true
    setError(false)
    setData(undefined)
    Promise.all([request(api + "/admin/overview", token).then(r => r.json()), loadNetwork(api,token)])
      .then(([summary, network]) => ({...summary, villages:network.villages, mandals:network.mandals, coverage_gaps:network.gaps.length}))
      .then((result) => { if (active) setData(result) })
      .catch(() => { if (active) setError(true) })
    return () => { active = false }
  }, [api, token, refresh])

  function metric(key: string, label: string, page: string, Icon: typeof FileText) {
    return <button className="kvMetric" onClick={() => navigate(page)}>
      <Icon size={20}/><span>{t(label)}</span><b>{data?.[key] ?? "—"}</b><ArrowRight size={16}/>
    </button>
  }

  return <div className="adminOverview">
    <div className="adminPageHead">
      <h2>{t("adminOverview")}</h2>
      <button disabled={!data && !error} onClick={() => setRefresh(v => v+1)}><RefreshCw size={16}/>{t("refresh")}</button>
    </div>
    {!data ? <p role="status">{t(error ? "unavailable" : "loading")}</p> : <>
      <div className="kvSummary">
        <div className="kvTotal">
          <FileText size={24}/><span>{t("adminTotalClaims")}</span>
          <b>{data.claim_volume}</b>
          <button onClick={() => navigate("claims")}>{t("adminViewAll")} <ArrowRight size={17}/></button>
        </div>
        <div className="kvQueue">
          <h3>{t("adminQueue")}</h3>
          {metric("pending_mao_review","adminPendingMao","claims",ClipboardList)}
          {metric("waiting_48h","adminWaiting48h","reports",Clock3)}
          {metric("escalations","adminEscalations","command",Flag)}
        </div>
      </div>
      <h3>{t("adminNetwork")}</h3>
      <div className="kvNetwork">
        {metric("mandals","adminMandals","mandals",Building2)}
        {metric("villages","adminVillages","vaas",MapPinned)}
        {metric("maos","adminMaos","maos",UserCheck)}
        {metric("vaas","adminVaas","vaas",Users)}
        {metric("coverage_gaps","adminCoverageGaps","coverage",MapPin)}
      </div>
    </>}
  </div>
}
