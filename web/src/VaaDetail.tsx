import {Satellite} from "./Satellite"
import React, { useCallback, useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import {
  ArrowLeft,
  Camera,
  Clock,
  MessageSquare,
  Phone,
  RefreshCw,
  UserRound,
} from "lucide-react"
import { reason, request } from "./Tracking"
import { istTime } from "./VaaQueue"
import { VaaMap } from "./VaaMap"
import { VaaActions } from "./VaaActions"
import { VaaBoundary } from "./VaaBoundary"
import {
  enqueue,
  newClientId,
  readQueue,
  subscribeQueue,
  type QueuedAction,
  type QueuedKind,
} from "./vaaOffline"
import type { SubmitAction, VaaDetail, VaaPhoto } from "./vaaTypes"

type Props = {
  owner: string
  api: string
  token: string
  id: string
  onBack: () => void
  onChanged: () => void
  revision: number
}

function flagLabel(code: string) {
  const map: Record<string, string> = {
    duplicatePhoto: "flagDuplicate",
    imageModel: "flagImageModel",
    weatherMismatch: "flagWeather",
    locationMismatch: "flagLocation",
    parcelMismatch: "flagParcel",
    noEvidence: "flagNoEvidence",
    other: "flagOther",
  }
  return map[code] || code
}

function historyLabel(action: string) {
  if (["vaa_review","insurer_assessment","mao_review", "returned_to_vaa", "verified", "rejected"].includes(action)) return action
  return "vaaHist_" + action
}

function flagDetailLabel(detail: string) {
  if (detail === "awaiting photos") return "flagAwaitingPhotos"
  if (["inside", "ambiguous", "outside", "no_map"].includes(detail))
    return "parcel_" + detail
  return detail
}

function ProtectedPhoto({
  url,
  token,
  index,
  photo,
}: {
  url: string
  token: string
  index: number
  photo: VaaPhoto
}) {
  const { t, i18n } = useTranslation()
  const [src, setSrc] = useState("")
  const [error, setError] = useState("")
  useEffect(() => {
    let active = true
    let link = ""
    request(url, token)
      .then((response) => response.blob())
      .then((blob) => {
        if (!active) return
        link = URL.createObjectURL(blob)
        setSrc(link)
      })
      .catch((failure) => {
        if (active) setError(reason(failure))
      })
    return () => {
      active = false
      if (link) URL.revokeObjectURL(link)
    }
  }, [url, token])
  return (
    <figure className="vaaPhoto">
      {error && <span role="alert">{t(error)}</span>}
      {!error && !src && <span className="vaaPhotoLoading">{t("loading")}</span>}
      {src && (
        <a href={src} target="_blank" rel="noreferrer">
          <img src={src} alt={t("imageNumber", { index })} />
        </a>
      )}
      <figcaption>
        <b>
          {t("imageNumber", { index })} · {t(photo.label)}{" "}
          {Math.round(photo.confidence * 100)}%
        </b>
        <span>
          {new Date(photo.taken_at).toLocaleString(i18n.language + "-IN", {
            timeZone: "Asia/Kolkata",
            dateStyle: "medium",
            timeStyle: "short",
          })}
        </span>
        <span>
          {photo.latitude.toFixed(5)}, {photo.longitude.toFixed(5)}
          {photo.accuracy_m != null && ` ±${Math.round(photo.accuracy_m)} m`}
          {" · "}
          {photo.source}
          {" · "}<a target="_blank" rel="noreferrer" href={`https://www.openstreetmap.org/?mlat=${photo.latitude}&mlon=${photo.longitude}`}>{t("vaaMapTitle")}</a>
        </span>
      </figcaption>
    </figure>
  )
}

function DeadlineBar({ detail }: { detail: VaaDetail }) {
  const { t } = useTranslation()
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 30_000)
    return () => clearInterval(timer)
  }, [])
  if (["forwarded", "returned"].includes(detail.vaa_state)) return null
  if (detail.status === "withdrawn" || detail.status === "settled") return null
  const left = Math.max(0, Date.parse(detail.deadline) - now)
  const hours = Math.floor(left / 3_600_000)
  const minutes = Math.floor(left / 60_000) % 60
  const clock = `${String(hours).padStart(2, "0")}:${String(minutes).padStart(2, "0")}`
  return (
    <div
      className={
        "vaaDeadline" + (left <= 86_400_000 ? " urgent" : "") + (left === 0 ? " overdue" : "")
      }
    >
      <Clock size={17} />
      <span>
        {left > 0 ? t("remaining", { clock }) : t("overdue")} ·{" "}
        {t("dueAt")} {istTime(detail.deadline)}
      </span>
    </div>
  )
}

export function VaaDetail({
  owner,
  api,
  token,
  id,
  onBack,
  onChanged,
  revision,
}: Props) {
  const { t } = useTranslation()
  const [detail, setDetail] = useState<VaaDetail>()
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")
  const [msg,M]=useState(""),[upload,U]=useState(false)
  async function perform(action:string){
    try{
      const r=await fetch(url+"/"+action,{method:"POST",headers:{Authorization:"Bearer "+token,"Content-Type":"application/json"},body:JSON.stringify({message:msg,reupload:upload})})
      if(!r.ok){setError((await r.json()).detail||"unavailable");return}
      setDetail(await r.json());M("");U(false);setError("");onChanged()
    }catch{setError("unavailable")}
  }
  const [reload, setReload] = useState(0)
  const [queued, setQueued] = useState<QueuedAction[]>(() =>
    readQueue(owner).filter((item) => item.claim_id === id),
  )
  const url = `${api}/vaa/claims/${encodeURIComponent(id)}`

  useEffect(() => {
    let active = true
    async function load() {
      try {
        const response = await request(url, token)
        const data: VaaDetail = await response.json()
        if (active) {
          setDetail(data)
          setError("")
        }
      } catch (failure) {
        if (active) setError(reason(failure))
      }
    }
    void load()
    const timer = setInterval(load, 30_000)
    return () => {
      active = false
      clearInterval(timer)
    }
  }, [url, token, reload, revision])

  useEffect(() => {
    function sync() {
      setQueued(readQueue(owner).filter((item) => item.claim_id === id))
    }
    sync()
    return subscribeQueue(sync)
  }, [id, owner])

  const submit = useCallback<SubmitAction>(
    async (kind, payload) => {
      setError("")
      setNotice("")
      const client_id = newClientId()
      const body = { ...payload, client_id }
      const queuedAction: QueuedAction = {
        client_id,
        claim_id: id,
        kind: kind as QueuedKind,
        body,
        created_at: new Date().toISOString(),
      }
      if (!navigator.onLine) {
        enqueue(owner, queuedAction)
        setNotice("queuedOffline")
        return "queued"
      }
      try {
        const response = await fetch(`${url}/${kind}`, {
          method: "POST",
          headers: {
            Authorization: "Bearer " + token,
            "Content-Type": "application/json",
          },
          body: JSON.stringify(body),
        })
        if (response.status === 401) {
          setError("expired")
          return "error"
        }
        if (response.status === 409) {
          setError((await response.json()).detail || "conflict")
          return "error"
        }
        if (response.status === 422) {
          setError((await response.json()).detail || "vaaCheckFields")
          return "error"
        }
        if (!response.ok) {
          setError("unavailable")
          return "error"
        }
        const data = await response.json()
        if (kind === "boundary") {
          setDetail((current) =>
            current ? { ...current, boundary: data } : current,
          )
          setNotice("boundarySaved")
          setReload((value) => value + 1)
        } else {
          setDetail(data as VaaDetail)
          setNotice("actionSaved")
        }
        onChanged()
        return "done"
      } catch {
        enqueue(owner, queuedAction)
        setNotice("queuedOffline")
        return "queued"
      }
    },
    [owner, id, onChanged, token, url],
  )

  const pendingKinds = queued.map((item) => item.kind)

  return (
    <div className="vaaDetail">
      <div className="vaaDetailBar">
        <button type="button" className="plain" onClick={onBack}>
          <ArrowLeft size={17} /> {t("queue")}
        </button>
        <button
          type="button"
          className="plain"
          onClick={() => setReload((value) => value + 1)}
        >
          <RefreshCw size={16} /> {t("refresh")}
        </button>
      </div>

      {error && (
        <p role="alert" className="vaaError">
          {t(error)}
        </p>
      )}
      {notice && (
        <p role="status" className="vaaNotice">
          {t(notice)}
        </p>
      )}

      {!detail && !error && <p className="vaaEmpty">{t("loading")}</p>}

      {detail && (
        <>
          <div className="vaaDetailHead">
            <div>
              <h2>{detail.id}</h2>
              <p>
                {detail.crop} · {t(detail.damage_type)} · {detail.village}
              </p>
            </div>
            <div className="vaaChips">
              <span className={"vaaChip " + detail.vaa_state}>
                {t("vaaState_" + detail.vaa_state)}
              </span>
              <span className={"vaaChip status " + detail.status}>
                {t(detail.status)}
              </span>
            </div>
          </div>

          <DeadlineBar detail={detail} />

          {queued.length > 0 && (
            <div className="vaaQueued" role="status">
              <b>{t("waitingSync")}</b>
              <span>
                {queued.map((item) => t("vaaAction_" + item.kind)).join(" · ")}
              </span>
            </div>
          )}

          <section className="vaaCard vaaFarmer">
            <h3>
              <UserRound size={17} /> {t("vaaFarmer")}
            </h3>
            <p className="vaaBig">{detail.farmer.name || t("notShared")}</p>
            <p>
              {detail.farmer.village} · {t("survey")} {detail.farmer.survey_no}
            </p>
            <p>
              {t("crop")} {detail.farmer.crop} · {detail.area_acres}{" "}
              {t("acres")} · {t("lossDate")} {detail.loss_date}
            </p>
            {detail.farmer.phone && detail.farmer.phone!=="[masked]" ? (
              <div className="vaaContact">
                <a className="vaaBtn" href={"tel:" + detail.farmer.phone}>
                  <Phone size={16} /> {t("vaaCall")}
                </a>
                <a
                  className="vaaBtn secondary"
                  href={
                    "sms:" +
                    detail.farmer.phone +
                    "?body=" +
                    encodeURIComponent(t("vaaReturnedSms", { id: detail.id }))
                  }
                >
                  <MessageSquare size={16} /> {t("vaaMessage")}
                </a>
              </div>
            ) : (
              <p className="vaaHint">{t("notShared")}</p>
            )}
          </section>

          <div className="vaaGrid2">
            <section className="vaaCard">
              <Satellite data={detail.satellite}/>
                <h3>{t("vaaParcelCheck")}</h3>
              <p
                className={
                  "vaaParcelResult result-" + detail.parcel_check.result
                }
              >
                {t("parcel_" + detail.parcel_check.result)}
              </p>
              {detail.parcel_check.parcel_id != null && (
                <p className="vaaHint">
                  {t("vaaParcelMeta", {
                    survey: detail.parcel_check.survey_no,
                    area: detail.parcel_check.area_acres,
                    distance:
                      detail.parcel_check.distance_m == null
                        ? "—"
                        : Math.round(detail.parcel_check.distance_m),
                  })}
                </p>
              )}
              {detail.parcel_check.result === "no_map" && (
                <p className="vaaHint">{t("vaaNoParcelMap")}</p>
              )}
            </section>

            <section className="vaaCard">
              {detail.concerns.map((m,i)=><blockquote key={i}>{t("vaaHist_flag")} · {m}</blockquote>)}
              <h3>{t("vaaFlags")}</h3>
              {detail.flags.length ? (
                <ul className="vaaFlagList">
                  {detail.flags.map((flag, index) => (
                    <li key={flag.code + index}>
                      <b>{t(flagLabel(flag.code))}</b>
                      <span>
                        {t(flagDetailLabel(flag.detail), {
                          defaultValue: flag.detail,
                        })}
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="vaaOk">{t("vaaNoFlags")}</p>
              )}
            </section>
          </div>

          <section className="vaaCard">
            <h3>{t("vaaMapTitle")}</h3>
            <VaaMap
              key={detail.id}
              name={detail.village}
              survey={detail.parcel_check.survey_no || detail.farmer.survey_no || "—"}
              village={detail.village_boundary}
              parcel={detail.parcel_check.geometry}
              recorded={detail.boundary?.geojson}
              photos={detail.photos}
            />
          </section>

          <section className="vaaCard">
            <h3>
              <Camera size={17} /> {t("vaaPhotos")} · {detail.photos.length}/3
            </h3>
            {detail.photos.length ? (
              <div className="vaaGallery">
                {detail.photos.map((photo, index) => (
                  <ProtectedPhoto
                    key={photo.id}
                    url={`${url}/photos/${photo.id}`}
                    token={token}
                    index={index + 1}
                    photo={photo}
                  />
                ))}
              </div>
            ) : (
              <p className="vaaHint">{t("noImages")}</p>
            )}
            {detail.weather && (
              <p className="vaaWeather">
                <b>
                  {t("weather")} ({detail.weather.days}/7)
                </b>{" "}
                {detail.weather.days > 0 &&
                  t("weatherValues", {
                    rain: detail.weather.rain_mm,
                    temp: detail.weather.max_c,
                    wind: detail.weather.max_kmh,
                  })}
              </p>
            )}
          </section>

          <section className="vaaCard">
            <h3>{t("transcript")}</h3>
            <blockquote>
              {detail.transcript || t("noTranscript")}
            </blockquote>
          </section>

          {detail.parcel_check.source!=="official"&&<strong>{t("demoParcel")}</strong>}
          {detail.status==="returned_to_vaa" && <p role="alert">{detail.history.slice().reverse().find(e=>e.action==="returned_to_vaa")?.reason}</p>}
          {["submitted","returned_to_vaa"].includes(detail.status)&&<button onClick={()=>perform("start")}>{t("startReview")}</button>}
          {detail.actions.includes("request")&&<div className="vaaActions"><textarea aria-label={t("askInfo")} maxLength={1000} value={msg} onChange={e=>M(e.target.value)}/><label><input type="checkbox" checked={upload} onChange={e=>U(e.target.checked)}/>{t("askUpload")}</label><button disabled={!msg.trim()} onClick={()=>perform("request-info")}>{t("askInfo")}</button></div>}
          {detail.actions.length > 0 && (
            <VaaActions
              detail={detail}
              submit={submit}
              pendingKinds={pendingKinds}
            />
          )}

          {detail.actions.includes("boundary") && (
            <VaaBoundary
              detail={detail}
              submit={submit}
              pending={pendingKinds.includes("boundary")}
              onChanged={() => setReload((value) => value + 1)}
            />
          )}

          <section className="vaaCard">
            <h3>{t("vaaHistory")}</h3>
            <ol className="vaaTimeline">
              {detail.history.map((event, index) => (
                <li key={index}>
                  <span className="vaaTimelineDot" />
                  <div>
                    <b>{t(historyLabel(event.action))}</b>
                    <span>
                      {istTime(event.at)} · {event.actor}
                    </span>
                    {event.reason && <p>{event.reason}</p>}
                  </div>
                </li>
              ))}
            </ol>
          </section>
        </>
      )}
    </div>
  )
}
