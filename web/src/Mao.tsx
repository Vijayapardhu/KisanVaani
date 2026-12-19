import React, { useCallback, useEffect, useState } from "react"
import "./mao.css"

type Session = { api: string; token: string }
type Row = {
  id: string
  status: string
  crop: string
  village: string
  damage_type: string
  loss_date: string
  deadline_at: string | null
  overdue: boolean
  flag_count: number
  parcel_result: string | null
  assigned_vaa_id: number | null
}
type Flag = { type: string; value: string }
type Photo = {
  id: number
  latitude: number
  longitude: number
  taken_at: string | null
  accuracy_m: number | null
  source: string
  label: string
  confidence: number
}
type Event = {
  id: number
  user_id: number
  from_status: string | null
  to_status: string
  reason: string | null
  note: string | null
  created_at: string | null
}
type Detail = Row & {
  farmer: { id: number; username: string | null; phone: string }
  area_acres: number
  village_lgd: string | null
  mandal_lgd: string | null
  district_lgd: string | null
  survey_no: string
  transcript: string | null
  reported_at: string | null
  photos: Photo[]
  flags: Flag[]
  parcel: { result: string; parcel_id: string | null; accuracy_m: number | null; source: string }
  timeline: Event[]
  can_decide: boolean
  verification: { outcome?: string; reasons?: string[] } | null
}

async function call(url: string, token: string, init?: RequestInit) {
  const res = await fetch(url, {
    ...init,
    headers: {
      Authorization: "Bearer " + token,
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
    },
  })
  if (!res.ok) {
    let detail = String(res.status)
    try {
      const data = await res.json()
      if (data && data.detail) detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail)
    } catch {
      /* ignore */
    }
    throw new Error(detail)
  }
  return res.json()
}

function PhotoView({ api, token, claim, id }: { api: string; token: string; claim: string; id: number }) {
  const [src, setSrc] = useState("")
  const [error, setError] = useState("")
  useEffect(() => {
    let active = true
    let link = ""
    fetch(`${api}/claims/${claim}/photos/${id}`, { headers: { Authorization: "Bearer " + token } })
      .then((r) => (r.ok ? r.blob() : Promise.reject(new Error("unavailable"))))
      .then((blob) => {
        if (active) {
          link = URL.createObjectURL(blob)
          setSrc(link)
        }
      })
      .catch(() => active && setError("unavailable"))
    return () => {
      active = false
      if (link) URL.revokeObjectURL(link)
    }
  }, [api, token, claim, id])
  if (error) return <span role="alert">{error}</span>
  return src ? <img src={src} alt={"photo " + id} /> : <span>…</span>
}

function Photos({ claim, api, token }: { claim: Detail; api: string; token: string }) {
  return (
    <div className="maoPhotos">
      {claim.photos.length === 0 && <p>No photos uploaded.</p>}
      {claim.photos.map((p) => (
        <figure key={p.id}>
          <PhotoView api={api} token={token} claim={claim.id} id={p.id} />
          <figcaption>
            <span>{p.taken_at || "—"}</span>
            <span>
              {p.latitude.toFixed(5)}, {p.longitude.toFixed(5)}
              {p.accuracy_m != null ? ` ±${Math.round(p.accuracy_m)} m` : ""}
            </span>
            <span>
              {p.label} ({(p.confidence * 100).toFixed(0)}%) · {p.source}
            </span>
            <a href={`https://www.google.com/maps?q=${p.latitude},${p.longitude}`} target="_blank" rel="noreferrer">
              Map
            </a>
          </figcaption>
        </figure>
      ))}
    </div>
  )
}

export function Mao(props: Session) {
  const [rows, setRows] = useState<Row[]>([])
  const [counters, setCounters] = useState<Record<string, number>>({})
  const [q, setQ] = useState("")
  const [village, setVillage] = useState("")
  const [crop, setCrop] = useState("")
  const [parcel, setParcel] = useState("")
  const [onlyOverdue, setOnlyOverdue] = useState(false)
  const [error, setError] = useState("")
  const [selected, setSelected] = useState<Detail | null>(null)
  const [detailError, setDetailError] = useState("")
  const [reason, setReason] = useState("")
  const [note, setNote] = useState("")
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState("")

  const loadQueue = useCallback(async () => {
    const params = new URLSearchParams()
    if (q) params.set("q", q)
    if (village) params.set("village", village)
    if (crop) params.set("crop", crop)
    if (parcel) params.set("parcel", parcel)
    if (onlyOverdue) params.set("overdue", "true")
    try {
      const [list, counts] = await Promise.all([
        call(props.api + "/mao/claims?" + params.toString(), props.token),
        call(props.api + "/mao/counters", props.token),
      ])
      setRows(list)
      setCounters(counts.by_status || {})
      setError("")
    } catch (e) {
      setError(e instanceof Error ? e.message : "unavailable")
    }
  }, [props.api, props.token, q, village, crop, parcel, onlyOverdue])

  useEffect(() => {
    void loadQueue()
  }, [loadQueue])

  async function open(id: string) {
    setMessage("")
    try {
      const data = await call(props.api + "/mao/claims/" + id, props.token)
      setSelected(data)
      setReason("")
      setNote("")
      setDetailError("")
    } catch (e) {
      setDetailError(e instanceof Error ? e.message : "unavailable")
    }
  }

  async function decide(action: "verify" | "return" | "reject") {
    if (!selected) return
    if (action !== "verify" && !reason.trim()) {
      setMessage("Reason is required.")
      return
    }
    if (action === "verify" && (selected.flags.length > 0 || selected.parcel.result !== "inside") && !note.trim()) {
      setMessage("A typed note is required to verify a flagged or non-inside parcel claim.")
      return
    }
    setBusy(true)
    try {
      await call(props.api + `/claims/${selected.id}/${action}`, props.token, {
        method: "POST",
        body: JSON.stringify({ reason: reason || null, note: note || null }),
      })
      setMessage("Decision saved: " + action)
      setSelected(null)
      await loadQueue()
    } catch (e) {
      // keep typed reason/note so the officer can retry
      setMessage(e instanceof Error ? e.message : "unavailable")
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="maoPanel">
      <header className="maoHead">
        <h1>MAO Panel</h1>
        <div className="maoCounters">
          {Object.entries(counters).map(([status, count]) => (
            <span key={status} className={"chip chip-" + status}>
              {status.replace(/_/g, " ")}: <b>{count}</b>
            </span>
          ))}
        </div>
      </header>
      {error && <p role="alert">{error}</p>}
      <div className="maoLayout">
        <section className="maoQueue">
          <div className="maoFilters">
            <input placeholder="Search id / survey / village / crop" value={q} onChange={(e) => setQ(e.target.value)} />
            <input placeholder="Village" value={village} onChange={(e) => setVillage(e.target.value)} />
            <input placeholder="Crop" value={crop} onChange={(e) => setCrop(e.target.value)} />
            <select value={parcel} onChange={(e) => setParcel(e.target.value)}>
              <option value="">Any parcel</option>
              <option value="inside">inside</option>
              <option value="ambiguous">ambiguous</option>
              <option value="outside">outside</option>
              <option value="no_map">no_map</option>
            </select>
            <label>
              <input type="checkbox" checked={onlyOverdue} onChange={(e) => setOnlyOverdue(e.target.checked)} /> Overdue only
            </label>
          </div>
          {rows.length === 0 && <p>No claims awaiting review.</p>}
          <div className="maoRows">
            {rows.map((r) => (
              <button key={r.id} className={"maoRow" + (r.overdue ? " overdue" : "")} onClick={() => open(r.id)}>
                <b>{r.id}</b>
                <span>{r.crop} · {r.damage_type} · {r.village}</span>
                <span>
                  Due: {r.deadline_at ? new Date(r.deadline_at).toLocaleString() : "—"} {r.overdue ? "· OVERDUE" : ""}
                </span>
                <span>
                  Flags: {r.flag_count} · Parcel: {r.parcel_result || "—"}
                </span>
              </button>
            ))}
          </div>
        </section>
        <section className="maoDetail">
          {detailError && <p role="alert">{detailError}</p>}
          {!selected && <p>Select a claim from the queue to review.</p>}
          {selected && (
            <article>
              <h2>
                {selected.id} <span className={"badge " + selected.status}>{selected.status}</span>
              </h2>
              <dl className="maoMeta">
                <dt>Farmer</dt><dd>{selected.farmer.username || selected.farmer.id} ({selected.farmer.phone})</dd>
                <dt>Crop</dt><dd>{selected.crop} · {selected.damage_type} · {selected.area_acres} acres</dd>
                <dt>Loss date</dt><dd>{selected.loss_date}</dd>
                <dt>Village / Survey</dt><dd>{selected.village} · {selected.survey_no}</dd>
                <dt>Mandal LGD</dt><dd>{selected.mandal_lgd || "—"}</dd>
                <dt>Deadline</dt><dd>{selected.deadline_at ? new Date(selected.deadline_at).toLocaleString() : "—"} {selected.overdue && <b> OVERDUE</b>}</dd>
              </dl>

              <h3>Parcel check</h3>
              <p>
                Result: <b>{selected.parcel.result}</b>
                {selected.parcel.parcel_id ? ` · parcel ${selected.parcel.parcel_id}` : ""}
                {selected.parcel.accuracy_m != null ? ` · ±${Math.round(selected.parcel.accuracy_m)} m` : ""}
                {" · source: "}{selected.parcel.source}
              </p>

              <h3>Automated flags</h3>
              {selected.flags.length === 0 ? <p>No flags.</p> : (
                <ul className="maoFlags">
                  {selected.flags.map((f, i) => (
                    <li key={i}><b>{f.type}</b>: {f.value}</li>
                  ))}
                </ul>
              )}

              <h3>VAA notes / transcript</h3>
              <p className="maoNotes">{selected.transcript || "—"}</p>

              <h3>Geo-tagged photos & map</h3>
              <Photos claim={selected} api={props.api} token={props.token} />

              <h3>Timeline</h3>
              <ul className="maoTimeline">
                {selected.timeline.map((e) => (
                  <li key={e.id}>
                    {e.created_at ? new Date(e.created_at).toLocaleString() : "—"} · user {e.user_id}:{" "}
                    {e.from_status || "—"} → <b>{e.to_status}</b>
                    {e.reason && <> · reason: {e.reason}</>}
                    {e.note && <> · note: {e.note}</>}
                  </li>
                ))}
              </ul>

              {selected.can_decide ? (
                <div className="maoDecision">
                  <h3>Decision</h3>
                  <label>
                    Reason (required for return/reject)
                    <textarea value={reason} onChange={(e) => setReason(e.target.value)} rows={2} />
                  </label>
                  <label>
                    Note (required to verify when flagged or parcel != inside)
                    <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2} />
                  </label>
                  {message && <p role="status">{message}</p>}
                  <div className="maoActions">
                    <button disabled={busy} onClick={() => decide("verify")}>Verify</button>
                    <button disabled={busy} onClick={() => decide("return")}>Return to VAA</button>
                    <button disabled={busy} className="danger" onClick={() => decide("reject")}>Reject</button>
                  </div>
                </div>
              ) : (
                <p>This claim is not in mao_review; decisions are disabled.</p>
              )}
            </article>
          )}
        </section>
      </div>
    </div>
  )
}
