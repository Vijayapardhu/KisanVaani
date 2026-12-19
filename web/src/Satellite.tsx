import {useTranslation} from "react-i18next"
export function Satellite({data}:{data?:{result:string,before?:string,after?:string}}){
 const {t}=useTranslation()
 return data?<aside><strong>{t(data.result)}</strong> · {data.before||"—"} → {data.after||"—"}<p>{t("satHint")}</p></aside>:null
}
