import React, { useCallback, useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { ArrowLeft, Clock, FileText, User, MapPin, Flag, Image } from "lucide-react"
import { request } from "./Tracking"

type Session = { api: string; token: string }

export function AdminClaimDetail({ api, token, id, onBack }: Session & { id: string; onBack: () => void }) {
  const { t } = useTranslation()
  const [data, setData] = useState<any>()
  const [error, setError] = useState(false)
  const [refresh, setRefresh] = useState(0)

  useEffect(() => {
    if (!id) return
    let active = true
    setError(false)
    setData(undefined)
    request(api + "/admin/claims/" + encodeURIComponent(id), token)
      .then((r) => r.json())
      .then((result) => { if (active) setData(result) })
      .catch(() => { if (active) setError(true) })
    return () => { active = false }
  }, [api, token, id, refresh])

  const statusLabel = (s: string) => {
    const map: Record<string, string> = {
      submitted: t("adminStatus_submitted"),
      under_review: t("adminStatus_under_review"),
      vaa_review: t("adminStatus_vaa_review"),
      mao_review: t("adminStatus_maa_review"),
      returned_to_vaa: t("adminStatus_returned_to_vaa"),
      verified: t("adminStatus_verified"),
      approved: t("adminStatus_approved"),
      rejected: t("adminStatus_rejected"),
      settled: t("adminStatus_settled"),
      withdrawn: t("adminStatus_withdrawn"),
    }
    return map[s] || s
  }

  if (!data) {
    return <p role="status">{t(error ? "unavailable" : "loading")}</p>
  }

  return (
    <div className="adminDetail">
      <div className="adminPageHead">
        <button className="adminBack" onClick={onBack}>
          <ArrowLeft size={18} /> {t("adminBackToClaims")}
        </button>
        <h2>{data.id}</h2>
        <span className={`adminStatus adminStatus_${data.status.replace(/ /g, "_")}`}>{statusLabel(data.status)}</span>
      </div>

      <div className="adminDetailGrid">
        <section className="adminCard">
          <h3>{t("adminFarmer")}</h3>
          <p><b>{data.farmer || t("adminNotShared")}</b></p>
          <p>{data.phone ? <span title={data.phone}>{t("adminMobile")} {data.phone}</span> : t("adminNotShared")}</p>
          <p>{t("adminVillage")} {data.village}</p>
          <p>{t("adminSurveyNo")} {data.survey_no}</p>
          <p>{t("adminCrop")} {data.crop} \u00b7 {t("adminDamage")} {data.damage_type}</p>
          <p>{t("adminArea")} {data.area_acres} acres</p>
          <p>{t("adminLossDate")} {data.loss_date}</p>
          <p>{t("adminDeadline")} {data.deadline_at || "\u2014"}</p>
          <p>{t("adminMandalLgd")} {data.mandal_lgd || t("adminUnrouted")}</p>
        </section>

        <section className="adminCard">
          <h3>{t("adminTimeline")}</h3>
          {(data.timeline ?? []).map((e: any, i: number) => (
            <article key={i} className="adminTimelineItem">
              <span className="adminTimelineAt">{e.at}</span>
              <span className="adminTimelineActor">{e.actor || t("adminUnknown")}</span>
              <span className="adminTimelineStatus">{statusLabel(e.status)}</span>
            </article>
          ))}
          {data.timeline?.length === 0 && <p>{t("adminNoTimeline")}</p>}
        </section>

        <section className="adminCard">
          <h3>{t("adminEvents")}</h3>
          {(data.events ?? []).map((e: any, i: number) => (
            <article key={i} className="adminTimelineItem">
              <span className="adminTimelineAt">{e.at}</span>
              <span className="adminTimelineActor">{e.actor || t("adminUnknown")}</span>
              <span>{e.to_status}</span>
              {e.reason && <span className="adminTimelineReason">{e.reason}</span>}
            </article>
          ))}
          {data.events?.length === 0 && <p>{t("adminNoEvents")}</p>}
        </section>

        <section className="adminCard">
          <h3>{t("adminEvidence")}</h3>
          {(data.evidence ?? []).map((e: any, i: number) => (
            <article key={i} className="adminEvidenceItem">
              <span className="adminEvidenceLabel">{t("adminPhoto")} {e.id}</span>
              <span>{e.label} \u00b7 {(e.confidence * 100).toFixed(0)}%</span>
              <span>{e.source}</span>
              <span>{e.accuracy_m != null ? e.accuracy_m.toFixed(1) + " m" : "\u2014"}</span>
            </article>
          ))}
          {data.evidence?.length === 0 && <p>{t("adminNoEvidence")}</p>}
        </section>

        <section className="adminCard">
          <h3>{t("adminFlags")}</h3>
          {(data.flags ?? []).map((f: any, i: number) => (
            <article key={i} className="adminFlagItem">
              <span>{f.flag_type}</span>
              <span>{f.value}</span>
            </article>
          ))}
          {data.flags?.length === 0 && <p>{t("adminNoFlags")}</p>}
        </section>

        <section className="adminCard">
          <h3>{t("adminActions")}</h3>
          {(data.actions ?? []).map((a: any, i: number) => (
            <article key={i} className="adminTimelineItem">
              <span className="adminTimelineAt">{a.at}</span>
              <span className="adminTimelineActor">{a.actor || t("adminUnknown")}</span>
              <span>{a.action}</span>
              {a.target && <span className="adminTimelineReason">{a.target}</span>}
            </article>
          ))}
          {data.actions?.length === 0 && <p>{t("adminNoActions")}</p>}
        </section>
      </div>
    </div>
  )
}
