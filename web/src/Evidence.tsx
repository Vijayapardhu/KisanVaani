import React, {useEffect, useState} from "react"
import {useTranslation} from "react-i18next"

type Props = {api:string,token:string,ids:string[]}
type Check = {
  outcome:"flag"|"pass", reasons:string[],
  weather:{days:number,rain_mm:number|null,max_c:number|null,max_kmh:number|null},
  photos:{id:number,label:string,confidence:number}[]
}

function Report({result}:{result:Check}) {
  const {t} = useTranslation()
  const w=result.weather
  return <article aria-live="polite">
    <h2>{t(result.outcome)}</h2>
    {result.reasons.length>0 && <ul>{result.reasons.map(reason=>
      <li key={reason}>{t(reason)}</li>)}</ul>}
    <h3>{t("predictions")}</h3>
    <ol>{result.photos.map(photo=><li key={photo.id}>
      {t(photo.label)} · {Math.round(photo.confidence*100)}%
    </li>)}</ol>
    <h3>{t("weather")} ({w.days}/7)</h3>
    {w.days>0 && <p>{t("weatherValues",{rain:w.rain_mm,temp:w.max_c,wind:w.max_kmh})}</p>}
    <a href="https://open-meteo.com/" target="_blank" rel="noreferrer">{t("weatherCredit")}</a>
  </article>
}

function Upload({url,token}:{url:string,token:string}) {
  const {t}=useTranslation()
  const [result,setResult]=useState<Check|null>(null)
  const [error,setError]=useState("")
  const [busy,setBusy]=useState(true)
  const [ready,setReady]=useState(false)
  const [count,setCount]=useState(0)
  useEffect(()=>{
    const controller=new AbortController()
    async function read(){
      try {
        const response=await fetch(url+"/verification",{
          headers:{Authorization:"Bearer "+token},signal:controller.signal})
        if (!response.ok) throw new Error()
        setResult(await response.json())
        setReady(true)
      } catch {
        if (!controller.signal.aborted) setError("unavailable")
      } finally {
        if (!controller.signal.aborted) setBusy(false)
      }
    }
    void read()
    return ()=>controller.abort()
  },[url,token])

  async function submit(event:React.FormEvent<HTMLFormElement>){
    event.preventDefault()
    setBusy(true)
    setError("")
    try {
      const response=await fetch(url+"/evidence",{method:"POST",
        headers:{Authorization:"Bearer "+token},body:new FormData(event.currentTarget)})
      const data=await response.json()
      if (response.ok) setResult(data)
      else setError(response.status===401?"expired":i18nKey(data.detail))
    } catch {
      setError("unavailable")
    } finally {
      setBusy(false)
    }
  }

  function i18nKey(key:unknown):string {
    const allowed=["jpegOnly","missingExif","tooLarge","sameFile","photoCount","alreadyUploaded","weatherError"]
    return typeof key==="string" && allowed.includes(key)?key:"unavailable"
  }

  return <>
    {result ? <Report result={result}/> : ready && <form onSubmit={submit}>
      <label>{t("originals")}
        <input type="file" name="photos" accept="image/jpeg" multiple required
          aria-describedby="rules" disabled={busy}
          onChange={event=>{setCount(event.target.files?.length??0);setError("")}}/>
      </label>
      <p id="rules">{t("photoCount")} {t("limits")}</p>
      <p aria-live="polite">{t("selected",{count})}</p>
      <button disabled={busy||count<3||count>6}>{t("upload")}</button>
    </form>}
    {busy && <p role="status">{t("checking")}</p>}
    {error && <p role="alert">{t(error)}</p>}
  </>
}

export function Evidence({api,token,ids}:Props) {
  const {t}=useTranslation()
  const requested=new URLSearchParams(location.search).get("claim")
  const [id,setId]=useState(requested===null ? ids[0] : ids.includes(requested)?requested:"")
  if (!ids.length) return <p>{t("noClaims")}</p>
  return <div className="evidence">
    <label>{t("claim")}
      <select value={id} onChange={e=>setId(e.target.value)}>
        {!id && <option value="" disabled>{t("choose")}</option>}
        {ids.map(key=><option key={key}>{key}</option>)}
      </select>
    </label>
    {id ? <Upload key={id} url={api+"/claims/"+id} token={token}/> :
      <p role="alert">{t("unknownClaim")}</p>}
  </div>
}
