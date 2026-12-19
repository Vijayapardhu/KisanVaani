import React, { useEffect, useRef, useState } from "react"
import { useTranslation } from "react-i18next"
import { MapPin, Navigation, Plus, Trash2 } from "lucide-react"
import type { SubmitAction, VaaDetail } from "./vaaTypes"

type Point = { lat: number; lon: number; accuracy: number | null }

type Props = {
  detail: VaaDetail
  submit: SubmitAction
  pending: boolean
  onChanged: () => void
}

function formatCoord(value: number) {
  return value.toFixed(6)
}

export function VaaBoundary({ detail, submit, pending, onChanged }: Props) {
  const { t } = useTranslation()
  const storageKey = "kv-vaa-boundary-" + detail.id
  const [surveyNo, setSurveyNo] = useState(detail.survey_no)
  const [points, setPoints] = useState<Point[]>(() => {
    try {
      const saved = JSON.parse(localStorage.getItem(storageKey) || "[]")
      return Array.isArray(saved) ? saved : []
    } catch {
      return []
    }
  })
  const [watching, setWatching] = useState(false)
  const [current, setCurrent] = useState<Point>()
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const watchId = useRef<number | null>(null)

  useEffect(() => {
    setSurveyNo(detail.survey_no)
  }, [detail.id, detail.survey_no])

  useEffect(() => {
    localStorage.setItem(storageKey, JSON.stringify(points))
  }, [points, storageKey])

  useEffect(
    () => () => {
      if (watchId.current != null && navigator.geolocation) {
        navigator.geolocation.clearWatch(watchId.current)
      }
    },
    [],
  )

  function start() {
    if (!("geolocation" in navigator)) {
      setError("vaaGeoUnsupported")
      return
    }
    setError("")
    if (watchId.current != null) navigator.geolocation.clearWatch(watchId.current)
    watchId.current = navigator.geolocation.watchPosition(
      (position) => {
        setCurrent({
          lat: position.coords.latitude,
          lon: position.coords.longitude,
          accuracy: Number.isFinite(position.coords.accuracy)
            ? position.coords.accuracy
            : null,
        })
        setWatching(true)
      },
      (failure) => {
        setError(
          failure.code === 1 ? "liveDenied" : "vaaGeoError",
        )
        setWatching(false)
      },
      { enableHighAccuracy: true, timeout: 20_000, maximumAge: 0 },
    )
  }

  function stop() {
    if (watchId.current != null && navigator.geolocation) {
      navigator.geolocation.clearWatch(watchId.current)
    }
    watchId.current = null
    setWatching(false)
  }

  function addPoint() {
    if (!current) return
    const previous = points[points.length - 1]
    if (
      previous &&
      Math.abs(previous.lat - current.lat) < 1e-7 &&
      Math.abs(previous.lon - current.lon) < 1e-7
    )
      return
    setPoints([...points, current])
  }

  async function save() {
    if (busy || pending || points.length < 3 || !surveyNo.trim()) return
    setBusy(true)
    setError("")
    const result = await submit("boundary", {
      survey_no: surveyNo.trim(),
      points: points.map(({ lat, lon }) => ({ lat, lon })),
    })
    setBusy(false)
    if (result === "done") {
      setPoints([])
      localStorage.removeItem(storageKey)
      onChanged()
    } else if (result === "queued") {
      setPoints([])
      localStorage.removeItem(storageKey)
      onChanged()
    } else {
      // Leave the points in place so the VAA can retry.
    }
  }

  const existing = detail.boundary
  return (
    <div className="vaaBoundary">
      <h3>{t("walkBoundary")}</h3>
      <p className="vaaHint">{t("walkHint")}</p>
      {existing && (
        <div className="vaaCompare">
          <h4>{t("lastCapture")}</h4>
          <p>
            {t("vaaRecordedArea", {
              area: existing.area_acres,
              survey: existing.survey_no,
            })}
          </p>
          <p>
            {t("vaaDeclaredArea", { area: existing.declared_acres })}
            {" · "}
            {t("vaaDifference", { area: existing.difference_acres })}
          </p>
          <p
            className={
              existing.within_tolerance ? "vaaOk" : "vaaWarn"
            }
          >
            {existing.within_tolerance
              ? t("vaaWithinTolerance", { tolerance: existing.tolerance_acres })
              : t("vaaOutsideTolerance", { tolerance: existing.tolerance_acres })}
          </p>
        </div>
      )}

      <label>
        {t("survey")}
        <input
          value={surveyNo}
          maxLength={40}
          onChange={(event) => setSurveyNo(event.target.value)}
        />
      </label>

      <div className="vaaGeo">
        {!watching ? (
          <button type="button" className="vaaBtn secondary" onClick={start}>
            <Navigation size={16} /> {t("vaaStartWalk")}
          </button>
        ) : (
          <button type="button" className="vaaBtn secondary" onClick={stop}>
            {t("vaaStopWalk")}
          </button>
        )}
        {current && (
          <>
            <span className="vaaGeoFix">
              <MapPin size={15} />
              {formatCoord(current.lat)}, {formatCoord(current.lon)}
              {current.accuracy != null && ` ±${Math.round(current.accuracy)} m`}
            </span>
            <button
              type="button"
              className="vaaBtn"
              disabled={!watching}
              onClick={addPoint}
            >
              <Plus size={16} /> {t("vaaAddPoint")}
            </button>
          </>
        )}
      </div>
      {watching && !current && <p className="vaaHint">{t("liveLocating")}</p>}
      {error && (
        <p role="alert" className="vaaError">
          {t(error)}
        </p>
      )}

      {points.length > 0 && (
        <ol className="vaaBoundaryPoints">
          {points.map((point, index) => (
            <li key={index}>
              <span>
                {index + 1}. {formatCoord(point.lat)}, {formatCoord(point.lon)}
                {point.accuracy != null && ` · ±${Math.round(point.accuracy)} m`}
              </span>
              <button
                type="button"
                className="plain"
                aria-label={t("vaaRemovePoint", { index: index + 1 })}
                onClick={() =>
                  setPoints(points.filter((_, item) => item !== index))
                }
              >
                <Trash2 size={15} />
              </button>
            </li>
          ))}
        </ol>
      )}
      <div className="vaaFormActions">
        {points.length > 0 && (
          <button
            type="button"
            className="plain"
            onClick={() => setPoints([])}
            disabled={busy}
          >
            {t("vaaClearPoints")}
          </button>
        )}
        <button
          type="button"
          className="vaaBtn"
          disabled={busy || pending || points.length < 3 || !surveyNo.trim()}
          onClick={save}
        >
          {pending
            ? t("waitingSync")
            : busy
              ? t("working")
              : t("vaaSaveBoundary", { count: points.length })}
        </button>
      </div>
      {points.length > 0 && points.length < 3 && (
        <p className="vaaHint">{t("vaaNeedPoints")}</p>
      )}
    </div>
  )
}
