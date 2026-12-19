import React, { useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import type { Session } from "./Tracking"
import { MapPin, Phone, UserRound } from "lucide-react"

type Profile = { name: string; phone: string }
type Details = {
  profile: Profile | null
  locations: { lat: number; lon: number; accuracy: number | null; source: string; photo?: number }[]
}
async function read(url: string, token: string) {
  const r = await fetch(url, { headers: { Authorization: "Bearer " + token }, cache: "no-store" })
  if (!r.ok) throw Error()
  return r.json()
}
export function FarmerContact({ api, token }: Session) {
  const { t } = useTranslation()
  const url = api + "/farmer/profile"
  const [profile, set] = useState<Profile | null>()
  const [error, fail] = useState(false)
  const [chat, setChat] = useState("")
  useEffect(() => {
    let active = true
    async function refresh() {
      if (document.hidden) return
      try {
        const p = await read(url, token)
        if (active) {
          set(p)
          fail(false)
        }
      } catch {
        if (active) fail(true)
      }
    }
    void refresh()
    const timer = setInterval(refresh, 15000)
    document.addEventListener("visibilitychange", refresh)
    return () => {
      active = false
      clearInterval(timer)
      document.removeEventListener("visibilitychange", refresh)
    }
  }, [url, token])
  async function share() {
    try {
      const r = await fetch(api + "/auth/connect", {
        method: "POST",
        headers: { Authorization: "Bearer " + token },
      })
      if (!r.ok) throw Error()
      const { url } = await r.json()
      if (!url?.startsWith("https://t.me/")) throw Error()
      location.href = url.replace("?start=help", "?start=profile")
    } catch {
      setChat("chatOffline")
    }
  }
  if (profile === undefined) return <p role="status">{t(error ? "unavailable" : "loading")}</p>
  return (
    <div className="readProfile">
      <dl>
        <div>
          <dt>
            <UserRound size={18} />
            {t("fullName")}
          </dt>
          <dd>{profile?.name || t("notShared")}</dd>
        </div>
        <div>
          <dt>
            <Phone size={18} />
            {t("mobile")}
          </dt>
          <dd>
            {profile?.phone ? <a href={"tel:" + profile.phone}>{profile.phone}</a> : t("notShared")}
          </dd>
        </div>
      </dl>
      {profile?.phone && !profile.name && <p>{t("nameHint")}</p>}
      {!profile?.phone && (
        <>
          <p>{t("missingMobile")}</p>
          <button type="button" onClick={share}>
            {t("sendContact")}
          </button>
        </>
      )}
      {(chat || error) && <p role="alert">{t(chat || "unavailable")}</p>}
    </div>
  )
}
export function OfficerContact({
  api,
  id,
  token,
  status,
}: Session & { id: string; status: string }) {
  const { t } = useTranslation(),
    url = api + "/officer/claims/" + id
  const [data, set] = useState<Details>(),
    [error, fail] = useState(false),
    [delivery, notify] = useState("")
  useEffect(() => {
    let active = true
    async function refresh() {
      if (document.hidden) return
      try {
        const d = await read(url + "/farmer", token)
        if (active) {
          set(d)
          fail(false)
        }
      } catch {
        if (active) fail(true)
      }
    }
    void refresh()
    const timer = window.setInterval(refresh, 20000)
    document.addEventListener("visibilitychange", refresh)
    return () => {
      active = false
      clearInterval(timer)
      document.removeEventListener("visibilitychange", refresh)
    }
  }, [url, token])
  useEffect(() => {
    let active = true,
      timer: number
    notify("")
    async function check() {
      try {
        const { delivery } = await read(url + "/delivery", token)
        if (!active) return
        notify(delivery || "")
        if (["pending", "sending", "retry"].includes(delivery))
          timer = window.setTimeout(check, 5000)
      } catch {
        if (active) notify("unknown")
      }
    }
    void check()
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [url, token, status])
  const p = data?.profile
  return (
    <div className="contactPanel">
      <div>
        <h3>
          <UserRound size={18} /> {t("callback")}
        </h3>
        {p ? (
          <>
            <b>{p.name || t("notShared")}</b>
            <a href={"tel:" + p.phone}>
              <Phone size={16} /> {p.phone}
            </a>
          </>
        ) : (
          t(error ? "unavailable" : data ? "notShared" : "loading")
        )}
        {delivery && <p role="status">Telegram · {t("notice_" + delivery)}</p>}
      </div>
      <div>
        <h3>
          <MapPin size={18} /> {t("fieldLocation")}
        </h3>
        {data?.locations.length
          ? data.locations.map((l, i) => (
              <div key={i}>
                {l.photo ? t("imageNumber", { index: l.photo }) : t("sharedPin")} ·{" "}
                {l.source === "exif"
                  ? "EXIF"
                  : l.source.startsWith("telegram")
                    ? "Telegram"
                    : l.photo
                      ? "GPS"
                      : ""}
                <a
                  target="_blank"
                  rel="noreferrer"
                  href={"https://www.google.com/maps?q=" + l.lat + "," + l.lon}
                >
                  {l.lat.toFixed(6)}, {l.lon.toFixed(6)}{" "}
                  {l.accuracy != null && " ±" + Math.round(l.accuracy) + " m"} ↗
                </a>
              </div>
            ))
          : t(error ? "unavailable" : data ? "notShared" : "loading")}
      </div>
    </div>
  )
}
