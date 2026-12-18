import React, { useRef, useState } from "react"
import { useTranslation } from "react-i18next"
import { ArrowUpRight, Camera, Mic, MessagesSquare, X } from "lucide-react"

export const api = location.pathname.startsWith("/portal/") ? location.origin : "/api"

function ChatIcon() {
  return (
    <svg width="23" height="23" viewBox="0 0 24 24" aria-hidden="true">
      <path
        d="M4 17A9.6 9.6 0 1 1 7 20L2 21.6Z"
        stroke="currentColor"
        fill="none"
        strokeWidth="1.9"
      />
      <path
        fill="currentColor"
        d="M8 6.6q-2.3 1.2-1 4.3 1.8 4 6.3 5.9 3.8 1.2 4.1-2.4l-3.1-1.5-1.4 1.4q-2.5-1.1-3.5-3.5l1.1-1.3-1.3-3Z"
      />
    </svg>
  )
}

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
        : await fetch(api + "/support/whatsapp")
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
      const data = await response.json()
      if (!data.url) {
        setError("chatOffline")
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
        <ChatIcon />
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
        <p className="muted">{t("chatInfo")}</p>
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
            <small>{t(url.includes("connect+") ? "pairNote" : "joinNote")}</small>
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
