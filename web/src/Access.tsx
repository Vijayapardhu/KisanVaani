import React, { useState } from "react"
import { useTranslation } from "react-i18next"
import { ArrowRight, Check, Circle, Eye, EyeOff, LockKeyhole, UserRound } from "lucide-react"
import { Support } from "./Support"

type Props = {
  authenticate: (route: string, data: Record<string, string>) => Promise<void>
  initialError: string
}
type PasswordProps = {
  name: string
  value: string
  onChange: (v: string) => void
  register: boolean
  error: string
  onBlur: () => void
}

function Password({ name, value, onChange, register, error, onBlur }: PasswordProps) {
  const { t } = useTranslation()
  const [show, reveal] = useState(false)
  return (
    <div className="field">
      <label htmlFor={name}>{t(name)}</label>
      <div className="control">
        <LockKeyhole size={19} />
        <input
          id={name}
          name={name}
          required
          value={value}
          type={show ? "text" : "password"}
          onChange={(e) => onChange(e.target.value)}
          onBlur={onBlur}
          placeholder={t(name === "confirm" ? "confirmHint" : "passwordHint")}
          autoComplete={register ? "new-password" : "current-password"}
          aria-invalid={!!error}
          aria-describedby={
            error ? name + "Error" : register && name === "password" ? "rules" : undefined
          }
        />
        <button
          type="button"
          className="eye"
          aria-label={t(show ? "hidePassword" : "showPassword") + " · " + t(name)}
          aria-pressed={show}
          onClick={() => reveal(!show)}
        >
          {show ? <EyeOff /> : <Eye />}
        </button>
      </div>
      {error && (
        <small id={name + "Error"} className="problem">
          {t(error)}
        </small>
      )}
    </div>
  )
}

export function Access({ authenticate, initialError }: Props) {
  const { t } = useTranslation()
  const [register, mode] = useState(false)
  const [user, setUser] = useState("")
  const [password, setPassword] = useState("")
  const [confirm, setConfirm] = useState("")
  const [touched, setTouched] = useState<Record<string, boolean>>({})
  const [error, setError] = useState(initialError)
  const [busy, setBusy] = useState(false)
  const username = user.trim().toLowerCase()
  const rules = [
    ["lengthRule", Array.from(password).length >= 10],
    ["letterRule", /\p{L}/u.test(password) && /\p{Nd}/u.test(password)],
  ] as const
  const issues = {
    username: !username
      ? "required"
      : !/^[a-z][a-z0-9_]{2,31}$/.test(username)
        ? "usernameRules"
        : "",
    password: !password
      ? "required"
      : new TextEncoder().encode(password).length > 72
        ? "tooLong"
        : register && rules.some(([, passed]) => !passed)
          ? "weak"
          : "",
    confirm: register && confirm !== password ? "mismatch" : "",
  }
  function touch(name: string) {
    setTouched((old) => ({ ...old, [name]: true }))
  }
  async function submit(event: React.FormEvent) {
    event.preventDefault()
    if (busy) return
    setError("")
    setTouched({ username: true, password: true, confirm: true })
    const first = Object.entries(issues).find(([, message]) => message)
    if (first) {
      document.getElementById(first[0])?.focus()
      return
    }
    setBusy(true)
    try {
      await authenticate(register ? "/register" : "/login", { username, password })
    } catch (e) {
      setError(
        e instanceof Error &&
          ["invalid", "slowDown", "usernameTaken", "checkFields"].includes(e.message)
          ? e.message
          : "unavailable",
      )
    } finally {
      setBusy(false)
    }
  }
  function toggle() {
    mode(!register)
    setPassword("")
    setConfirm("")
    setTouched({})
    setError("")
    document.getElementById("username")?.focus()
  }
  return (
    <div className="access">
      <h1>{t(register ? "signup" : "welcome")}</h1>
      <p className="muted">{t(register ? "registerInfo" : "signInInfo")}</p>
      <form noValidate onSubmit={submit} onChange={() => setError("")}>
        <div className="field">
          <label htmlFor="username">{t("user")}</label>
          <div className="control">
            <UserRound size={19} />
            <input
              id="username"
              name="username"
              value={user}
              autoComplete="username"
              autoCapitalize="none"
              spellCheck={false}
              onChange={(e) => setUser(e.target.value)}
              required
              placeholder={t("userHint")}
              onBlur={() => touch("username")}
              aria-invalid={!!(touched.username && issues.username)}
              aria-describedby="nameHelp"
            />
          </div>
          <small id="nameHelp" className={touched.username && issues.username ? "problem" : ""}>
            {touched.username && issues.username
              ? t(issues.username)
              : register
                ? t("usernameRules")
                : ""}
          </small>
        </div>
        <Password
          key={String(register)}
          name="password"
          value={password}
          onChange={setPassword}
          register={register}
          error={touched.password ? issues.password : ""}
          onBlur={() => touch("password")}
        />
        {register && (
          <>
            <div id="rules">
              {rules.map(([text, good]) => (
                <small key={text} className={good ? "met" : ""}>
                  {good ? <Check size={15} /> : <Circle size={11} />}
                  {t(text)}
                </small>
              ))}
            </div>
            <Password
              name="confirm"
              value={confirm}
              onChange={setConfirm}
              register
              error={touched.confirm ? issues.confirm : ""}
              onBlur={() => touch("confirm")}
            />
          </>
        )}
        {error && <p role="alert">{t(error)}</p>}
        <button className="submit" disabled={busy}>
          {t(busy ? "working" : register ? "signup" : "enter")}
          <ArrowRight size={20} />
        </button>
      </form>
      <p className="switch">
        {t(register ? "existing" : "newHere")}{" "}
        <button className="textButton" disabled={busy} onClick={toggle}>
          {t(register ? "enter" : "register")}
        </button>
      </p>
      <div className="divider">{t("or")}</div>
      <Support /><p className="muted rememberHint">{t("stayHint")}</p>
    </div>
  )
}
