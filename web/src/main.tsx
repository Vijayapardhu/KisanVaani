import React, { useEffect, useState } from "react"
import { createRoot } from "react-dom/client"
import i18n from "i18next"
import { initReactI18next, useTranslation } from "react-i18next"
import { Globe2, LogOut, ChevronDown } from "lucide-react"
import en from "./en.json"
import hi from "./hi.json"
import te from "./te.json"
import "./style.css"
import "./portal.css"
import { Officer } from "./Officer"
import { Evidence } from "./Evidence"
import { Access } from "./Access"
import { Support, api } from "./Support"
import { Valley } from "./Valley"

const locales = { en, hi, te }
const language = localStorage.getItem("kv-language")
const lng = language && Object.hasOwn(locales, language) ? language : "en"
document.documentElement.lang = lng
void i18n.use(initReactI18next).init({
  resources: { en: { translation: en }, hi: { translation: hi }, te: { translation: te } },
  lng,
  fallbackLng: false,
  interpolation: { escapeValue: false },
})

type Session = { role: "farmer" | "officer" | "admin"; token: string; ids: string[]; count: number }
const link = new URLSearchParams(location.hash.slice(1)).get("access")
if (link) history.replaceState(null, "", location.pathname + location.search)

function Header({ exit }: { exit?: () => void }) {
  const { t } = useTranslation()
  return (
    <header className="mast">
      <div className="brand">
        <svg viewBox="0 0 48 48" width="43" aria-hidden="true">
          <circle fill="#f3ab32" cx="24" cy="13" r="9" />
          <path d="M2 14Q25 15 24 42Q2 40 2 14M46 14Q25 16 26 42Q46 41 46 14" fill="#116347" />
          <path d="M10 24Q22 30 24 44Q29 31 39 24" fill="none" stroke="#fff9df" strokeWidth="2.2" />
        </svg>
        {t("brand")}
      </div>
      <div className="tools">
        <div className="locale">
          <Globe2 size={17} />
          <select
            aria-label={t("language")}
            value={i18n.language}
            onChange={(e) => {
              localStorage.setItem("kv-language", e.target.value)
              document.documentElement.lang = e.target.value
              void i18n.changeLanguage(e.target.value)
            }}
          >
            {Object.entries(locales).map(([key, item]) => (
              <option key={key} value={key}>
                {item.native}
              </option>
            ))}
          </select>
          <ChevronDown size={16} />
        </div>
        {exit && (
          <button className="exit" onClick={exit} aria-label={t("out")}>
            <LogOut size={18} />
            <span>{t("out")}</span>
          </button>
        )}
      </div>
    </header>
  )
}

function App() {
  const { t } = useTranslation()
  const [session, setSession] = useState<Session>()
  const [error, setError] = useState("")
  const [loading, setLoading] = useState(!!link)
  async function authenticate(route: string, body: Record<string, string>) {
    let res: Response
    try {
      res = await fetch(api + route, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      })
    } catch {
      throw new Error("unavailable")
    }
    if (!res.ok)
      throw new Error(
        res.status === 429
          ? "slowDown"
          : res.status === 409
            ? "usernameTaken"
            : route === "/auth/whatsapp"
              ? "expiredLink"
              : res.status === 401
                ? "invalid"
                : res.status === 422
                  ? "checkFields"
                  : "unavailable",
      )
    const { role, access_token: token } = await res.json()
    let ids: string[] = [],
      count = 0
    if (role !== "officer") {
      const data = await fetch(api + (role === "farmer" ? "/claims" : "/admin/users"), {
        headers: { Authorization: "Bearer " + token },
      })
      if (!data.ok) throw new Error("unavailable")
      const rows = await data.json()
      if (role === "farmer") ids = rows.map((row: { id: string }) => row.id).reverse()
      count = rows.length
    }
    setSession({ role, token, ids, count })
  }
  useEffect(() => {
    if (link)
      authenticate("/auth/whatsapp", { code: link })
        .catch((e) => setError(e.message))
        .finally(() => setLoading(false))
  }, [])
  useEffect(() => {
    if (!session) return
    const timer = setTimeout(() => {
      setSession(undefined)
      setError("expired")
    }, 30 * 60000)
    return () => clearTimeout(timer)
  }, [session])
  function exit() {
    history.replaceState(null, "", location.pathname)
    setSession(undefined)
    setError("")
  }
  if (!session)
    return (
      <main className="entry">
        <Header />
        <aside className="hero">
          <div className="intro">
            <h2>
              {t("hero")}
              <br />
              <em>{t("heroAccent")}</em>
            </h2>
            <p>{t("heroNote")}</p>
          </div>
          <Valley />
        </aside>
        <div className="entryForm">
          {loading ? (
            <p role="status">{t("working")}</p>
          ) : (
            <Access authenticate={authenticate} initialError={error} />
          )}
        </div>
      </main>
    )
  return (
    <main className="portal">
      <Header exit={exit} />
      <section className={session.role}>
        <h1>{t(session.role)}</h1>
        {session.role === "officer" ? (
          <Officer api={api} token={session.token} />
        ) : (
          <>
            <div className="line">
              <b>
                {t(session.role + "Count")} · {session.count}
              </b>
              {session.role === "farmer" && <Support token={session.token} />}
            </div>
            {session.role === "farmer" && (
              <Evidence api={api} token={session.token} ids={session.ids} />
            )}
          </>
        )}
      </section>
    </main>
  )
}

createRoot(document.getElementById("root")!).render(<App />)
