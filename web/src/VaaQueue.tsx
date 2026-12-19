import React, { useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import {
  AlertTriangle,
  CalendarDays,
  ChevronRight,
  Clock,
  MapPin,
  RotateCw,
  Search,
} from "lucide-react"

export type Counters = {
  new: number
  pending: number
  returned: number
  forwarded: number
}

export type Village = {
  village: string
  village_key: string
  district?: string | null
  state?: string | null
}

export type Me = {
  id: number
  username: string
  villages: Village[]
  counters: Counters
}

export type QueueRow = {
  id: string
  status: string
  vaa_state: string
  crop: string
  damage_type: string
  village: string
  loss_date: string
  deadline: string
  overdue: boolean
  farmer_name: string | null
  survey_no: string
  photo_count: number
  hours_remaining:number
  flag_count:number
  parcel_source:string
  flags: string[]
}

export type Filters = {
  state: string
  q: string
  village: string
  crop: string
  date: string
}

export function istTime(value: string) {
  return new Date(value).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    dateStyle: "medium",
    timeStyle: "short",
  })
}

function Countdown({ deadline }: { deadline: string }) {
  const { t } = useTranslation()
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 30_000)
    return () => clearInterval(timer)
  }, [])
  const left = Math.max(0, Date.parse(deadline) - now)
  if (left <= 0) return <span className="vaaTime overdue">{t("overdue")}</span>
  const hours = Math.floor(left / 3_600_000)
  const minutes = Math.floor(left / 60_000) % 60
  const clock = `${String(hours).padStart(2, "0")}:${String(minutes).padStart(2, "0")}`
  return (
    <span className={"vaaTime" + (left <= 86_400_000 ? " urgent" : "")}>
      <Clock size={15} />
      {t("remaining", { clock })}
    </span>
  )
}

type Props = {
  me: Me
  items: QueueRow[]
  total: number
  filters: Filters
  setFilters: (filters: Filters) => void
  loading: boolean
  refresh: () => void
  onSelect: (id: string) => void
}

const buckets = ["new", "pending", "returned", "forwarded"] as const

export function flagLabel(code: string) {
  const map: Record<string, string> = {
    manualFlag: "op_flagged",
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

export function VaaQueue({
  me,
  items,
  total,
  filters,
  setFilters,
  loading,
  refresh,
  onSelect,
}: Props) {
  const { t } = useTranslation()
  const [search, setSearch] = useState(filters.q)
  useEffect(() => setSearch(filters.q), [filters.q])
  useEffect(() => {
    if (search === filters.q) return
    const timer = setTimeout(() => setFilters({ ...filters, q: search }), 300)
    return () => clearTimeout(timer)
  }, [search, filters, setFilters])

  function update(key: keyof Filters, value: string) {
    setFilters({ ...filters, [key]: value })
  }

  return (
    <div className="vaaQueue">
      <div className="vaaCounters" role="group" aria-label={t("queue")}>
        <button
          type="button"
          aria-pressed={filters.state === "all"}
          onClick={() => update("state", "all")}
          className="vaaCounter all"
        >
          <span>{t("all")}</span>
          <b>
            {me.counters.new +
              me.counters.pending +
              me.counters.returned +
              me.counters.forwarded}
          </b>
        </button>
        {buckets.map((key) => (
          <button
            type="button"
            key={key}
            aria-pressed={filters.state === key}
            onClick={() => update("state", key)}
            className={"vaaCounter " + key}
          >
            <span>{t("vaaState_" + key)}</span>
            <b>{me.counters[key]}</b>
          </button>
        ))}
      </div>

      <div className="vaaFilters">
        <label className="vaaSearch">
          <span>{t("vaaSearch")}</span>
          <div>
            <Search size={17} />
            <input
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder={t("vaaSearchHint")}
            />
          </div>
        </label>
        <label>
          <span>{t("villageName")}</span>
          <select
            value={filters.village}
            onChange={(event) => update("village", event.target.value)}
          >
            <option value="">{t("allVillages")}</option>
            {me.villages.map((village) => (
              <option key={village.village_key} value={village.village_key}>
                {village.village}
              </option>
            ))}
          </select>
        </label>
        <label>
          <span>{t("crop")}</span>
          <input
            value={filters.crop}
            onChange={(event) => update("crop", event.target.value)}
            placeholder={t("vaaCropHint")}
          />
        </label>
        <label>
          <span>{t("lossDate")}</span>
          <input
            type="date"
            value={filters.date}
            onChange={(event) => update("date", event.target.value)}
          />
        </label>
        <button
          type="button"
          className="plain vaaRefresh"
          onClick={refresh}
          disabled={loading}
        >
          <RotateCw size={16} className={loading ? "spin" : ""} />
          {t("refresh")}
        </button>
      </div>

      <p className="vaaShown">{t("vaaShown", { count: items.length, total })}</p>

      <div className="vaaList">
        {loading && !items.length && <p className="vaaEmpty">{t("loading")}</p>}
        {!loading && !items.length && (
          <p className="vaaEmpty">{t("noCases")}</p>
        )}
        {items.map((row) => (
          <button
            type="button"
            key={row.id}
            className={
              "vaaCase" +
              (row.overdue ? " isOverdue" : "") +
              " bucket-" +
              row.vaa_state
            }
            onClick={() => onSelect(row.id)}
          >
            <div className="vaaCaseTop">
              <strong>{row.id}</strong>
              <span className={"vaaChip " + row.vaa_state}>
                {t("vaaState_" + row.vaa_state)}
              </span>
            </div>
            <div className="vaaCaseMid">
              <span>
                {row.farmer_name || t("notShared")}
                <small>
                  <MapPin size={13} /> {row.village} · {t("survey")}{" "}
                  {row.survey_no}
                </small>
              </span>
              <span>
                {row.crop} · {t(row.damage_type)}
                <small>
                  <CalendarDays size={13} /> {t("lossDate")} {row.loss_date} ·{" "}
                  {row.photo_count}/3 {t("photosShort")}
                </small>
              </span>
            </div>
            <div className="vaaCaseBottom">
              <Countdown deadline={row.deadline} />
              <div className="vaaFlags">
                {row.flags.map((code) => (
                  <span key={code} className="vaaFlag">
                    <AlertTriangle size={13} /> {t(flagLabel(code))}
                  </span>
                ))}
              </div>
              <ChevronRight size={19} />
            </div>
          </button>
        ))}
      </div>
    </div>
  )
}
