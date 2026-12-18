import React, { useState } from "react"
import { createRoot } from "react-dom/client"
import i18n from "i18next"
import { initReactI18next, useTranslation } from "react-i18next"
import en from "./en.json"
import hi from "./hi.json"
import te from "./te.json"
import "./style.css"
import {Officer} from "./Officer"
import { Evidence } from "./Evidence"

void i18n.use(initReactI18next).init({
  resources: {en:{translation:en},hi:{translation:hi},te:{translation:te}},
  lng:"en", fallbackLng:false, interpolation:{escapeValue:false}
})

const routes = {farmer:"/claims", officer:"/officer/summary", admin:"/admin/users"}
type Role = keyof typeof routes
type Summary = {role:Role, count:number, token:string, ids:string[]}
const api = location.pathname.startsWith("/portal/") ? location.origin : "http://localhost:8000"

async function signIn(form: FormData): Promise<Summary> {
  const login = await fetch(api+"/login", {
    method:"POST", headers:{"Content-Type":"application/json"},
    body:JSON.stringify(Object.fromEntries(form))
  })
  if (!login.ok) throw new Error(login.status === 401 ? "invalid" : "unavailable")
  const {role, access_token}: {role:Role, access_token:string} = await login.json()
  const response = await fetch(api+routes[role], {headers:{Authorization:"Bearer "+access_token}})
  if (!response.ok) throw new Error("unavailable")
  const data = await response.json()
  return {role,token:access_token,ids:role==="farmer"?data.map((row:{id:string})=>row.id):[], count:role === "officer" ? Object.values<number>(data).reduce((a,b)=>a+b,0) : data.length}
}

function App() {
  const {t} = useTranslation()
  const [result,setResult] = useState<Summary>()
  const [error,setError] = useState("")
  const [busy,setBusy] = useState(false)

  async function submit(event:React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError("")
    try {
      setResult(await signIn(new FormData(event.currentTarget)))
    } catch (err) {
      setError(err instanceof Error && err.message === "invalid" ? "invalid" : "unavailable")
    } finally {
      setBusy(false)
    }
  }

  return <main>
    <header><strong>{t("brand")}</strong>
      <select aria-label={t("language")} value={i18n.language} onChange={e=>{
        document.documentElement.lang=e.target.value
        void i18n.changeLanguage(e.target.value)
      }}>
        {Object.entries({en,hi,te}).map(([key,item])=>
          <option key={key} value={key}>{item.native}</option>)}
      </select>
    </header>
    <section className={result?.role==="officer"?"officer":""}>
      <svg viewBox="0 0 80 60" width="74" aria-hidden="true">
        <circle cx="52" cy="20" r="15" fill="#f9b644"/>
        <path fill="#167152" d="M38 57Q40 22 5 20Q7 48 34 48V57M41 57Q39 29 75 29Q71 51 45 51V57"/>
      </svg>
      <h1>{t(result ? result.role : "title")}</h1>
      {result ? <>
        {result.role==="officer"?<Officer api={api} token={result.token}/>:<p>{t(result.role+"Count")} <b>{result.count}</b></p>}
        {result.role==="farmer" && <Evidence api={api} token={result.token} ids={result.ids}/>}
        <button className="secondary" onClick={()=>setResult(undefined)}>{t("out")}</button>
      </> : <form onSubmit={submit}>
        <label>{t("user")}<input required name="username" autoComplete="username" autoCapitalize="none"/></label>
        <label>{t("password")}<input required name="password" type="password" autoComplete="current-password"/></label>
        {error && <p role="alert">{t(error)}</p>}
        <button disabled={busy}>{t(busy?"busy":"enter")}</button>
      </form>}
    </section>
  </main>
}

createRoot(document.getElementById("root")!).render(<App/>)
