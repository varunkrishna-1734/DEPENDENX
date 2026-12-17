/**
 * Rain engine – a canvas overlay whose water reacts to the real DOM.
 *
 *  1. Rain streaks fall through the viewport.
 *  2. Any element tagged `data-rain-surface` is a solid surface: a drop that crosses its top edge splashes,
 *     sends a ripple along the edge, makes the element "wet" (glossy edge) and gives it a tiny nudge.
 *  3. Some drops do not splash – they become beads that run along the edge toward the nearest end, swell
 *     there for a moment and then FALL OFF the component.
 *  4. Wet components drip from their bottom edge. Those drops fall onto whatever component is below,
 *     so water visibly cascades from card to card down the page.
 *
 * Surfaces are measured every frame with getBoundingClientRect, so the water follows scrolling,
 * resizing, hover transforms and route changes with no extra bookkeeping.
 */

export type RainLevel = "off" | "light" | "storm";

interface Rect {
  left: number;
  top: number;
  right: number;
  bottom: number;
  w: number;
  h: number;
}
interface Streak { x: number; y: number; vx: number; vy: number; len: number; a: number }
interface Faller { x: number; y: number; vx: number; vy: number; r: number }
interface Bead { el: Element; rx: number; dir: number; speed: number; r: number }
interface Hanger { el: Element; rx: number; side: "top-left" | "top-right" | "bottom"; t: number; dur: number; r: number; dir: number }
interface Particle { x: number; y: number; vx: number; vy: number; life: number; max: number; r: number }
interface Ripple { x: number; y: number; t: number; max: number; maxR: number }

export interface RainStats {
  level: RainLevel;
  streaks: number;
  hits: number;
  beadsSpawned: number;
  fellOff: number;
  drips: number;
  cascades: number;
  surfaces: number;
}

const SURFACE_SELECTOR = "[data-rain-surface]";
const rand = (a: number, b: number) => a + Math.random() * (b - a);

export class RainEngine {
  private ctx: CanvasRenderingContext2D;
  private W = 0;
  private H = 0;
  private level: RainLevel = "off";
  private raf = 0;
  private last = 0;
  private acc = 0;
  private lastQuery = 0;
  private els: Element[] = [];
  private rects = new Map<Element, Rect>();
  private hitSurfaces: { el: Element; r: Rect }[] = [];
  private wet = new Map<Element, number>();
  private bumped = new Map<Element, number>();
  private streaks: Streak[] = [];
  private fallers: Faller[] = [];
  private beads: Bead[] = [];
  private hangers: Hanger[] = [];
  private particles: Particle[] = [];
  private ripples: Ripple[] = [];
  private flash = 0;
  private nextFlash = 0;
  private running = false;
  readonly stats: RainStats = {
    level: "off", streaks: 0, hits: 0, beadsSpawned: 0, fellOff: 0, drips: 0, cascades: 0, surfaces: 0,
  };
  private onResize = () => this.resize();
  private onVisibility = () => {
    if (document.hidden) this.pause();
    else if (this.level !== "off") this.resume();
  };

  constructor(private canvas: HTMLCanvasElement) {
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("Canvas 2D is not available");
    this.ctx = ctx;
    this.resize();
    window.addEventListener("resize", this.onResize);
    document.addEventListener("visibilitychange", this.onVisibility);
  }

  setLevel(level: RainLevel) {
    this.level = level;
    this.stats.level = level;
    if (level === "off") {
      this.pause();
      this.clearAll();
    } else {
      this.nextFlash = performance.now() + rand(6000, 14000);
      this.resume();
    }
  }

  destroy() {
    this.pause();
    window.removeEventListener("resize", this.onResize);
    document.removeEventListener("visibilitychange", this.onVisibility);
  }

  private resize() {
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    this.W = window.innerWidth;
    this.H = window.innerHeight;
    this.canvas.width = Math.round(this.W * dpr);
    this.canvas.height = Math.round(this.H * dpr);
    this.canvas.style.width = `${this.W}px`;
    this.canvas.style.height = `${this.H}px`;
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  private clearAll() {
    this.streaks = []; this.fallers = []; this.beads = []; this.hangers = [];
    this.particles = []; this.ripples = []; this.wet.clear();
    this.ctx.clearRect(0, 0, this.W, this.H);
  }

  private resume() {
    if (this.running || this.level === "off") return;
    this.running = true;
    this.last = performance.now();
    this.raf = requestAnimationFrame(this.frame);
  }

  private pause() {
    this.running = false;
    cancelAnimationFrame(this.raf);
  }

  // ---------------------------------------------------------------- measuring
  private measure(now: number) {
    if (now - this.lastQuery > 400) {
      this.els = Array.from(document.querySelectorAll(SURFACE_SELECTOR));
      this.lastQuery = now;
    }
    this.rects.clear();
    this.hitSurfaces.length = 0;
    for (const el of this.els) {
      if (!el.isConnected) continue;
      const b = el.getBoundingClientRect();
      if (b.width < 2 || b.height < 2) continue;
      const r: Rect = { left: b.left, top: b.top, right: b.right, bottom: b.bottom, w: b.width, h: b.height };
      this.rects.set(el, r);
      if (b.width >= 40 && b.height >= 14 && b.top >= 0 && b.top < this.H && b.right > 0 && b.left < this.W) {
        this.hitSurfaces.push({ el, r });
      }
    }
    this.stats.surfaces = this.hitSurfaces.length;
  }

  /** First surface whose top edge is crossed while moving from y=py to y=y at horizontal position x. */
  private findHit(x: number, py: number, y: number) {
    let best: { el: Element; r: Rect } | null = null;
    for (const s of this.hitSurfaces) {
      const { r } = s;
      if (x < r.left || x > r.right) continue;
      if (py < r.top && y >= r.top && (!best || r.top < best.r.top)) best = s;
    }
    return best;
  }

  // ---------------------------------------------------------------- reactions
  private impact(x: number, s: { el: Element; r: Rect }, power: number, fromFall: boolean) {
    const { el, r } = s;
    this.stats.hits++;
    if (fromFall) this.stats.cascades++;
    if (this.ripples.length < 140) {
      this.ripples.push({ x, y: r.top, t: 0, max: rand(0.45, 0.8), maxR: rand(10, 22) * power });
    }
    const n = Math.round(rand(2, 5) * power);
    for (let i = 0; i < n && this.particles.length < 700; i++) {
      this.particles.push({
        x, y: r.top - 0.5,
        vx: rand(-70, 70), vy: -rand(80, 210) * Math.min(1.2, power),
        life: 0, max: rand(0.28, 0.55), r: rand(0.7, 1.5),
      });
    }
    this.wet.set(el, Math.min(1, (this.wet.get(el) ?? 0) + 0.09 * power));

    const now = performance.now();
    if (now - (this.bumped.get(el) ?? 0) > 420) {
      this.bumped.set(el, now);
      const amp = r.w > 420 ? 0.9 : 1.6;
      try {
        (el as HTMLElement).animate(
          [{ transform: "translateY(0px)" }, { transform: `translateY(${amp}px)` }, { transform: "translateY(0px)" }],
          { duration: 230, easing: "ease-out", composite: "add" },
        );
      } catch {
        /* Web Animations API unavailable – the canvas effects are enough */
      }
    }

    if (this.beads.length < 70 && Math.random() < 0.17 * power) {
      const rx = Math.min(r.w - 1, Math.max(1, x - r.left));
      const towardNearest = Math.random() < 0.75;
      const nearestIsLeft = rx < r.w / 2;
      const dir = towardNearest === nearestIsLeft ? -1 : 1;
      this.beads.push({ el, rx, dir, speed: rand(14, 30), r: rand(1.8, 3.2) });
      this.stats.beadsSpawned++;
    }
  }

  private spawnStreak() {
    const storm = this.level === "storm";
    const wind = storm ? rand(120, 220) : rand(40, 110);
    this.streaks.push({
      x: rand(-0.15 * this.W, 1.05 * this.W), y: -24,
      vx: wind, vy: storm ? rand(1000, 1500) : rand(720, 1050),
      len: rand(10, 22), a: rand(0.22, 0.6),
    });
  }

  // ---------------------------------------------------------------- frame loop
  private frame = (now: number) => {
    if (!this.running) return;
    const dt = Math.min(0.05, (now - this.last) / 1000);
    this.last = now;
    this.measure(now);
    this.update(dt, now);
    this.draw();
    this.stats.streaks = this.streaks.length;
    this.raf = requestAnimationFrame(this.frame);
  };

  private update(dt: number, now: number) {
    // spawn
    const base = this.level === "storm" ? 330 : 110;
    const rate = base * Math.min(1.6, Math.max(0.6, this.W / 1440));
    this.acc += rate * dt;
    while (this.acc >= 1) {
      this.acc -= 1;
      if (this.streaks.length < 650) this.spawnStreak();
    }

    // rain streaks
    for (let i = this.streaks.length - 1; i >= 0; i--) {
      const d = this.streaks[i];
      const py = d.y;
      d.x += d.vx * dt;
      d.y += d.vy * dt;
      const hit = this.findHit(d.x, py, d.y);
      if (hit) {
        this.impact(d.x, hit, 1, false);
        this.streaks.splice(i, 1);
      } else if (d.y > this.H + 30) {
        this.streaks.splice(i, 1);
      }
    }

    // heavy drops that fell off / dripped from components
    for (let i = this.fallers.length - 1; i >= 0; i--) {
      const f = this.fallers[i];
      const py = f.y;
      f.vy += 1650 * dt;
      f.x += f.vx * dt;
      f.y += f.vy * dt;
      const hit = this.findHit(f.x, py, f.y);
      if (hit) {
        this.impact(f.x, hit, 0.85 + f.r * 0.12, true);
        // sometimes the landed drop keeps running along the next component too
        if (this.beads.length < 70 && Math.random() < 0.38) {
          const rx = Math.min(hit.r.w - 1, Math.max(1, f.x - hit.r.left));
          this.beads.push({ el: hit.el, rx, dir: rx < hit.r.w / 2 ? -1 : 1, speed: 20, r: f.r * 0.8 });
          this.stats.beadsSpawned++;
        }
        this.fallers.splice(i, 1);
      } else if (f.y > this.H + 40) {
        this.fallers.splice(i, 1);
      }
    }

    // beads running along top edges
    for (let i = this.beads.length - 1; i >= 0; i--) {
      const b = this.beads[i];
      const r = this.rects.get(b.el);
      if (!r) { this.beads.splice(i, 1); continue; }
      b.speed = Math.min(150, b.speed + 95 * dt);
      b.rx += b.dir * b.speed * dt;
      if (b.rx <= 0 || b.rx >= r.w) {
        this.hangers.push({
          el: b.el, rx: b.rx <= 0 ? 0 : r.w, side: b.rx <= 0 ? "top-left" : "top-right",
          t: 0, dur: rand(0.22, 0.5), r: b.r, dir: b.dir,
        });
        this.beads.splice(i, 1);
      }
    }

    // wetness → drips from the bottom edge
    for (const [el, w] of this.wet) {
      const r = this.rects.get(el);
      if (!r) { this.wet.delete(el); continue; }
      let nw = w - 0.11 * dt;
      if (w > 0.3 && this.hangers.length < 45 && r.bottom > 0 && r.bottom < this.H && Math.random() < w * 0.55 * dt) {
        this.hangers.push({ el, rx: rand(r.w * 0.06, r.w * 0.94), side: "bottom", t: 0, dur: rand(0.7, 1.5), r: rand(2, 3), dir: 0 });
        this.stats.drips++;
        nw -= 0.07;
      }
      if (nw <= 0.01) this.wet.delete(el);
      else this.wet.set(el, nw);
    }

    // hanging drops swell, then fall
    for (let i = this.hangers.length - 1; i >= 0; i--) {
      const h = this.hangers[i];
      const r = this.rects.get(h.el);
      if (!r) { this.hangers.splice(i, 1); continue; }
      h.t += dt;
      if (h.t >= h.dur) {
        const { x, y } = this.hangerPos(h, r);
        this.fallers.push({ x, y, vx: h.dir * 22, vy: 30, r: Math.max(2, h.r) });
        if (h.side !== "bottom") this.stats.fellOff++;
        this.hangers.splice(i, 1);
      }
    }

    // splash particles + ripples
    for (let i = this.particles.length - 1; i >= 0; i--) {
      const p = this.particles[i];
      p.life += dt;
      p.vy += 820 * dt;
      p.x += p.vx * dt;
      p.y += p.vy * dt;
      if (p.life >= p.max) this.particles.splice(i, 1);
    }
    for (let i = this.ripples.length - 1; i >= 0; i--) {
      this.ripples[i].t += dt;
      if (this.ripples[i].t >= this.ripples[i].max) this.ripples.splice(i, 1);
    }

    // occasional distant lightning in storm mode
    if (this.level === "storm" && now > this.nextFlash) {
      this.flash = 1;
      this.nextFlash = now + rand(9000, 22000);
    }
    this.flash = Math.max(0, this.flash - dt * 2.4);
  }

  private hangerPos(h: Hanger, r: Rect) {
    if (h.side === "bottom") return { x: r.left + h.rx, y: r.bottom };
    // falls just outside the component edge so it visibly leaves the card
    return { x: h.side === "top-left" ? r.left - 2 : r.right + 2, y: r.top + 1 };
  }

  // ---------------------------------------------------------------- drawing
  private draw() {
    const c = this.ctx;
    c.clearRect(0, 0, this.W, this.H);

    if (this.flash > 0.02) {
      c.fillStyle = `rgba(170,205,255,${(this.flash * 0.07).toFixed(3)})`;
      c.fillRect(0, 0, this.W, this.H);
    }

    // wet glossy edges
    c.lineWidth = 1.2;
    for (const [el, w] of this.wet) {
      const r = this.rects.get(el);
      if (!r || r.top < -2 || r.top > this.H) continue;
      const g = c.createLinearGradient(r.left, 0, r.right, 0);
      const a = Math.min(0.7, w * 0.75);
      g.addColorStop(0, "rgba(125,211,252,0)");
      g.addColorStop(0.18, `rgba(150,220,255,${a.toFixed(3)})`);
      g.addColorStop(0.82, `rgba(150,220,255,${a.toFixed(3)})`);
      g.addColorStop(1, "rgba(125,211,252,0)");
      c.strokeStyle = g;
      c.beginPath();
      c.moveTo(r.left + 6, r.top + 0.5);
      c.lineTo(r.right - 6, r.top + 0.5);
      c.stroke();
    }

    // ripples
    c.lineWidth = 1;
    for (const rp of this.ripples) {
      const p = rp.t / rp.max;
      const rx = rp.maxR * p;
      c.strokeStyle = `rgba(160,225,255,${((1 - p) * 0.55).toFixed(3)})`;
      c.beginPath();
      c.ellipse(rp.x, rp.y, rx, rx * 0.28, 0, 0, Math.PI * 2);
      c.stroke();
    }

    // rain streaks (batched in three opacity buckets)
    c.lineWidth = 1.1;
    c.lineCap = "round";
    for (let bucket = 0; bucket < 3; bucket++) {
      c.strokeStyle = `rgba(170,220,255,${[0.22, 0.36, 0.55][bucket]})`;
      c.beginPath();
      for (const d of this.streaks) {
        if (Math.min(2, Math.floor((d.a - 0.22) / 0.13)) !== bucket) continue;
        const k = d.len / Math.hypot(d.vx, d.vy);
        c.moveTo(d.x, d.y);
        c.lineTo(d.x - d.vx * k, d.y - d.vy * k);
      }
      c.stroke();
    }

    // falling heavy drops (teardrops)
    c.fillStyle = "rgba(190,232,255,0.9)";
    for (const f of this.fallers) {
      const tail = Math.min(18, f.vy * 0.014);
      c.beginPath();
      c.moveTo(f.x, f.y - f.r - tail);
      c.quadraticCurveTo(f.x + f.r, f.y - f.r * 0.4, f.x + f.r * 0.7, f.y);
      c.arc(f.x, f.y, f.r * 0.9, 0, Math.PI);
      c.quadraticCurveTo(f.x - f.r, f.y - f.r * 0.4, f.x, f.y - f.r - tail);
      c.fill();
    }

    // beads on edges + swelling hanging drops
    for (const b of this.beads) {
      const r = this.rects.get(b.el);
      if (!r || r.top < -4 || r.top > this.H) continue;
      this.bead(r.left + b.rx, r.top, b.r, 1);
    }
    for (const h of this.hangers) {
      const r = this.rects.get(h.el);
      if (!r) continue;
      const { x, y } = this.hangerPos(h, r);
      if (y < -4 || y > this.H + 4) continue;
      const p = h.t / h.dur;
      this.bead(x, y + (h.side === "bottom" ? h.r * (0.4 + p * 0.9) : h.r * 0.5), h.r * (0.5 + 0.7 * p), 1 + p * 0.7);
    }

    // splash particles
    c.fillStyle = "rgba(200,238,255,0.85)";
    for (const p of this.particles) {
      const a = 1 - p.life / p.max;
      c.globalAlpha = Math.max(0, a);
      c.beginPath();
      c.arc(p.x, p.y, p.r, 0, Math.PI * 2);
      c.fill();
    }
    c.globalAlpha = 1;
  }

  private bead(x: number, y: number, r: number, stretch: number) {
    const c = this.ctx;
    c.fillStyle = "rgba(175,228,255,0.92)";
    c.beginPath();
    c.ellipse(x, y, r, r * stretch, 0, 0, Math.PI * 2);
    c.fill();
    c.fillStyle = "rgba(255,255,255,0.85)";
    c.beginPath();
    c.arc(x - r * 0.3, y - r * 0.3 * stretch, Math.max(0.5, r * 0.28), 0, Math.PI * 2);
    c.fill();
  }
}
