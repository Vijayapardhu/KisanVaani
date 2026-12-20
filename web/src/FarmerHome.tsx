import React, { useState, useEffect } from "react"
import { useTranslation } from "react-i18next"
import { ArrowLeft, ChevronRight, Files, UserRound, Wheat, Download } from "lucide-react"
import { FarmerContact } from "./Contact"
import { Evidence } from "./Evidence"
import { Support } from "./Support"
import { request, reason, type Session } from "./Tracking"
import "./farmer.css"

type Claim = {
  id: string
  status: string
  crop: string
  village: string
  survey_no: string
  area_acres: number
  loss_date: string
}
function Receipt({ api, token, id }: Session & { id: string }) {
  const { t } = useTranslation()
  const [busy, setBusy] = useState(false)
  const [error, fail] = useState("")
  async function download() {
    setBusy(true)
    fail("")
    try {
      const response = await request(api + "/claims/" + id + "/receipt", token)
      const link = document.createElement("a")
      link.href = URL.createObjectURL(await response.blob())
      link.download = id + ".pdf"
      link.click()
      window.setTimeout(() => URL.revokeObjectURL(link.href), 30000)
    } catch (e) {
      fail(reason(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <button className="receiptButton" disabled={busy} onClick={download}>
        <Download size={17} />
        {t(busy ? "working" : "getReceipt")}
      </button>
      {error && <p role="alert">{t(error)}</p>}
    </>
  )
}
export function FarmerHome({ api, token }: Session) {
  const { t } = useTranslation()
  const [claims, setClaims] = useState<Claim[]>()
  const [error, fail] = useState("")
  const confirm = React.useRef<HTMLDialogElement>(null)
  const appealRef = React.useRef<HTMLDialogElement>(null)
  const [busy, setBusy] = useState(false)
  const [withdrawError, setWithdrawError] = useState("")
  const [appealReason, setAppealReason] = useState("")
  const [appealError, setAppealError] = useState("")
  const [profile, showProfile] = useState(false)
  const [selected, select] = useState(new URLSearchParams(location.search).get("claim") || "")
  useEffect(() => {
    let active = true
    async function load() {
      if (document.hidden) return
      try {
        const data: Claim[] = await (await request(api + "/farmer/land", token)).json()
        if (active) {
          setClaims(data.sort((a, b) => b.id.localeCompare(a.id)))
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
  }, [api, token])
  const current = claims?.find((c) => c.id === selected)
  async function withdraw() {
    if (!current || busy) return
    setBusy(true)
    try {
      const response = await fetch(api + "/claims/" + current.id + "/withdraw", {
        method: "POST",
        headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" },
        body: JSON.stringify({ confirm: true }),
      })
      if (!response.ok)
        throw Error(
          response.status === 409
            ? "conflict"
            : response.status === 401
              ? "expired"
              : "unavailable",
        )
      setClaims((list) =>
        list?.map((c) => (c.id === current.id ? { ...c, status: "withdrawn" } : c)),
      )
      confirm.current?.close()
    } catch (e) {
      setWithdrawError(reason(e))
    } finally {
      setBusy(false)
    }
  }
  async function appeal() {
    if (!current || busy) return
    if (!appealReason.trim()) {
      setAppealError(t("appealReason"))
      return
    }
    setBusy(true)
    setAppealError("")
    try {
      const response = await fetch(api + "/claims/" + current.id + "/appeal", {
        method: "POST",
        headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" },
        body: JSON.stringify({ reason: appealReason }),
      })
      if (!response.ok)
        throw Error(
          response.status === 409
            ? "conflict"
            : response.status === 401
              ? "expired"
              : "unavailable",
        )
      setClaims((list) =>
        list?.map((c) => (c.id === current.id ? { ...c, status: "appeal_review" } : c)),
      )
      appealRef.current?.close()
      setAppealReason("")
    } catch (e) {
      setAppealError(reason(e))
    } finally {
      setBusy(false)
    }
  }
  function open(id: string) {
    setWithdrawError("")
    select(id)
    history.replaceState(
      null,
      "",
      location.pathname + (id ? "?claim=" + encodeURIComponent(id) : ""),
    )
  }
  return (
    <div className="farmerHome">
      <div className="farmerBanner">
        <h1>{t("farmer")}</h1>
        <Support token={token} />
      </div>
      <nav>
        <button
          aria-pressed={!profile}
          onClick={() => {
            showProfile(false)
            open("")
          }}
        >
          <Files size={20} />
          {t("farmerCount")} {claims?.length}
        </button>
        <button
          aria-pressed={profile}
          onClick={() => {
            showProfile(true)
            open("")
          }}
        >
          <UserRound size={20} />
          {t("myContact")}
        </button>
      </nav>
      <div
        className="portalScroll"
        key={profile ? "profile" : selected || "claims"}
        tabIndex={0}
        role="region"
        aria-label={profile ? t("myContact") : selected || t("farmerCount")}
      >
        {profile ? (
          <>
            <FarmerContact api={api} token={token} />
            <h2>{t("farmRecords")}</h2>
            {error && <p role="alert">{t(error)}</p>}
            {claims?.length === 0 && <p>{t("noClaims")}</p>}
            {claims?.map((c) => (
              <article className="farmRecord" key={c.id}>
                <div className="line">
                  <b>{c.id}</b>
                  <span className={"chip " + c.status}>{t(c.status)}</span>
                </div>
                <dl>
                  {[
                    ["villageName", c.village],
                    ["survey", c.survey_no],
                    ["crop", c.crop],
                    ["affectedArea", c.area_acres + " " + t("acres")],
                    ["lossDate", c.loss_date],
                  ].map(([label, value]) => (
                    <div key={label}>
                      <dt>{t(label)}</dt>
                      <dd>{value}</dd>
                    </div>
                  ))}
                </dl>
                <button
                  className="plain"
                  onClick={() => {
                    showProfile(false)
                    open(c.id)
                  }}
                >
                  {t("photosMap")} ↗
                </button>
                <Receipt api={api} token={token} id={c.id} />
              </article>
            ))}
          </>
        ) : (
          <>
            {error && <p role="alert">{t(error)}</p>}
            {!claims ? (
              !error && <p>{t("loading")}</p>
            ) : selected ? (
              <>
                <button className="plain backClaim" onClick={() => open("")}>
                  <ArrowLeft size={18} />
                  {t("farmerCount")}
                </button>
                <h2>{selected}</h2>
                {current&&<ReviewClock key={selected+current.status} api={api} token={token} id={selected}/>}
                {current ? (
                  <>
                    <Receipt key={selected} api={api} token={token} id={selected} />
                    <Evidence
                      key={current.id + current.status}
                      api={api}
                      token={token}
                      ids={[selected]}
                      closed={current.status === "withdrawn"}
                    />
                    {["submitted", "under_review"].includes(current.status) && (
                      <>
                        <button
                          className="withdrawLink"
                          onClick={() => {
                            setWithdrawError("")
                            confirm.current?.showModal()
                          }}
                        >
                          {t("withdraw")}
                        </button>
                        <dialog
                          ref={confirm}
                          aria-labelledby="withdrawTitle"
                          onCancel={(e) => {
                            if (busy) e.preventDefault()
                          }}
                        >
                          <h2 id="withdrawTitle">{t("withdraw")}</h2>
                          <p>{t("withdrawWarning", { id: current.id })}</p>
                          {withdrawError && <p role="alert">{t(withdrawError)}</p>}
                          <button disabled={busy} onClick={() => confirm.current?.close()}>
                            {t("keepClaim")}
                          </button>
                          <button className="withdrawConfirm" disabled={busy} onClick={withdraw}>
                            {t(busy ? "working" : "withdrawYes")}
                          </button>
                        </dialog>
                      </>
                    )}
                    {current.status === "rejected" && (
                      <>
                        <button
                          className="withdrawLink appealLink"
                          onClick={() => {
                            setAppealError("")
                            setAppealReason("")
                            appealRef.current?.showModal()
                          }}
                        >
                          {t("appeal")}
                        </button>
                        <dialog
                          ref={appealRef}
                          aria-labelledby="appealTitle"
                          onCancel={(e) => {
                            if (busy) e.preventDefault()
                          }}
                        >
                          <h2 id="appealTitle">{t("appeal")}</h2>
                          <p>{t("appealWarning", { id: current.id })}</p>
                          <div className="formLine">
                            <label>{t("appealReason")}</label>
                            <textarea
                              value={appealReason}
                              onChange={(e) => setAppealReason(e.target.value)}
                              rows={3}
                              maxLength={500}
                              required
                            />
                          </div>
                          {appealError && <p role="alert">{t(appealError)}</p>}
                          <button disabled={busy} onClick={() => appealRef.current?.close()}>
                            {t("keepClaim")}
                          </button>
                          <button className="withdrawConfirm appealConfirm" disabled={busy} onClick={appeal}>
                            {t(busy ? "working" : "appealYes")}
                          </button>
                        </dialog>
                      </>
                    )}
                  </>
                ) : (
                  <p>{t("unknownClaim")}</p>
                )}
              </>
            ) : claims.length ? (
              claims.map((c) => (
                <button className="farmerClaim" key={c.id} onClick={() => open(c.id)}>
                  <Wheat size={24} />
                  <b>{c.id}</b>
                  <span className={"chip " + c.status}>{t(c.status)}</span>
                  <ChevronRight size={18} />
                </button>
              ))
            ) : (
              <p className="emptyClaims">
                <Wheat size={36} />
                {t("noClaims")}
              </p>
            )}
          </>
        )}
      </div>
    </div>
  )
}

function ReviewClock({id,api,token}:Session&{id:string}){
 const {t}=useTranslation()
 const [data,D]=useState<any>()
 useEffect(()=>{
  let live=true
  const load=()=>request(api+"/claims/"+id,token).then(r=>r.json()).then(d=>live&&D(d)).catch(()=>live&&D(null))
  load();const timer=setInterval(load,60000)
  return()=>{live=false;clearInterval(timer)}
 },[api,token,id])
 if(!data)return <p>{t(data===null?"unavailable":"loading")}</p>
 const s=data.sla
 return <>{s.limit_hours&&<p>◷ {t(s.stage)} · {t("reviewHours")} {s.hours_in_stage}/{s.limit_hours} · {t("escalatedLevel")} {s.escalated_level}</p>}
 {data.requests.map((m:string,i:number)=><blockquote key={i}>{m}</blockquote>)}</>
}
