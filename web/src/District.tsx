import {SortedSelect} from "./SortedSelect"
import React from "react"
import { useTranslation } from "react-i18next"
import roster from "./kakinada.json"

export const district = roster
export const mandalName = (code:string) => district.find(m => m.code === code)?.name || code
export const villageName = (code:string) => district.flatMap(m => m.villages).find(v => v.code === code)?.name || code
export function MandalSelect({value, change, required=false, extra=[]}:{
  value:string; change:(code:string)=>void; required?:boolean; extra?:string[]
}) {
  const {t}=useTranslation()
  return <SortedSelect aria-label={t("adminMandal")} required={required} value={value} onChange={e=>change(e.target.value)}>
    <option value="">{required ? t("adminMandal") : t("adminAllMandals")}</option>
    {district.map(m=><option key={m.code} value={m.code}>{m.name}</option>)}
    {extra.filter(code=>code && !district.some(m=>m.code===code)).map(code=><option key={code} value={code}>{code}</option>)}
  </SortedSelect>
}

export function LocationFields({mandal,village,change}:{mandal:string; village:string; change:(m:string,v:string)=>void}) {
  const {t}=useTranslation()
  const choices=district.filter(m=>!mandal || m.code===mandal)
  return <>
    <div className="adminField"><label>{t("adminState")}</label><SortedSelect aria-label={t("adminState")} disabled><option>Andhra Pradesh</option></SortedSelect></div>
    <div className="adminField"><label>{t("adminDistrict")}</label><SortedSelect aria-label={t("adminDistrict")} disabled><option>Kakinada</option></SortedSelect></div>
    <div className="adminField"><label>{t("adminMandal")}</label>
      <MandalSelect value={mandal} change={m=>change(m,"")}/>
    </div>
    <div className="adminField"><label>{t("adminVillage")}</label>
      <SortedSelect aria-label={t("adminVillage")} value={village} onChange={e=>{
        const v=e.target.value
        change(choices.find(m=>m.villages.some(x=>x.code===v))?.code || mandal,v)
      }}>
        <option value="">{t("adminSelectVillage")}</option>
        {choices.map(m=><optgroup key={m.code} label={m.name}>{m.villages.map(v=>
          <option key={v.code} value={v.code}>{v.name} · {v.code}</option>)}</optgroup>)}
      </SortedSelect>
    </div>
  </>
}
