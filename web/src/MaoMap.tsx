import { useEffect, useRef, useState } from "react"
import { useTranslation } from "react-i18next"
import L from "leaflet"
import "leaflet/dist/leaflet.css"
import type { Item, Village } from "./MaoDashboard"

const areaColors = ["#f2f4ee","#ffe79c","#ffb96b","#ff7f50","#d84315"]
const areaLabels = ["0","1–14","15–29","30–39","40+"]
const areaBand = (n:number)=>n===0?0:n<15?1:n<30?2:n<40?3:4
const colors = ["#fecaca","#fca5a5","#ef4444","#991b1b"]
const band = (count:number) => count<5 ? 0 : count<15 ? 1 : count<30 ? 2 : 3
const labels = ["1–4","5–14","15–29","30+"]
type Coord = [number, number]
type Position = {latitude:number; longitude:number}

function createMap(el:HTMLDivElement, detail=false) {
  const map = L.map(el, {trackResize:false, zoomAnimation:false, fadeAnimation:false, scrollWheelZoom:false, zoomSnap:0.1, maxZoom:18, minZoom:2})
  const tiles = import.meta.env?.VITE_MAO_TILE_URL
  if (tiles) L.tileLayer(tiles, {attribution:import.meta.env.VITE_MAO_TILE_CREDIT || "",maxZoom:18}).addTo(map)
  L.control.scale({imperial:false}).addTo(map)
  let active = true
  const observer = new ResizeObserver(()=>{ if (active) map.invalidateSize() })
  observer.observe(el)
  map.once("unload",()=>{active=false;observer.disconnect()})
  return map
}

/* ---------- Field site inspection (claim detail) ---------- */
export function ClaimLocation({photos,pin}:{photos:Position[];pin?:Position|null}) {
  const {t} = useTranslation()
  const el = useRef<HTMLDivElement>(null)
  const valid = (p:Position) => Math.abs(p.latitude)<=85 && Math.abs(p.longitude)<=180 && !!(p.latitude || p.longitude)
  useEffect(()=>{
    if (!el.current) return
    const map = createMap(el.current,true)
    const bounds = L.latLngBounds([])
    const items = [...photos.map((p,i)=>({p,i,kind:"photo" as const})), ...(pin?[{p:pin,i:-1,kind:"pin" as const}]:[])].filter(x=>valid(x.p))
    for (const {p,i,kind} of items) {
      const center:Coord = [p.latitude,p.longitude]
      bounds.extend(center)
      const isPin = kind==="pin"
      const marker = L.circleMarker(center,{
        radius: isPin ? 11 : 7,
        color: isPin ? "#b91c1c" : "#15803d",
        weight: 2.5,
        fillColor: isPin ? "#fca5a5" : "#86efac",
        fillOpacity: 0.85,
        className: "maFieldMarker"
      }).addTo(map)
      const title = isPin ? t("md_pin") : t("md_photo")+" "+(i+1)
      marker.bindPopup(
        `<strong>${title}</strong><br/>${p.latitude.toFixed(5)}, ${p.longitude.toFixed(5)}`,
        {className:"maFieldPopup", direction:"top", offset:[0,-10]}
      )
      marker.on("click",()=>{ marker.openPopup(); map.setView(center,15,{animate:true}) })
    }
    if (bounds.isValid()) map.fitBounds(bounds,{padding:[44,44],maxZoom:16})
    return ()=>{map.remove()}
  },[photos,pin,t])
  if (!photos.some(valid) && !(pin && valid(pin))) return null
  return <div><h3>{t("mdLocation")}</h3><div className="maGeo maCase" ref={el}/>
    <small>● {t("md_photo")}　<span style={{color:"#b91c1c"}}>● {t("md_pin")}</span>
    {pin && valid(pin) && " · "+pin.latitude.toFixed(5)+", "+pin.longitude.toFixed(5)}</small></div>
}

/* ---------- Village intensity overview ---------- */
export function IntensityMap({points,villages,open,village,full}:{
  points:Item[];villages:Village[];open:(id:string)=>void;village:(v:Village)=>void;full:boolean
}) {
  const {t} = useTranslation()
  const el = useRef<HTMLDivElement>(null)
  const [mode, showAreas] = useState<boolean|null>(null)
  const areas = mode ?? villages.some(v=>v.geometry)
  const demo = villages.some(v=>v.geometry && "demo" in v.geometry && v.geometry.demo)
  const [selection, select] = useState<Item[]>([])
  const [limit, more] = useState(20)
  const [tilesFailed, tileError] = useState(false)
  const reset = useRef(()=>{})
  const areaCount = villages.filter(v=>v.geometry).length
  const empty = areas ? !areaCount : !points.length
  useEffect(()=>{
    select([])
    more(20)
    if (empty || !el.current) return
    const map = createMap(el.current)
    map.eachLayer(layer => {if (layer instanceof L.TileLayer) layer.on("tileerror",()=>tileError(true))})
    const bounds = L.latLngBounds([])
    const markers = L.layerGroup().addTo(map)
    if (areas) {
      // Survey outlines first (subtle, preserves uploaded geometry)
      for (const v of villages) {
        if (v.geometry) L.geoJSON(v.geometry,{smoothFactor:1,interactive:false,style:{
          color:"#374151",weight:1.5,opacity:.35,fill:false
        }} as L.GeoJSONOptions & L.PolylineOptions).addTo(map)
      }
      // Filled village areas (irregular, adjoining boundaries)
      for (const v of villages) {
        if (!v.geometry) continue
        const shape = L.geoJSON(v.geometry,{smoothFactor:1,style:{
          color:areas?"#4b5563":"#6b7280",weight:1.4,
          fillOpacity:areas ? .92 : .1,fillColor:areas?areaColors[areaBand(v.total)]:"#9ca3af"
        }} as L.GeoJSONOptions & L.PolylineOptions).addTo(map)
        if (areas) bounds.extend(shape.getBounds())
        const label = document.createElement("span")
        label.textContent = v.village
        const count = document.createElement("b")
        count.textContent = String(v.total)
        label.append(" ",count)
        shape.bindTooltip(label,{permanent:areas,direction:"center",opacity:1,className:"maAtlasLabel"})
          .on("click",()=>village(v))
          .on("mouseover",()=>shape.setStyle({weight:3,color:"#111827",fillOpacity:.98}))
          .on("mouseout",()=>shape.resetStyle())
      }
    }
    if (!areas) points.forEach(r=>bounds.extend(r.point!))
    reset.current=()=>map.fitBounds(bounds,{maxZoom:14,padding:areas?[16,16]:[38,38]})
    reset.current()
    function draw() {
      if (areas) return
      markers.clearLayers()
      const groups: {anchor:L.Point; rows:Item[]}[] = []
      const visible=map.getBounds().pad(.18)
      for (const r of points) {
        if (!visible.contains(r.point!)) continue
        const p = map.project(r.point!)
        const group = groups.find(g=>g.anchor.distanceTo(p)<56)
        if (group) group.rows.push(r)
        else groups.push({anchor:p,rows:[r]})
      }
      groups.forEach(({anchor,rows:group})=>{
        const n=group.length, index=band(n)
        const center = map.unproject(anchor)
        const diameter = 31 + index*7
        const icon=L.divIcon({className:"maDot",iconSize:[diameter,diameter],
          html:'<b style="background:'+colors[index]+';color:'+(index<2?"#451a1a":"white")+'">'+n+'</b>'})
        const marker=L.marker(center,{icon,title:n+" · "+t("maoTotalClaims")}).addTo(markers)
        const label=document.createElement("span")
        const names=[...new Set(group.map(r=>r.village))]
        label.textContent=names.slice(0,2).join(", ")+(names.length>2?" +"+(names.length-2):"")
        marker.bindTooltip(label,{direction:"bottom",offset:[0,diameter/2],permanent:groups.length<=6 && groups.every(g=>g.anchor===anchor || Math.abs(g.anchor.x-anchor.x)>95 || Math.abs(g.anchor.y-anchor.y)>64)})
        marker.on("click",()=>{select(group);more(20)})
      })
    }
    map.on("moveend",draw)
    draw()
    return ()=>{map.off("moveend",draw);reset.current=()=>{};map.remove()}
  },[areas,points,villages,empty,t,full])
  return <>
    <div className="maMapTools">
      <button aria-pressed={!areas} onClick={()=>showAreas(false)}>{t("mdPoints")}</button>
      <button aria-pressed={areas} onClick={()=>showAreas(true)}>{t("mdVillages")}</button>
      {!empty && <button onClick={()=>reset.current()}>{t("mdFit")}</button>}
    </div>
    {empty ? <div className="maEmpty">{t(areas?"mdNoAreas":"mdNoPoints")}</div> :
      <div ref={el} className={"maGeo"+(full?" maLarge":"")} aria-label={t("mdMap")}/>}
    <div className="maLegend">{(areas?areaLabels:labels).map((s,i)=><span key={s}><i style={{background:(areas?areaColors:colors)[i]}}/>{s}</span>)}
      <small>{t(areas?"mdAreaLegend":"mdLegend")}</small></div>
    {demo && <small>{t("atlasDemo")} · </small>}
    {areas && <small>{t("mdNoBoundary")} · {villages.length-areaCount}</small>}
    {!empty && (!import.meta.env?.VITE_MAO_TILE_URL || tilesFailed) && <small> · {t("mdLocal")}</small>}
    {selection.length>0 && <div className="maMatches" aria-live="polite">
      <div className="maLine"><strong>{selection.length} {t("maoTotalClaims")} · {selection.filter(r=>r.status==="mao_review").length} {t("mao_review")}</strong>
        <button onClick={()=>select([])} aria-label={t("mdClose")}>×</button></div>
      {selection.slice(0,limit).map(r=><button className="maAction" key={r.id} onClick={()=>open(r.id)}>
        <b>{r.id}</b><span>{r.village} · {r.loss} · {r.crop} · {r.damage} · {t(r.status,{defaultValue:r.status})} · {r.owner||"—"} · {t("md_"+r.source)}</span> →</button>)}
      {limit<selection.length && <button onClick={()=>more(limit+20)}>{t("mdNext")}</button>}
    </div>}
  </>
}
