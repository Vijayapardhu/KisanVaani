import React, { useCallback, useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { LogOut, Globe2, ChevronDown, Menu, X, LayoutDashboard, FileText, Map, Users, ShieldAlert, BarChart3, Building2, UserPlus, Bell, Calendar, Cloud, AlertTriangle, CreditCard, TrendingUp, Edit3 } from "lucide-react"
import "./admin.css"
import { AdminOverview } from "./AdminOverview"
import { AdminClaims } from "./AdminClaims"
import { AdminClaimDetail } from "./AdminClaimDetail"
import { AdminMap } from "./AdminMap"
import { AdminAudit } from "./AdminAudit"
import { AdminReports } from "./AdminReports"
import { AdminMandals } from "./AdminMandals"
import { AdminMaos } from "./AdminMaos"
import { AdminVaas } from "./AdminVaas"
import { AdminCoverage } from "./AdminCoverage"
import { AdminRequests } from "./AdminRequests"
import { AdminCalendar } from "./AdminCalendar"
import { AdminWeatherAlerts } from "./AdminWeatherAlerts"
import { AdminPayments } from "./AdminPayments"
import { AdminEscalation } from "./AdminEscalation"
import { AdminPerformance } from "./AdminPerformance"
import { AdminBulk } from "./AdminBulk"
import { request } from "./Tracking"

type Session = { api: string; token: string }

type NavItem = {
  key: string
  label: string
  icon: React.ElementType
}

const NAV: NavItem[] = [
  { key: "overview", label: "adminOverview", icon: LayoutDashboard },
  { key: "claims", label: "adminClaims", icon: FileText },
  { key: "map", label: "adminMap", icon: Map },
  { key: "audit", label: "adminAudit", icon: ShieldAlert },
  { key: "reports", label: "adminReports", icon: BarChart3 },
  { key: "mandals", label: "adminMandals", icon: Building2 },
  { key: "maos", label: "adminMaos", icon: UserPlus },
  { key: "vaas", label: "adminVaas", icon: Users },
  { key: "coverage", label: "adminCoverage", icon: Map },
  { key: "requests", label: "adminRequests", icon: Bell },
  { key: "calendar", label: "adminCalendar", icon: Calendar },
  { key: "weather", label: "adminWeatherAlerts", icon: Cloud },
  { key: "payments", label: "adminPayments", icon: CreditCard },
  { key: "escalation", label: "adminEscalation", icon: AlertTriangle },
  { key: "performance", label: "adminPerformance", icon: TrendingUp },
  { key: "bulk", label: "adminBulk", icon: Edit3 },
]

export function Admin({ api, token }: Session) {
  const { t, i18n } = useTranslation()
  const [page, setPage] = useState<
    | "overview"
    | "claims"
    | "map"
    | "audit"
    | "reports"
    | "mandals"
    | "maos"
    | "vaas"
    | "coverage"
    | "requests"
    | "calendar"
    | "weather"
    | "payments"
    | "escalation"
    | "performance"
    | "bulk"
  >("overview")
  const [detailId, setDetailId] = useState<string | null>(null)
  const [open, setOpen] = useState(false)
  const [mobile, setMobile] = useState(false)

  useEffect(() => {
    setMobile(window.innerWidth < 768)
    const onResize = () => setMobile(window.innerWidth < 768)
    window.addEventListener("resize", onResize)
    return () => window.removeEventListener("resize", onResize)
  }, [])

  const navLabel = (key: string) => {
    const found = NAV.find((n) => n.key === key)
    return found ? t(found.label) : key
  }

  const goto = (key: string) => {
    setDetailId(null)
    if (key === "overview") setPage("overview")
    else if (key === "claims") setPage("claims")
    else if (key === "map") setPage("map")
    else if (key === "audit") setPage("audit")
    else if (key === "reports") setPage("reports")
    else if (key === "mandals") setPage("mandals")
    else if (key === "maos") setPage("maos")
    else if (key === "vaas") setPage("vaas")
    else if (key === "coverage") setPage("coverage")
    else if (key === "requests") setPage("requests")
    else if (key === "calendar") setPage("calendar")
    else if (key === "weather") setPage("weather")
    else if (key === "payments") setPage("payments")
    else if (key === "escalation") setPage("escalation")
    else if (key === "performance") setPage("performance")
    else if (key === "bulk") setPage("bulk")
    if (mobile) setOpen(false)
  }

  const openDetail = (id: string) => {
    setDetailId(id)
    setPage("claims")
  }

  const active = page

  return (
    <div className="adminShell">
      <header className="adminHeader">
        <button className="adminMenu" onClick={() => setOpen(!mobile)} aria-label={t("menu")}>
          <Menu size={20} />
        </button>
        <div className="adminBrand">
          <Globe2 size={16} /> {t("brand")}
        </div>
        <div className="adminTools">
          <div className="adminLocale">
            <Globe2 size={16} />
            <select
              aria-label={t("language")}
              value={i18n.language}
              onChange={(e) => {
                localStorage.setItem("kv-language", e.target.value)
                document.documentElement.lang = e.target.value
                void i18n.changeLanguage(e.target.value)
              }}
            >
              {Object.entries({ en: t("native"), hi: "\u0939\u093f\u0928\u094d\u0926\u0940", te: "\u0c24\u0c46\u0c32\u0c47\u0c32\u0c3f" }).map(
                ([k, native]) => (
                  <option key={k} value={k}>{native}</option>
                )
              )}
            </select>
            <ChevronDown size={14} />
          </div>
          <button className="adminExit" onClick={exit} aria-label={t("out")}>
            <LogOut size={18} />
            <span>{t("out")}</span>
          </button>
        </div>
      </header>

      <aside
        className={`adminSidebar ${open ? "open" : ""} ${mobile ? "mobile" : ""}`}
      >
        <nav className="adminNav">
          {NAV.map((n) => {
            const activeItem = active === n.key
            return (
              <button
                key={n.key}
                className={`adminNavItem ${activeItem ? "active" : ""}`}
                onClick={() => goto(n.key)}
                aria-pressed={activeItem}
              >
                <n.icon size={18} />
                <span>{navLabel(n.key)}</span>
              </button>
            )
          })}
        </nav>
        {mobile && (
          <button className="adminClose" onClick={() => setOpen(false)} aria-label={t("close")}>
            <X size={20} />
          </button>
        )}
      </aside>

      <main className={`adminMain ${mobile && open ? "pushed" : ""}`}>
        {detailId ? (
          <AdminClaimDetail api={api} token={token} id={detailId} onBack={() => setDetailId(null)} />
        ) : active === "overview" ? (
          <AdminOverview api={api} token={token} onOpenClaim={openDetail} />
        ) : active === "claims" ? (
          <AdminClaims api={api} token={token} onOpenClaim={openDetail} />
        ) : active === "map" ? (
          <AdminMap api={api} token={token} onOpenClaim={openDetail} />
        ) : active === "audit" ? (
          <AdminAudit api={api} token={token} />
        ) : active === "reports" ? (
          <AdminReports api={api} token={token} />
        ) : active === "mandals" ? (
          <AdminMandals api={api} token={token} />
        ) : active === "maos" ? (
          <AdminMaos api={api} token={token} />
        ) : active === "vaas" ? (
          <AdminVaas api={api} token={token} />
        ) : active === "coverage" ? (
          <AdminCoverage api={api} token={token} />
        ) : active === "requests" ? (
          <AdminRequests api={api} token={token} />
        ) : active === "calendar" ? (
          <AdminCalendar api={api} token={token} />
        ) : active === "weather" ? (
          <AdminWeatherAlerts api={api} token={token} />
        ) : active === "payments" ? (
          <AdminPayments api={api} token={token} />
        ) : active === "escalation" ? (
          <AdminEscalation api={api} token={token} />
        ) : active === "performance" ? (
          <AdminPerformance api={api} token={token} />
        ) : active === "bulk" ? (
          <AdminBulk api={api} token={token} />
        ) : (
          <AdminRequests api={api} token={token} />
        )}
      </main>
    </div>
  )

  function exit() {
    window.dispatchEvent(new CustomEvent("admin-logout"))
  }
}
