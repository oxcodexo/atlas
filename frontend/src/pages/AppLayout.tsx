import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  Link,
  NavLink,
  Outlet,
  useLocation,
  useNavigate,
} from "react-router-dom";
import {
  Activity,
  BookOpen,
  Library,
  Menu,
  Settings as SettingsIcon,
  type LucideIcon,
} from "lucide-react";

import { useAuth } from "../auth";
import { AccountMenu } from "../components/AccountMenu";
import { OpenAtlasLink } from "../components/OpenAtlasLink";
import { ThemeMenu } from "../components/ThemeMenu";
import { Button } from "../components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "../components/ui/sheet";
import { cn } from "../lib/utils";

interface NavItem {
  to: string;
  labelKey: string;
  icon: LucideIcon;
}

const NAV_ITEMS: NavItem[] = [
  { to: "/sources", labelKey: "nav.sources", icon: Library },
  { to: "/wiki", labelKey: "nav.wiki", icon: BookOpen },
  { to: "/system", labelKey: "nav.system", icon: Activity },
  { to: "/settings", labelKey: "nav.settings", icon: SettingsIcon },
];

function usePageContext(): string {
  const { t } = useTranslation();
  const { pathname } = useLocation();

  if (pathname === "/sources") {
    return t("nav.sources");
  }
  if (pathname.startsWith("/sources/")) {
    return t("shell.sourceViewer");
  }
  if (pathname === "/wiki") {
    return t("nav.wiki");
  }
  if (pathname.startsWith("/wiki/")) {
    return t("shell.wikiPage");
  }
  if (pathname === "/system/approvals") {
    return t("review.title");
  }
  if (pathname === "/system" || pathname.startsWith("/system/")) {
    return t("nav.system");
  }
  if (pathname === "/settings") {
    return t("nav.settings");
  }
  if (pathname === "/") {
    return t("moved.dashboard.title");
  }
  if (pathname.startsWith("/quizzes")) {
    return t("moved.quizzes.title");
  }
  if (pathname.startsWith("/progress")) {
    return t("moved.progress.title");
  }
  return t("app.subtitle");
}

function Brand({ onNavigate }: { onNavigate?: () => void }) {
  const { t } = useTranslation();

  return (
    <Link
      to="/wiki"
      onClick={onNavigate}
      className="flex items-center gap-3 rounded-lg px-2 py-1.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-sidebar"
    >
      <span
        className="grid size-9 shrink-0 place-items-center rounded-xl bg-primary text-sm font-extrabold text-primary-foreground shadow-sm"
        aria-hidden="true"
      >
        A
      </span>
      <span className="flex min-w-0 flex-col leading-tight">
        <span className="text-sm font-bold tracking-wide text-sidebar-foreground">
          ATLAS
        </span>
        <span className="truncate text-xs text-sidebar-muted-foreground">
          {t("app.subtitle")}
        </span>
      </span>
    </Link>
  );
}

function SidebarNav({ onNavigate }: { onNavigate?: () => void }) {
  const { t } = useTranslation();

  return (
    <nav aria-label={t("nav.label")} className="flex flex-col gap-1">
      {NAV_ITEMS.map((item) => {
        const Icon = item.icon;
        return (
          <NavLink
            key={item.to}
            to={item.to}
            onClick={onNavigate}
            className={({ isActive }) =>
              cn(
                "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-sidebar",
                isActive
                  ? "bg-sidebar-accent text-sidebar-accent-foreground shadow-sm"
                  : "text-sidebar-foreground/80 hover:bg-sidebar-accent/70 hover:text-sidebar-foreground",
              )
            }
          >
            <Icon className="size-4 shrink-0" aria-hidden="true" />
            <span>{t(item.labelKey)}</span>
          </NavLink>
        );
      })}
    </nav>
  );
}

function SidebarFooter() {
  const { t } = useTranslation();

  return (
    <div className="mt-auto space-y-1 border-t border-sidebar-border px-3 pt-4 text-[11px] leading-relaxed text-sidebar-muted-foreground">
      <p className="m-0">{t("app.phase")}</p>
      <p className="m-0">{t("app.localOnly")}</p>
    </div>
  );
}

export function AppLayout() {
  const { t } = useTranslation();
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const pageContext = usePageContext();
  const [mobileOpen, setMobileOpen] = useState(false);
  const mobileTriggerRef = useRef<HTMLButtonElement>(null);

  async function handleLogout() {
    await logout();
    navigate("/login", { replace: true });
  }

  return (
    <div className="flex min-h-screen bg-background text-foreground">
      <aside
        className="sticky top-0 hidden h-screen w-64 shrink-0 flex-col gap-4 border-r border-sidebar-border bg-sidebar px-3 py-4 md:flex"
        data-testid="sidebar"
      >
        <div className="px-1">
          <Brand />
        </div>
        <div className="flex-1 overflow-y-auto px-1">
          <SidebarNav />
        </div>
        <SidebarFooter />
      </aside>

      <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
        <SheetContent
          side="left"
          closeLabel={t("nav.closeMenu")}
          data-testid="mobile-navigation"
          className="p-0"
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            mobileTriggerRef.current?.focus();
          }}
        >
          <SheetHeader className="border-b border-sidebar-border px-4 py-4 text-left">
            <SheetTitle className="sr-only">{t("nav.label")}</SheetTitle>
            <SheetDescription className="sr-only">
              {t("nav.menuDescription")}
            </SheetDescription>
            <Brand onNavigate={() => setMobileOpen(false)} />
          </SheetHeader>
          <div className="flex flex-1 flex-col gap-4 overflow-y-auto px-3 pb-4">
            <SidebarNav onNavigate={() => setMobileOpen(false)} />
            <SidebarFooter />
          </div>
        </SheetContent>
      </Sheet>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-2 border-b border-border bg-background/85 px-3 backdrop-blur supports-[backdrop-filter]:bg-background/75 sm:px-4 lg:px-6">
          <Button
            ref={mobileTriggerRef}
            type="button"
            variant="ghost"
            size="icon"
            className="shrink-0 md:hidden"
            onClick={() => setMobileOpen(true)}
            data-testid="mobile-nav-trigger"
            aria-label={t("nav.openMenu")}
          >
            <Menu aria-hidden="true" />
          </Button>
          <span
            className="grid size-8 shrink-0 place-items-center rounded-lg bg-primary text-xs font-extrabold text-primary-foreground md:hidden"
            aria-hidden="true"
          >
            A
          </span>
          <span
            className="hidden h-5 w-px bg-border md:inline-block"
            aria-hidden="true"
          />
          <div
            className="flex min-w-0 items-center gap-2"
            role="group"
            data-testid="page-context"
            aria-label={t("shell.contextLabel")}
          >
            <span className="truncate text-sm font-semibold text-foreground">
              {pageContext}
            </span>
          </div>

          <div className="ml-auto flex items-center gap-1 sm:gap-2">
            <OpenAtlasLink
              testId="open-atlas"
              variant="default"
              size="sm"
              className="whitespace-nowrap"
            />
            <ThemeMenu />
            {user ? (
              <AccountMenu username={user.username} onLogout={handleLogout} />
            ) : null}
          </div>
        </header>

        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-5 sm:px-6 sm:py-6 lg:px-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
