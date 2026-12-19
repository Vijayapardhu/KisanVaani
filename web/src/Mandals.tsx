import { useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { Alerts } from "./MaoPeople"
import { request } from "./Tracking"

type Overview = {
  unresolved: number
  unscoped: string[]
  mandals: {
    code: string
    maos: string[]
    vaas: { name: string; villages: string[] }[]
    total: number
    pending: number
  }[]
}

export function Mandals({ api, token }: { api: string; token: string }) {
  const { t } = useTranslation()
  const [data, setData] = useState<Overview>()
  const [error, setError] = useState(false)
  const [version, refresh] = useState(0)
  useEffect(() => {
    let active = true
    setError(false)
    setData(undefined)
    request(api + "/admin/mandals", token)
      .then(r => r.json())
      .then(result => { if (active) setData(result) })
      .catch(() => { if (active) setError(true) })
    return () => { active = false }
  }, [api, token, version])
  return <div className="mandals">
    <div className="mandalTop">
      <h2>{t("mandalOverview")}</h2>
      <button onClick={() => refresh(v => v + 1)}>{t("refresh")}</button>
    </div>
    <Alerts s={{api,token}} admin/>
    {!data ? <p role="status">{t(error ? "unavailable" : "loading")}</p> : <>
      <p>{t("missingMandal")} · <strong>{data.unresolved}</strong></p>
      {data.unscoped.length > 0 && <p className="scopeAlert">{t("checkScope")} · {data.unscoped.join(", ")}</p>}
      {!data.mandals.length && <p>{t("noMandals")}</p>}
      {data.mandals.map(m => <article key={m.code}>
        <div className="mandalTop">
          <h3>LGD {m.code}</h3>
          <span>{t("totalClaims")} · {m.total}　{t("mao_review")} · <b>{m.pending}</b></span>
        </div>
        <p><b>MAO</b> · {m.maos.join(", ") || t("unassignedOfficer")}</p>
        {!m.vaas.length && <p>VAA · {t("unassignedOfficer")}</p>}
        {m.vaas.map((v, i) => <div className="vaaLine" key={i}>
          <strong>VAA · {v.name}</strong>
          <span>{v.villages.join(", ") || t("noVillageAssigned")}</span>
        </div>)}
      </article>)}
    </>}
  </div>
}
