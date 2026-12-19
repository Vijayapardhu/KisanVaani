import React, {useEffect, useRef, useState} from "react"
import {useTranslation} from "react-i18next"

import {Track} from "./Tracking"
import {Report,type Check} from "./Report"
type Props = {api:string,token:string,ids:string[],closed?:boolean}
type LocationFix = {latitude:number,longitude:number,accuracy:number}
type Shot = {file:File,url:string}

const ERRORS = new Set([
  "jpegOnly","missingExif","tooLarge","sameFile","photoCount","alreadyUploaded",
  "weatherError","locationWeak","locationStale","expired","unavailable",
])

function errorKey(value:unknown):string {
  return typeof value==="string" && ERRORS.has(value) ? value : "unavailable"
}

function Manual({url,token,onResult}:{url:string,token:string,onResult:(result:Check)=>void}) {
  const {t}=useTranslation()
  const [error,setError]=useState("")
  const [busy,setBusy]=useState(false)
  const [count,setCount]=useState(0)

  async function submit(event:React.FormEvent<HTMLFormElement>){
    event.preventDefault()
    setBusy(true)
    setError("")
    try {
      const response=await fetch(url+"/evidence",{method:"POST",
        headers:{Authorization:"Bearer "+token},body:new FormData(event.currentTarget)})
      const data=await response.json()
      if (response.ok) onResult(data as Check)
      else setError(response.status===401?"expired":errorKey(data.detail))
    } catch {
      setError("unavailable")
    } finally {
      setBusy(false)
    }
  }

  return <form onSubmit={submit}>
    <label>{t("originals")}
      <input type="file" name="photos" accept="image/jpeg" multiple required
        aria-describedby="rules" disabled={busy}
        onChange={event=>{setCount(event.target.files?.length??0);setError("")}}/>
    </label>
    <p id="rules">{t("photoCount")} {t("limits")}</p>
    <p aria-live="polite">{t("selected",{count})}</p>
    {error && <p role="alert">{t(error)}</p>}
    <button className="submit" disabled={busy||count<3||count>6}>
      {t(busy?"working":"upload")}
    </button>
  </form>
}

function Live({url,token,onResult}:{url:string,token:string,onResult:(result:Check)=>void}) {
  const {t}=useTranslation()
  const video=useRef<HTMLVideoElement>(null)
  const stream=useRef<MediaStream|null>(null)
  const watch=useRef<number|null>(null)
  const shotsRef=useRef<Shot[]>([])
  const [open,setOpen]=useState(false)
  const [starting,setStarting]=useState(false)
  const [busy,setBusy]=useState(false)
  const [fix,setFix]=useState<LocationFix|null>(null)
  const [shots,setShots]=useState<Shot[]>([])
  const [cameraError,setCameraError]=useState("")
  const [locationError,setLocationError]=useState("")
  const [error,setError]=useState("")

  function cleanup(){
    if (watch.current!==null) {
      navigator.geolocation.clearWatch(watch.current)
      watch.current=null
    }
    stream.current?.getTracks().forEach(track=>track.stop())
    stream.current=null
    shotsRef.current.forEach(shot=>URL.revokeObjectURL(shot.url))
  }

  useEffect(()=>()=>cleanup(),[])
  useEffect(()=>{
    const element=video.current
    if (!open||!element||!stream.current) return
    element.srcObject=stream.current
    void element.play().catch(()=>setCameraError("liveUnsupported"))
  },[open])

  function close(){
    cleanup()
    shotsRef.current=[]
    setShots([])
    setFix(null)
    setOpen(false)
    setError("")
  }

  function keep(next:Shot[]){
    shotsRef.current=next
    setShots(next)
  }

  async function start(){
    setCameraError("")
    setLocationError("")
    setError("")
    if (!navigator.mediaDevices?.getUserMedia||!navigator.geolocation) {
      setCameraError("liveUnsupported")
      return
    }
    setStarting(true)
    watch.current=navigator.geolocation.watchPosition(
      position=>{
        setFix({
          latitude:position.coords.latitude,
          longitude:position.coords.longitude,
          accuracy:position.coords.accuracy,
        })
        setLocationError("")
      },
      problem=>{
        setFix(null)
        setLocationError(problem.code===1?"liveDenied":"liveNoLocation")
      },
      {enableHighAccuracy:true,maximumAge:0,timeout:15000})
    try {
      const media=await navigator.mediaDevices.getUserMedia({
        audio:false,
        video:{facingMode:{ideal:"environment"},width:{ideal:1920},height:{ideal:1080}},
      })
      stream.current=media
      setOpen(true)
    } catch (problem) {
      cleanup()
      setCameraError(problem instanceof DOMException&&problem.name==="NotAllowedError"
        ? "liveDenied" : "liveUnsupported")
    } finally {
      setStarting(false)
    }
  }

  function capture(){
    const element=video.current
    if (!element||!element.videoWidth||!fix||fix.accuracy>500||shotsRef.current.length>=3) return
    const scale=Math.min(1,1600/Math.max(element.videoWidth,element.videoHeight))
    const canvas=document.createElement("canvas")
    canvas.width=Math.round(element.videoWidth*scale)
    canvas.height=Math.round(element.videoHeight*scale)
    const context=canvas.getContext("2d")
    if (!context) {
      setError("jpegOnly")
      return
    }
    context.drawImage(element,0,0,canvas.width,canvas.height)
    canvas.toBlob(blob=>{
      if (!blob) {
        setError("jpegOnly")
        return
      }
      const url=URL.createObjectURL(blob)
      const next=[...shotsRef.current,{
        file:new File([blob],`live-${Date.now()}.jpg`,{type:"image/jpeg"}),
        url,
      }]
      if (shotsRef.current.length>=3) URL.revokeObjectURL(url)
      else keep(next)
    },"image/jpeg",0.92)
  }

  function remove(index:number){
    const target=shots[index]
    if (target) URL.revokeObjectURL(target.url)
    keep(shots.filter((_,position)=>position!==index))
  }

  async function submit(){
    if (!fix||shots.length!==3) return
    setBusy(true)
    setError("")
    try {
      const form=new FormData()
      form.append("latitude",String(fix.latitude))
      form.append("longitude",String(fix.longitude))
      form.append("accuracy",String(fix.accuracy))
      form.append("captured_at",String(Date.now()))
      shots.forEach((shot,index)=>form.append("photos",shot.file,`live-${index+1}.jpg`))
      const response=await fetch(url+"/evidence/live",{method:"POST",
        headers:{Authorization:"Bearer "+token},body:form})
      const data=await response.json()
      if (response.ok) {
        const result=data as Check
        close()
        onResult(result)
      } else {
        setError(response.status===401?"expired":errorKey(data.detail))
      }
    } catch {
      setError("unavailable")
    } finally {
      setBusy(false)
    }
  }

  const ready=fix!==null&&fix.accuracy<=500
  return <section className="live" aria-labelledby="live-title">
    <h2 id="live-title">{t("liveTitle")}</h2>
    <p>{t("liveHint")}</p>
    {!open&&<button type="button" className="submit" onClick={()=>void start()}
      disabled={starting||busy}>
      {t(starting?"liveStarting":"liveStart")}
    </button>}
    {cameraError&&<p role="alert">{t(cameraError)}</p>}
    {open&&<div className="live-camera">
      <video ref={video} autoPlay playsInline muted aria-label={t("liveCamera")}/>
      <p role="status">{fix
        ? t("liveLocation",{accuracy:Math.round(fix.accuracy)})
        : t(locationError||"liveLocating")}</p>
      {fix&&fix.accuracy>100&&<p className="muted">{t("liveApprox")}</p>}
      {shots.length>0&&<div className="live-shots">
        {shots.map((shot,index)=><figure key={shot.url}>
          <img src={shot.url} alt={t("imageNumber",{index:index+1})}/>
          <button type="button" className="exit" onClick={()=>remove(index)} disabled={busy}
            aria-label={t("liveRemove",{count:index+1})}>×</button>
        </figure>)}
      </div>}
      <p aria-live="polite">{t("liveCaptured",{count:shots.length})}</p>
      {error&&<p role="alert">{t(error)}</p>}
      <div className="live-actions">
        {shots.length<3?
          <button type="button" className="submit" onClick={capture}
            disabled={busy||!ready}>
            {t("liveCapture",{count:shots.length+1})}
          </button>:
          <button type="button" className="submit" onClick={()=>void submit()}
            disabled={busy||!ready}>
            {t(busy?"checking":"liveUpload")}
          </button>}
        <button type="button" className="exit" onClick={close} disabled={busy}>
          {t("close")}
        </button>
      </div>
    </div>}
  </section>
}

function Capture({url,token,onResult}:{url:string,token:string,onResult:(result:Check)=>void}) {
  const {t}=useTranslation()
  return <>
    <Live url={url} token={token} onResult={onResult}/>
    <details className="manual">
      <summary>{t("manualOriginal")}</summary>
      <Manual url={url} token={token} onResult={onResult}/>
    </details>
  </>
}

function Upload({url,token,saved}:{url:string,token:string,saved:()=>void}) {
  const {t}=useTranslation()
  const [result,setResult]=useState<Check|null>(null)
  const [error,setError]=useState("")
  const [busy,setBusy]=useState(true)
  const [ready,setReady]=useState(false)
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

  return <>
    {result ? <Report result={result}/> : ready && <Capture url={url} token={token}
      onResult={value=>{setResult(value);saved()}}/>}
    {busy && <p role="status">{t("checking")}</p>}
    {error && <p role="alert">{t(error)}</p>}
  </>
}

export function Evidence({api,token,ids,closed}:Props) {
  const {t}=useTranslation()
  const [revision,refresh]=useState(0)
  const requested=ids.length===1?ids[0]:new URLSearchParams(location.search).get("claim")
  const [id,setId]=useState(requested===null ? ids[0] : ids.includes(requested)?requested:"")
  if (!ids.length) return <p>{t("noClaims")}</p>
  return <div className="evidence">
    {ids.length>1&&<label>{t("claim")}
      <select value={id} onChange={e=>setId(e.target.value)}>
        {!id && <option value="" disabled>{t("choose")}</option>}
        {ids.map(key=><option key={key}>{key}</option>)}
      </select>
    </label>}
    {id ? <><Track key={id} api={api} id={id} token={token} revision={revision}/>{!closed&&<Upload key={"upload"+id} url={api+"/claims/"+id} token={token} saved={()=>refresh(n=>n+1)}/>}</> :
      <p role="alert">{t("unknownClaim")}</p>}
  </div>
}
