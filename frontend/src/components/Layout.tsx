import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { RainToggle } from "./RainLayer";

export function Logo({ size = 28 }: { size?: number }) {
  return (
    <span className="flex items-center gap-2.5">
      <svg width={size} height={size} viewBox="0 0 32 32" fill="none">
        <rect width="32" height="32" rx="8" fill="#0e1626" stroke="#2a3c5f" />
        <g stroke="#5cc3ff" strokeWidth="1.8" strokeLinecap="round">
          <circle cx="9" cy="9" r="3" fill="#5cc3ff" />
          <circle cx="23" cy="12" r="3" />
          <circle cx="14" cy="24" r="3" fill="#ff5d6c" stroke="#ff5d6c" />
          <path d="M11.5 10l8.5 1.5M10 12l3 9M21 15l-5 7" />
        </g>
      </svg>
      <span className="font-display text-lg font-bold tracking-tight text-white">
        Dependen<span className="text-rain-400">X</span>
      </span>
    </span>
  );
}

const links = [
  { to: "/dashboard", label: "Dashboard" },
  { to: "/repository", label: "New analysis" },
  { to: "/history", label: "History" },
];

export function Layout() {
  const { pathname } = useLocation();
  return (
    <div className="flex min-h-screen flex-col">
      <header data-rain-surface className="sticky top-0 z-40 border-b border-white/10 bg-storm-950/75 backdrop-blur-xl">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-5">
          <Link to="/" aria-label="DependenX home">
            <Logo />
          </Link>
          <nav className="flex items-center gap-1">
            {links.map((l) => (
              <NavLink
                key={l.to}
                to={l.to}
                className={({ isActive }) =>
                  `rounded-lg px-3.5 py-2 text-sm font-medium transition ${
                    isActive ? "bg-white/10 text-white" : "text-slate-400 hover:text-white"
                  }`
                }
              >
                {l.label}
              </NavLink>
            ))}
          </nav>
          <RainToggle />
        </div>
      </header>
      <main key={pathname} className="mx-auto w-full max-w-7xl flex-1 px-5 py-10">
        <Outlet />
      </main>
      <footer className="border-t border-white/5 py-6 text-center text-xs text-slate-500">
        DependenX · Detect changes. Predict impact. Prevent failures.
      </footer>
    </div>
  );
}
