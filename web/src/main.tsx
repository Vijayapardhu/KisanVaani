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
import "./officer.css"
import "./mao.css"
import "./admin.css"
import { FarmerHome } from "./FarmerHome"
import { Officer } from "./Officer"
import { Vaa } from "./Vaa"
import { Insurer } from "./Insurer"
import { Command } from "./Command"
import { Admin } from "./Admin"

import { Mandals } from "./Mandals"

import { Access } from "./Access"
import { api } from "./Support"
import { Valley } from "./Valley"

const Mao = React.lazy(() => import("./Mao").then(m => ({default:m.Mao})))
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

type Role = "farmer" | "officer" | "admin" | "vaa" | "mao" | "dao" | "insurer_assessor"
type Session = {
  role: Role
  token: string
  refreshToken: string
  expiresIn: number
  browser?: string
  count: number
}
const link = new URLSearchParams(location.hash.slice(1)).get("access")
if (link) history.replaceState(null, "", location.pathname + location.search)

function loadSavedSession(): Session | null {
  try {
    const raw = sessionStorage.getItem("kv-session")
    if (!raw) return null
    const parsed = JSON.parse(raw)
    if (!parsed || !parsed.role || !parsed.token || !parsed.refreshToken) return null
    const obtained = Number(parsed.obtainedAt || 0)
    const now = Date.now()
    if (!obtained || obtained > now) return null
    const remainingMs = Number(parsed.expiresIn) * 1000 - (now - obtained)
    if (remainingMs <= 0) {
      clearSavedSession()
      return null
    }
    return {
      ...parsed,
      expiresIn: Math.max(1, Math.floor(remainingMs / 1000)),
    } as Session
  } catch {
    /* ignore */
  }
  return null
}
function saveSession(s: Session) {
  try {
    sessionStorage.setItem("kv-session", JSON.stringify({ ...s, obtainedAt: Date.now() }))
  } catch {
    /* ignore */
  }
}
function clearSavedSession() {
  try {
    sessionStorage.removeItem("kv-session")
  } catch {
    /* ignore */
  }
}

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
  const [loading, setLoading] = useState(true)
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
    const data = await res.json()
    if (data.role === "farmer") {
      const saved = await browserRequest("remember", data.access_token)
      await enter({ ...data, ...saved })
    } else {
      await browserRequest("logout")
      await enter(data)
    }
  }
  async function browserRequest(action: string, token?: string, refreshToken?: string) {
    const res = await fetch(api + "/auth/" + action, {
      method: "POST",
      cache: "no-store",
      credentials: "include",
      headers: {
        "X-KV-Session": "1",
        ...(token ? { Authorization: "Bearer " + token } : {}),
        ...(refreshToken ? { "Content-Type": "application/json" } : {}),
      },
      ...(refreshToken ? { body: JSON.stringify({ refresh_token: refreshToken }) } : {}),
    })
    if (!res.ok) throw Error(res.status === 401 ? "expired" : "unavailable")
    return res.json()
  }
  async function enter(data: {
    role: Session["role"]
    access_token: string
    refresh_token: string
    expires_in: number
    session_id?: string
    language?: string
  }) {
    const {
      role,
      access_token: token,
      refresh_token: refreshToken,
      expires_in: expiresIn,
      session_id: browser,
      language,
    } = data
    let count = 0
    if (role === "admin") {
      const r = await fetch(api + "/admin/users", { headers: { Authorization: "Bearer " + token } })
      if (!r.ok) throw Error("unavailable")
      count = (await r.json()).length
    }
    if (
      language &&
      Object.hasOwn(locales, language) &&
      (link || !localStorage.getItem("kv-language"))
    ) {
      document.documentElement.lang = language
      await i18n.changeLanguage(language)
    }
    const next = { role, token, refreshToken, expiresIn, browser, count }
    setSession(next)
    saveSession(next)
  }
  useEffect(() => {
    const start = link
      ? authenticate("/auth/whatsapp", { code: link })
      : loadSavedSession()
        ? Promise.resolve(setSession(loadSavedSession()!))
        : browserRequest("session").then(enter)
    start
      .catch((e) => {
        if (link || e.message !== "expired") setError(e.message)
      })
      .finally(() => setLoading(false))
  }, [])
  useEffect(() => {
    if (!session) return
    let active = true
    function expire() {
      clearSavedSession()
      setSession(undefined)
      setError("expired")
    }
    const refresh = async () => {
      try {
        let fresh: {
          access_token: string
          refresh_token: string
          expires_in: number
          session_id?: string
        }
        if (session.browser) {
          fresh = await browserRequest("session")
          if (active && fresh.session_id !== session.browser) {
            expire()
            return
          }
        } else {
          const response = await fetch(api + "/auth/refresh", {
            method: "POST",
            cache: "no-store",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ refresh_token: session.refreshToken }),
          })
          if (!response.ok) throw new Error("refresh failed")
          fresh = await response.json()
        }
        if (!active) return
        setSession({
          ...session,
          token: fresh.access_token,
          refreshToken: fresh.refresh_token,
          expiresIn: fresh.expires_in,
        })
      } catch {
        if (active) expire()
      }
    }
    const timer = setTimeout(refresh, Math.max(1000, session.expiresIn * 750))
    function sync(e: StorageEvent) {
      if (e.key === "kv-logout" && session?.browser) expire()
    }
    window.addEventListener("storage", sync)
    return () => {
      active = false
      clearTimeout(timer)
      window.removeEventListener("storage", sync)
    }
  }, [session])
  async function exit() {
    try {
      await browserRequest("logout", undefined, session?.refreshToken)
    } catch {
      window.alert(t("logoutFailed"))
      return
    }
    localStorage.setItem("kv-logout", String(Date.now()))
    history.replaceState(null, "", location.pathname)
    clearSavedSession()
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
  const portalRole = session.role
  return (
    <main className={`portal ${portalRole}Portal`}>
      <Header exit={exit} />
      <section className={session.role}>
        {session.role==="insurer_assessor"?<Insurer api={api} token={session.token}/>:session.role==="dao"?<Command api={api} token={session.token}/>:session.role === "officer" ? (
          <Officer api={api} token={session.token} />
        ) : session.role === "vaa" ? (
          <Vaa api={api} token={session.token} />
        ) : session.role === "mao" ? (
          <React.Suspense fallback={<p>{t("loading")}</p>}><Mao api={api} token={session.token} /></React.Suspense>
        ) : session.role === "farmer" ? (
          <FarmerHome api={api} token={session.token} />
        ) : session.role === "admin" ? (
          <AdminSwitch api={api} token={session.token} />
        ) : null}
      </section>
    </main>
  )
}

function Root(){
 const [demo,D]=useState<boolean>()
 const {t}=useTranslation()
 useEffect(()=>{fetch(api+"/mode",{cache:"no-store"}).then(r=>r.json()).then(v=>D(v.demo)).catch(()=>D(true))},[])
 return <>{demo!==false&&<strong style={{position:"fixed",bottom:0,left:0,zIndex:9999,padding:"5px 12px",background:"#ffda78",color:"#382600",pointerEvents:"none"}}>{t("demoData")}</strong>}<App/></>
}
createRoot(document.getElementById("root")!).render(<Root />)

function AdminSwitch(props:{api:string,token:string}){
 const [open,toggle]=useState(false)
 const {t}=useTranslation()
 return <><button onClick={()=>toggle(!open)}>{t(open?"admin":"commandTitle")}</button>{open?<Command {...props}/>:<Admin {...props}/>}</>
}
