import { createContext, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { RainEngine, type RainLevel } from "../lib/rain";

interface RainCtx {
  level: RainLevel;
  cycle: () => void;
}
const Ctx = createContext<RainCtx>({ level: "off", cycle: () => {} });
export const useRain = () => useContext(Ctx);

const ORDER: RainLevel[] = ["light", "storm", "off"];
const KEY = "dx-rain";

function initialLevel(): RainLevel {
  try {
    const saved = localStorage.getItem(KEY) as RainLevel | null;
    if (saved && (["off", "light", "storm"] as string[]).includes(saved)) return saved;
  } catch {
    /* storage blocked */
  }
  return window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ? "off" : "light";
}

/** Provides the rain level and renders the full-screen canvas the engine paints on. */
export function RainProvider({ children }: { children: ReactNode }) {
  const [level, setLevel] = useState<RainLevel>(initialLevel);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const engineRef = useRef<RainEngine | null>(null);

  useEffect(() => {
    if (!canvasRef.current) return;
    const engine = new RainEngine(canvasRef.current);
    engineRef.current = engine;
    // exposed for debugging / automated checks
    (window as unknown as { __dxRain: RainEngine }).__dxRain = engine;
    return () => {
      engine.destroy();
      engineRef.current = null;
    };
  }, []);

  useEffect(() => {
    engineRef.current?.setLevel(level);
    try {
      localStorage.setItem(KEY, level);
    } catch {
      /* ignore */
    }
  }, [level]);

  const value = useMemo<RainCtx>(
    () => ({ level, cycle: () => setLevel((l) => ORDER[(ORDER.indexOf(l) + 1) % ORDER.length]) }),
    [level],
  );

  return (
    <Ctx.Provider value={value}>
      {children}
      <canvas ref={canvasRef} aria-hidden className="pointer-events-none fixed inset-0 z-[60]" />
    </Ctx.Provider>
  );
}

export function RainToggle() {
  const { level, cycle } = useRain();
  const label = level === "off" ? "Rain off" : level === "light" ? "Light rain" : "Storm";
  return (
    <button
      onClick={cycle}
      title="Change the rain effect"
      className="flex items-center gap-2 rounded-full border border-white/10 bg-white/5 px-3 py-1.5 text-xs text-slate-300 transition hover:border-rain-400/50 hover:text-white"
    >
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
        <path d="M7 15a4 4 0 1 1 .9-7.9A5.5 5.5 0 0 1 18.5 9 3.5 3.5 0 0 1 18 15H7Z" />
        {level !== "off" && <path d="M9 18l-1 3M13 18l-1 3M17 18l-1 3" className={level === "storm" ? "text-rain-300" : ""} />}
      </svg>
      {label}
    </button>
  );
}
