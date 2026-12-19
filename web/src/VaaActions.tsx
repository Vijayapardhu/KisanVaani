import React, { useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import type { SubmitAction, VaaDetail } from "./vaaTypes"

type Props = {
  detail: VaaDetail
  submit: SubmitAction
  pendingKinds: string[]
}

const formActions = ["confirm", "forward", "return", "request", "flag"] as const
type FormAction = (typeof formActions)[number]

const missingOptions = [
  ["photos", "missingPhotos"],
  ["survey number", "missingSurvey"],
  ["land details", "missingLand"],
  ["crop details", "missingCrop"],
] as const

function isFormAction(action: string): action is FormAction {
  return (formActions as readonly string[]).includes(action)
}

export function VaaActions({ detail, submit, pendingKinds }: Props) {
  const { t } = useTranslation()
  const allowed = detail.actions.filter(isFormAction)
  const [open, setOpen] = useState<FormAction | null>(null)
  const [ev,E]=useState(false), [sv,S]=useState(false)
  const [busy, setBusy] = useState(false)
  const [surveyNo, setSurveyNo] = useState("")
  const [note, setNote] = useState("")
  const [reason, setReason] = useState("")
  const [requestKind, setRequestKind] = useState<"rephoto" | "site_visit">(
    "rephoto",
  )
  const [missing, setMissing] = useState<string[]>(["photos"])

  useEffect(() => {
    setOpen(null)
    setSurveyNo("")
    setNote("")
    setReason("")
    setRequestKind("rephoto")
    setMissing(["photos"])
  }, [detail.id, detail.vaa_state])

  useEffect(() => {
    if (open && !allowed.includes(open)) setOpen(null)
  }, [allowed, open])

  if (!allowed.length) return null

  function choose(action: FormAction) {
    E(false); S(false)
    setOpen(open === action ? null : action)
    setReason("")
    setNote("")
    setSurveyNo("")
    setRequestKind("rephoto")
    setMissing(["photos"])
  }

  const active = open && allowed.includes(open) ? open : null
  const pending = active ? pendingKinds.includes(active) : false
  const canSubmit =
    active !== null &&
    !busy && (active!=="forward" || (ev && sv)) &&
    !pending &&
    (active !== "forward" || detail.status !== "returned_to_vaa" || !!note.trim()) &&
    (active !== "return" || (reason.trim().length > 0 && missing.length > 0)) &&
    (active !== "request" || reason.trim().length > 0) &&
    (active !== "flag" || reason.trim().length > 0)

  async function run() {
    if (!active || !canSubmit) return
    setBusy(true)
    let payload: Record<string, unknown>
    if (active === "confirm") {
      payload = {
        ...(surveyNo.trim() ? { survey_no: surveyNo.trim() } : {}),
        ...(note.trim() ? { note: note.trim() } : {}),
      }
    } else if (active === "forward") {
      payload = {note:note.trim(),evidence_confirmed:ev,survey_confirmed:sv}
    } else if (active === "return") {
      payload = {
        reason: reason.trim(),
        missing: missing.map((item) =>
          item === "photos" ||
          item === "survey number" ||
          item === "land details" ||
          item === "crop details"
            ? item
            : item.trim(),
        ),
      }
    } else if (active === "request") {
      payload = { kind: requestKind, reason: reason.trim() }
    } else {
      payload = { reason: reason.trim() }
    }
    const result = await submit(active, payload)
    setBusy(false)
    if (result === "done" || result === "queued") {
      setOpen(null)
      setReason("")
      setNote("")
      setSurveyNo("")
    }
  }

  function toggleMissing(value: string) {
    setMissing((current) =>
      current.includes(value)
        ? current.filter((item) => item !== value)
        : [...current, value],
    )
  }

  return (
    <div className="vaaActions">
      <h3>{t("vaaActions")}</h3>
      <div className="vaaActionTabs">
        {allowed.map((action) => (
          <button
            type="button"
            key={action}
            aria-pressed={active === action}
            className={"vaaBtn " + (active === action ? "" : "secondary")}
            onClick={() => choose(action)}
          >
            {t("vaaAction_" + action)}
            {pendingKinds.includes(action) && (
              <small> · {t("waitingSync")}</small>
            )}
          </button>
        ))}
      </div>

      {active && (
        <form
          className="vaaActionForm"
          onSubmit={(event) => {
            event.preventDefault()
            void run()
          }}
        >
          <h4>{t("vaaActionTitle_" + active)}</h4>

          {active === "confirm" && (
            <>
              <label>
                {t("survey")}
                <input
                  value={surveyNo}
                  maxLength={40}
                  placeholder={detail.survey_no}
                  onChange={(event) => setSurveyNo(event.target.value)}
                />
              </label>
              <label>
                {t("vaaNote")}
                <textarea
                  value={note}
                  maxLength={500}
                  onChange={(event) => setNote(event.target.value)}
                />
              </label>
            </>
          )}

          {active === "forward" && <><label><input type="checkbox" checked={ev} onChange={e=>E(e.target.checked)}/>{t("confirmEvidence")}</label><label><input type="checkbox" checked={sv} onChange={e=>S(e.target.checked)}/>{t("confirmSurvey")}</label></>}
          {active === "forward" && (
            <label>
              {t(detail.status==="returned_to_vaa"?"opResponse":"vaaNote")}
              <textarea
                value={note}
                maxLength={500}
                onChange={(event) => setNote(event.target.value)}
              />
            </label>
          )}

          {active === "return" && (
            <>
              <fieldset>
                <legend>{t("vaaMissing")}</legend>
                {missingOptions.map(([value, label]) => (
                  <label key={value} className="vaaCheck">
                    <input
                      type="checkbox"
                      checked={missing.includes(value)}
                      onChange={() => toggleMissing(value)}
                    />
                    {t(label)}
                  </label>
                ))}
              </fieldset>
              <label>
                {t("vaaReason")} *
                <textarea
                  required
                  value={reason}
                  maxLength={500}
                  onChange={(event) => setReason(event.target.value)}
                />
              </label>
            </>
          )}

          {active === "request" && (
            <>
              <label>
                {t("vaaRequestKind")}
                <select
                  value={requestKind}
                  onChange={(event) =>
                    setRequestKind(
                      event.target.value === "site_visit"
                        ? "site_visit"
                        : "rephoto",
                    )
                  }
                >
                  <option value="rephoto">{t("vaaAction_rephoto")}</option>
                  <option value="site_visit">{t("vaaAction_site_visit")}</option>
                </select>
              </label>
              <label>
                {t("vaaReason")} *
                <textarea
                  required
                  value={reason}
                  maxLength={500}
                  onChange={(event) => setReason(event.target.value)}
                />
              </label>
            </>
          )}

          {active === "flag" && (
            <label>
              {t("vaaReason")} *
              <textarea
                required
                value={reason}
                maxLength={500}
                onChange={(event) => setReason(event.target.value)}
              />
            </label>
          )}

          <div className="vaaFormActions">
            <button
              type="button"
              className="plain"
              onClick={() => setOpen(null)}
              disabled={busy}
            >
              {t("close")}
            </button>
            <button type="submit" className="vaaBtn" disabled={!canSubmit}>
              {pending
                ? t("waitingSync")
                : busy
                  ? t("working")
                  : t("vaaSubmitAction")}
            </button>
          </div>
        </form>
      )}
    </div>
  )
}
