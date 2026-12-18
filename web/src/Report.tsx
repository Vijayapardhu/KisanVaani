import React from "react"
import {useTranslation} from "react-i18next"
export type Check = {
  outcome:"flag"|"pass", reasons:string[],
  weather:{days:number,rain_mm:number|null,max_c:number|null,max_kmh:number|null},
  photos:{id:number,label:string,confidence:number}[]
}

export function Report({result}:{result:Check}) {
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
