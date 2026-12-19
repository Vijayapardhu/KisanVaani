import React, { useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { OfficerContact } from "./Contact"
import {
  LayoutDashboard,
  Files,
  ScanSearch,
  ChartColumn,
  ChevronRight,
  ArrowLeft,
  RotateCw,
} from "lucide-react"
import { Report, type Check } from "./Report"

export type Session = { api: string; token: string }
type Row = {
  id: string
  status: string
  crop: string
  village: string
  damage_type: string
  sla?:{stage:string,hours_in_stage:number,limit_hours:number,escalated_level:number}
  requests?:string[]
  deadline: string
  overdue: boolean
  outcome: string | null
  loss_date: string
}
type Detail = Row & {
  area_acres: number
  survey_no: string
  transcript: string | null
  history: { timestamp: string; status: string }[]
  actions: string[]
  verification: Check | null
}
type Access = Session & { id: string; officer?: boolean; refresh?: () => void; revision?: number }
const statuses = [
  "submitted",
  "under_review",
  "verified",
  "approved",
  "rejected",
  "settled",
  "withdrawn",
]
function evidenceState(row: Row) {
  return row.status === "withdrawn" ? "withdrawn" : row.outcome || "pending"
}

export async function request(url: string, token: string, status?: string) {
  const response = await fetch(url, {
    method: status ? "POST" : "GET",
    headers: {
      Authorization: "Bearer " + token,
      ...(status ? { "Content-Type": "application/json" } : {}),
    },
    body: status ? JSON.stringify({ status }) : undefined,
  })
  if (!response.ok)
    throw new Error(
      response.status === 401 ? "expired" : response.status === 409 ? "conflict" : "unavailable",
    )
  return response
}

export function reason(error: unknown) {
  return error instanceof Error && ["expired", "conflict"].includes(error.message)
    ? error.message
    : "unavailable"
}

function Photo({ url, token, index }: { url: string; token: string; index: number }) {
  const { t } = useTranslation()
  const [src, setSrc] = useState("")
  const [error, setError] = useState("")
  useEffect(() => {
    setError("")
    setSrc("")
    let active = true,
      link = ""
    request(url, token)
      .then((r) => r.blob())
      .then((blob) => {
        if (active) {
          link = URL.createObjectURL(blob)
          setSrc(link)
        }
      })
      .catch((e) => setError(reason(e)))
    return () => {
      active = false
      if (link) URL.revokeObjectURL(link)
    }
  }, [url, token])
  return error ? (
    <span role="alert">{t(error)}</span>
  ) : src ? (
    <a href={src} target="_blank" rel="noreferrer">
      <img src={src} alt={t("imageNumber", { index })} />
    </a>
  ) : null
}

type Pin = { lat: number; lon: number; accuracy: number | null; photo: number | null }
type ClaimMedia = { photos: string[]; locations: Pin[] }

function FarmerMedia({ url, token, revision }: { url: string; token: string; revision: string }) {
  const { t } = useTranslation()
  const [media, setMedia] = useState<ClaimMedia>()
  const [error, fail] = useState("")
  const [map, show] = useState("")
  useEffect(() => {
    let active = true
    async function load() {
      if (document.hidden) return
      try {
        const data = await (await request(url + "/media", token)).json()
        if (active) {
          setMedia(data)
          fail("")
        }
      } catch (e) {
        if (active) fail(reason(e))
      }
    }
    void load()
    const timer = setInterval(load, 20000)
    document.addEventListener("visibilitychange", load)
    return () => {
      active = false
      clearInterval(timer)
      document.removeEventListener("visibilitychange", load)
    }
  }, [url, token, revision])
  const pins = new Map<string, Pin[]>()
  for (const p of media?.locations || []) {
    const key = p.lat.toFixed(6) + "," + p.lon.toFixed(6)
    pins.set(key, [...(pins.get(key) || []), p])
  }
  return (
    <div className="farmerMedia">
      <h3>
        {t("claimPhotos")} {media && " · " + media.photos.length + "/3"}
      </h3>
      {error && <p role="alert">{t(error)}</p>}
      {!media && !error && <p>{t("loading")}</p>}
      {media && (
        <>
          {media.photos.length ? (
            <div className="gallery">
              {media.photos.map((path, i) => (
                <figure key={path}>
                  <Photo url={url + "/" + path} token={token} index={i + 1} />
                  <figcaption>{t("imageNumber", { index: i + 1 })}</figcaption>
                </figure>
              ))}
            </div>
          ) : (
            <p>{t("noImages")}</p>
          )}
          <h3>{t("fieldLocation")}</h3>
          {!pins.size && <p>{t("notShared")}</p>}
          {Array.from(pins, ([key, points]) => (
            <div className="pinRow" key={key}>
              <b>
                {points
                  .map((p) => (p.photo ? t("imageNumber", { index: p.photo }) : t("sharedPin")))
                  .join(" · ")}
              </b>
              <span>
                {key.replace(",", ", ")}{" "}
                {points[0].accuracy != null ? " ±" + Math.round(points[0].accuracy) + " m" : ""}
              </span>
              <button
                className="plain"
                aria-expanded={key === map}
                onClick={() => show(key === map ? "" : key)}
              >
                {t(key === map ? "hideMap" : "showMap")}
              </button>
              {key === map && (
                <>
                  <iframe
                    referrerPolicy="no-referrer"
                    title={t("fieldLocation")}
                    src={"https://www.google.com/maps?q=" + key + "&z=16&output=embed"}
                  />
                  <a href={"https://www.google.com/maps?q=" + key} target="_blank" rel="noreferrer">
                    Google Maps ↗
                  </a>
                </>
              )}
            </div>
          ))}
        </>
      )}
    </div>
  )
}

function Deadline({ claim }: { claim: Detail }) {
  const { t } = useTranslation()
  const [now, setNow] = useState(Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  if (claim.outcome || claim.status === "withdrawn") return null
  const left = Math.max(0, Math.ceil((Date.parse(claim.deadline) - now) / 1000))
  const clock = [Math.floor(left / 3600), Math.floor(left / 60) % 60, left % 60]
    .map((n) => String(n).padStart(2, "0"))
    .join(":")
  return (
    <div className={left <= 86400 ? "urgent" : "deadline"}>
      <strong>{left ? t("remaining", { clock }) : t("overdue")}</strong>
      <div>
        {t("dueAt")} {new Date(claim.deadline).toLocaleString(undefined,{timeZone:"Asia/Kolkata"})} IST
      </div>
      {left > 0 && left <= 86400 && <p>{t(left <= 21600 ? "finalReminder" : "reminder")}</p>}
    </div>
  )
}

export function Track({ api, token, id, officer, refresh, revision }: Access) {
  const { t, i18n } = useTranslation()
  const [claim, setClaim] = useState<Detail>()
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const [reload, setReload] = useState(0)
  const [next, setNext] = useState("")
  const url = api + "/claims/" + id
  useEffect(() => {
    let active = true
    async function read() {
      try {
        const data: Detail = await (await request(url, token)).json()
        if (active) {
          setClaim(data)
          setError("")
        }
      } catch (e) {
        if (active) setError(reason(e))
      }
    }
    void read()
    const interval = setInterval(read, 30000)
    return () => {
      active = false
      clearInterval(interval)
    }
  }, [url, token, reload, revision])
  async function update() {
    setBusy(true)
    try {
      const fresh: Detail = await (await request(url + "/status", token, next)).json()
      setClaim(fresh)
      setError("")
      setNext("")
      refresh?.()
    } catch (e) {
      setError(reason(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="tracking">
      {error && <p role="alert">{t(error)}</p>}
      {claim && (
        <>
          <div className="line">
            <span className="badge">{t(claim.status)}</span>
            <button className="plain" onClick={() => setReload((n) => n + 1)}>
              {t("refresh")}
            </button>
          </div>
          <h3>
            {claim.crop} · {t(claim.damage_type)}
          </h3>
          <p>
            {claim.village} · {claim.area_acres} {t("acres")} · {t("survey")} {claim.survey_no}
          </p>
          <p>
            {t("lossDate")} · {claim.loss_date}
          </p>
          {!officer && (
            <FarmerMedia
              key={id}
              url={url}
              token={token}
              revision={[reload, revision, claim.outcome].join("-")}
            />
          )}
          <Deadline claim={claim} />
          {claim.sla?.limit_hours && <p>◷ {t(claim.sla.stage)} · {t("reviewHours")} {claim.sla.hours_in_stage}/{claim.sla.limit_hours} · {t("escalatedLevel")} {claim.sla.escalated_level}</p>}
          {claim.requests?.map((m,i)=><blockquote key={i}>{m}</blockquote>)}
          <h3>{t("history")}</h3>
          <ol className="timeline">
            {claim.history.map((event) => (
              <li key={event.status}>
                <b>{t(event.status)}</b>
                <time dateTime={event.timestamp}>
                  {new Date(event.timestamp).toLocaleString(i18n.language + "-IN", {
                    timeZone: "Asia/Kolkata",
                    dateStyle: "medium",
                    timeStyle: "short",
                  })}{" "}
                  IST
                </time>
              </li>
            ))}
          </ol>
          {officer && (
            <>
              <OfficerContact key={reload} api={api} token={token} id={id} status={claim.status} />
              <h3>{t("transcript")}</h3>
              <blockquote>{claim.transcript || t("noTranscript")}</blockquote>
              {claim.verification ? (
                <>
                  <div className="gallery">
                    {claim.verification.photos.map((photo, i) => (
                      <Photo
                        key={photo.id}
                        index={i + 1}
                        token={token}
                        url={url + "/photos/" + photo.id}
                      />
                    ))}
                  </div>
                  <Report result={claim.verification} />
                </>
              ) : (
                claim.status !== "withdrawn" && <p>{t("needsEvidence")}</p>
              )}
              {claim.actions.length > 0 && (
                <div className="decision">
                  <label>
                    {t("nextStatus")}
                    <select value={next} disabled={busy} onChange={(e) => setNext(e.target.value)}>
                      <option value="">{t("chooseStatus")}</option>
                      {claim.actions.map((s) => (
                        <option key={s} value={s}>
                          {t(s)}
                        </option>
                      ))}
                    </select>
                  </label>
                  <button disabled={busy || !claim.actions.includes(next)} onClick={update}>
                    {t("update")}
                  </button>
                </div>
              )}
            </>
          )}
        </>
      )}
    </div>
  )
}

export function Queue({ api, token, monthly }: Session & { monthly: React.ReactNode }) {
  const [page, go] = useState("overview")
  const { t } = useTranslation()
  const [rows, setRows] = useState<Row[]>([])
  const [status, setStatus] = useState(""),
    [query, setQuery] = useState(""),
    [filter, setFilter] = useState("")
  const [selected, setSelected] = useState("")
  const [error, setError] = useState("")
  const [reload, setReload] = useState(0)
  function refresh() {
    setReload((n) => n + 1)
  }
  useEffect(() => {
    let active = true
    async function load() {
      try {
        const data: Row[] = await (await request(api + "/officer/claims", token)).json()
        if (active) {
          setRows(data)
          setError("")
        }
      } catch (e) {
        if (active) setError(reason(e))
      }
    }
    void load()
    const timer = setInterval(load, 30000)
    return () => {
      active = false
      clearInterval(timer)
    }
  }, [api, token, reload])
  const visible = rows.filter(
    (row) =>
      (!status || status === row.status) &&
      (!filter || (filter === "overdue" ? row.overdue : filter === evidenceState(row))) &&
      [row.id, row.crop, row.village, t(row.damage_type)]
        .join(" ")
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  )
  function navigate(key: string, s = "", f = "") {
    go(key)
    setSelected("")
    setStatus(s)
    setFilter(f)
    setQuery("")
  }
  const home = page === "overview"
  const items = home ? rows.slice(0, 5) : visible
  const pages = [
    ["overview", LayoutDashboard],
    ["queue", Files],
    ["reviewDesk", ScanSearch],
    ["monthly", ChartColumn],
  ] as const
  const metrics = [
    ["officerCount", rows.length, "queue", "", ""],
    [
      "under_review",
      rows.filter((r) => r.status === "under_review").length,
      "queue",
      "under_review",
      "",
    ],
    ["flag", rows.filter((r) => evidenceState(r) === "flag").length, "reviewDesk", "", "flag"],
    ["overdue", rows.filter((r) => r.overdue).length, "reviewDesk", "", "overdue"],
  ] as const
  return (
    <div className="desk">
      <aside>
        <strong>{t("officer")}</strong>
        <nav>
          {pages.map(([key, Icon]) => (
            <button
              key={key}
              aria-pressed={page === key}
              onClick={() => navigate(key, "", key === "reviewDesk" ? "flag" : "")}
            >
              <Icon size={19} />
              {t(key)}
            </button>
          ))}
        </nav>
      </aside>
      <div
        className="deskBody portalScroll"
        key={selected || page}
        tabIndex={0}
        role="region"
        aria-label={selected || t(page)}
      >
        {selected && (
          <button className="plain" onClick={() => setSelected("")}>
            <ArrowLeft size={16} /> {t(page)}
          </button>
        )}
        <div className="line">
          <h1>{selected || t(page)}</h1>
          {!selected && page !== "monthly" && (
            <button className="plain" onClick={refresh}>
              <RotateCw size={15} /> {t("refresh")}
            </button>
          )}
        </div>
        {error && <p role="alert">{t(error)}</p>}
        {selected ? (
          <Track
            key={selected}
            api={api}
            token={token}
            id={selected}
            officer
            refresh={refresh}
            revision={reload}
          />
        ) : page === "monthly" ? (
          monthly
        ) : (
          <>
            {home ? (
              <>
                <div className="metrics">
                  {metrics.map(([key, count, dest, s, f]) => (
                    <button key={key} onClick={() => navigate(dest, s, f)}>
                      <span>{t(key)}</span>
                      <b>{count}</b>
                    </button>
                  ))}
                </div>
                <div className="distribution">
                  <h3>{t("byStatus")}</h3>
                  <div>
                    {statuses.map((s) => {
                      const n = rows.filter((r) => r.status === s).length
                      return (
                        <button key={s} onClick={() => navigate("queue", s)}>
                          <span>{t(s)}</span>
                          <b>{n}</b>
                          <progress max={rows.length || 1} value={n} />
                        </button>
                      )
                    })}
                  </div>
                </div>
                <div className="line">
                  <h3>{t("latestClaims")}</h3>
                  <button className="plain" onClick={() => navigate("queue")}>
                    {t("viewAll")} <ChevronRight size={16} />
                  </button>
                </div>
              </>
            ) : (
              <>
                {page === "reviewDesk" && (
                  <div className="reviewTabs">
                    {["flag", "overdue", "pending", "pass"].map((key) => (
                      <button
                        key={key}
                        aria-pressed={filter === key}
                        onClick={() => setFilter(key)}
                      >
                        {t(key)} ·{" "}
                        {
                          rows.filter((r) =>
                            key === "overdue" ? r.overdue : evidenceState(r) === key,
                          ).length
                        }
                      </button>
                    ))}
                  </div>
                )}
                <div className="filters">
                  <label>
                    {t("search")}
                    <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} />
                  </label>
                  <label>
                    {t("status")}
                    <select value={status} onChange={(e) => setStatus(e.target.value)}>
                      <option value="">{t("all")}</option>
                      {statuses.map((s) => (
                        <option key={s} value={s}>
                          {t(s)}
                        </option>
                      ))}
                    </select>
                  </label>
                  {page !== "reviewDesk" && (
                    <label>
                      {t("evidence")}
                      <select value={filter} onChange={(e) => setFilter(e.target.value)}>
                        <option value="">{t("all")}</option>
                        {["pass", "flag", "pending", "overdue"].map((s) => (
                          <option key={s} value={s}>
                            {t(s)}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                </div>
                <p>
                  {t("shown")} {visible.length} / {rows.length}
                </p>
              </>
            )}
            <div className="claimTable">
              <div className="caseRow">
                <span>{t("queue")}</span>
                <span>{t("crop")}</span>
                <span>{t("lossDate")}</span>
                <span>{t("evidence")}</span>
                <span>{t("status")}</span>
              </div>
              {items.map((r) => (
                <button
                  className="caseRow"
                  key={r.id}
                  onClick={() => {
                    setSelected(r.id)
                  }}
                >
                  <strong>{r.id}</strong>
                  <span>
                    {r.crop}
                    <small>{r.village}</small>
                  </span>
                  <time>{r.loss_date}</time>
                  <span className={r.overdue || r.outcome === "flag" ? "warning" : ""}>
                    {t(r.overdue ? "overdue" : evidenceState(r))}
                  </span>
                  <span className={"chip " + r.status}>{t(r.status)}</span>
                  <ChevronRight size={16} />
                </button>
              ))}
              {!items.length && !error && <p>{t("noCases")}</p>}
            </div>
          </>
        )}
      </div>
    </div>
  )
}
