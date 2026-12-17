import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BriefcaseBusiness, CalendarCheck, ChartNoAxesColumn, FileText, ListChecks, Moon, Settings as Gear, Sun } from "lucide-react";
import { lazy, Suspense, useEffect, useState } from "react";
import { Navigate, NavLink, Outlet, Route, Routes, useLocation } from "react-router-dom";
import { Toaster } from "sonner";
import { ApplyProvider } from "@/components/ApplyFlow";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api, type Profile, type Stats } from "@/lib/api";
import { cn } from "@/lib/utils";
import Jobs from "@/pages/Jobs";
import Login from "@/pages/Login";
import Today from "@/pages/Today";


const Tracker = lazy(() => import("@/pages/Tracker"));
const Documents = lazy(() => import("@/pages/Documents"));
const Editor = lazy(() => import("@/pages/Editor"));
const Progress = lazy(() => import("@/pages/Progress"));
const Settings = lazy(() => import("@/pages/Settings"));
const Onboarding = lazy(() => import("@/pages/Onboarding"));
const Share = lazy(() => import("@/pages/Share"));

const NAV = [
  { to: "/", label: "Today", icon: CalendarCheck }, { to: "/jobs", label: "Jobs", icon: BriefcaseBusiness },
  { to: "/tracker", label: "Tracker", icon: ListChecks }, { to: "/cvs", label: "CVs", icon: FileText },
  { to: "/progress", label: "Progress", icon: ChartNoAxesColumn },
];

function useTheme() {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains("dark"));
  const toggle = () => {
    document.documentElement.classList.toggle("dark", !dark);
    localStorage.setItem("theme", dark ? "light" : "dark");
    setDark(!dark);
  };
  return { dark, toggle };
}

const Loading = () => <div className="mx-auto max-w-6xl space-y-3 p-6"><Skeleton className="h-8 w-40" /><Skeleton className="h-28" /><Skeleton className="h-28" /></div>;

function Shell() {
  const { dark, toggle } = useTheme();
  const stats = useQuery({ queryKey: ["stats"], queryFn: () => api<Stats>("/stats") });
  const themeButton = (
    <Button variant="ghost" size="icon-lg" onClick={toggle} aria-label={dark ? "Use light theme" : "Use dark theme"}>{dark ? <Sun /> : <Moon />}</Button>
  );
  return (
    <div className="min-h-dvh md:grid md:grid-cols-[13.5rem_1fr]">
      <aside className="sticky top-0 hidden h-dvh flex-col border-r bg-card px-3 py-5 md:flex">
        <div className="mb-6 flex items-center gap-2.5 px-2 text-lg font-semibold tracking-tight"><img src="/icon.svg" alt="" className="size-7" />JobDash</div>
        <nav className="space-y-1" aria-label="Main">
          {NAV.map(({ to, label, icon: Icon }) => (
            <NavLink key={to} to={to} end={to === "/"} className={({ isActive }) => cn("flex h-10 items-center gap-3 rounded-lg px-3 text-sm font-medium", isActive ? "bg-accent text-accent-foreground" : "text-muted-foreground hover:bg-muted hover:text-foreground")}>
              <Icon className="size-[18px]" />{label}
              {label === "Today" && stats.data && <span className="ml-auto text-xs tabular-nums">{stats.data.today}/{stats.data.goal}</span>}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto flex items-center justify-between">
          <NavLink to="/settings" className={({ isActive }) => cn("flex h-10 flex-1 items-center gap-3 rounded-lg px-3 text-sm font-medium", isActive ? "bg-accent text-accent-foreground" : "text-muted-foreground hover:bg-muted hover:text-foreground")}><Gear className="size-[18px]" />Settings</NavLink>
          {themeButton}
        </div>
      </aside>
      <div className="min-w-0 pb-[calc(4.25rem+env(safe-area-inset-bottom))] md:pb-0">
        <div className="flex items-center justify-between border-b bg-card px-4 py-2 md:hidden">
          <span className="flex items-center gap-2 font-semibold"><img src="/icon.svg" alt="" className="size-6" />JobDash</span>
          <span className="flex">{themeButton}<NavLink to="/settings" aria-label="Settings" className="grid size-9 place-items-center rounded-lg hover:bg-muted"><Gear className="size-4" /></NavLink></span>
        </div>
        <main><Suspense fallback={<Loading />}><Outlet /></Suspense></main>
      </div>
      <nav aria-label="Main" className="fixed inset-x-0 bottom-0 z-40 grid grid-cols-5 border-t bg-card pb-[env(safe-area-inset-bottom)] md:hidden">
        {NAV.map(({ to, label, icon: Icon }) => (
          <NavLink key={to} to={to} end={to === "/"} className={({ isActive }) => cn("flex h-16 flex-col items-center justify-center gap-1 text-xs font-medium", isActive ? "text-primary" : "text-muted-foreground")}>
            <Icon className="size-5" />{label}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}

export default function App() {
  const client = useQueryClient();
  const location = useLocation();
  const auth = useQuery({ queryKey: ["auth"], queryFn: () => api<{ needs_setup: boolean; username: string | null }>("/auth/state"), staleTime: Infinity });
  const signedIn = !!auth.data?.username;
  const profile = useQuery({ queryKey: ["profile"], queryFn: () => api<Profile>("/profile"), enabled: signedIn, staleTime: Infinity });

  useEffect(() => {
    const out = () => client.invalidateQueries({ queryKey: ["auth"] });
    window.addEventListener("signed-out", out);
    return () => window.removeEventListener("signed-out", out);
  }, [client]);

  let body = <Loading />;
  const error = auth.error ?? (signedIn ? profile.error : null);
  if (error)
    body = (
      <div className="grid min-h-dvh place-items-center p-6 text-center">
        <div className="space-y-3"><p className="font-medium">{error.message}</p><Button onClick={() => client.invalidateQueries()}>Try again</Button></div>
      </div>
    );
  else if (auth.data && !signedIn) body = <Login setup={auth.data.needs_setup} />;
  else if (profile.data && !profile.data.onboarded) body = <Suspense fallback={<Loading />}><Onboarding profile={profile.data} /></Suspense>;
  else if (profile.data)
    body = (
      <ApplyProvider>
        <Routes>
          <Route element={<Shell />}>
            <Route index element={<Today />} />
            <Route path="jobs" element={<Jobs />} />
            <Route path="tracker" element={<Tracker />} />
            <Route path="cvs" element={<Documents />} />
            <Route path="cvs/:id" element={<Editor />} />
            <Route path="progress" element={<Progress />} />
            <Route path="settings" element={<Settings />} />
            <Route path="share" element={<Share key={location.search} />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </ApplyProvider>
    );
  return <>{body}<Toaster position="bottom-center" mobileOffset={{ bottom: 88 }} theme={document.documentElement.classList.contains("dark") ? "dark" : "light"} richColors /></>;
}
