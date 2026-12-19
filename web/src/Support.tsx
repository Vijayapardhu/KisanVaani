import React, { useRef, useState } from "react"
import { useTranslation } from "react-i18next"
import { ArrowUpRight, Camera, Mic, MessagesSquare, Send, X } from "lucide-react"

export const api = location.pathname.startsWith("/portal/") ? location.origin : "/api"

export function Support({ token }: { token?: string }) {
  const { t } = useTranslation()
  const dialog = useRef<HTMLDialogElement>(null)
  const [url, setUrl] = useState("")
  const [error, setError] = useState("")
  async function open() {
    dialog.current?.showModal()
    setUrl("")
    setError("")
    try {
      const response = token
        ? await fetch(api + "/auth/connect", {
            method: "POST",
            headers: { Authorization: "Bearer " + token },
          })
        : await fetch(api + "/support/telegram")
      if (!response.ok) {
        setError(
          response.status === 401
            ? "expired"
            : response.status === 503
              ? "chatOffline"
              : "unavailable",
        )
        return
      }
      let data = await response.json()
      if (!token && !data.url) {
        const fallback = await fetch(api + "/support/whatsapp")
        if (!fallback.ok) {
          setError(fallback.status === 503 ? "chatOffline" : "unavailable")
          return
        }
        data = await fallback.json()
      }
      if (!data.url) {
        setError("chatOffline")
        return
      }
      if (!token) {
        location.href = data.url
        return
      }
      setUrl(data.url)
    } catch {
      setError("unavailable")
    }
  }
  return (
    <>
      <button className="chat" onClick={open}>
        <Send size={21} aria-hidden="true" />
        {t("chatButton")}
        <ArrowUpRight size={18} />
      </button>
      <dialog ref={dialog} aria-labelledby="chatTitle">
        <div className="line">
          <h2 id="chatTitle">{t("chatButton")}</h2>
          <button className="eye" onClick={() => dialog.current?.close()} aria-label={t("close")}>
            <X />
          </button>
        </div>
        <p className="muted">{t(url.includes("start=login") ? "telegramLogin" : "chatInfo")}</p>
        <p>
          <Mic />
          {t("chatVoice")}
        </p>
        <p>
          <Camera />
          {t("chatPhotos")}
        </p>
        <p>
          <MessagesSquare />
          {t("chatStatus")}
        </p>
        {error ? (
          <div role="alert">{t(error)}</div>
        ) : url ? (
          <>
            <small>
              {t(url.includes("connect_") || url.includes("connect+") ? "pairNote" : "joinNote")}
            </small>
            <a className="submit" href={url} target="_blank" rel="noreferrer">
              {t("openChat")}
              <ArrowUpRight size={18} />
            </a>
          </>
        ) : (
          <p>{t("working")}</p>
        )}
      </dialog>
    </>
  )
}
