import { useEffect, useRef, useState } from "react";

import { cull, hitTest, ROW_HEIGHT, TimeScale } from "../lib/view.ts";
import type { TraceModel } from "../lib/trace-model.ts";
import type { ResolvedTheme } from "../lib/ui-store.ts";

interface TimelineCanvasProps {
  model: TraceModel;
  selectedSpanId: string | null;
  theme: ResolvedTheme;
  onSelectSpan: (spanId: string) => void;
}

const VIEW_HEIGHT = 360;

function spanColor(cls: string): string {
  const style = getComputedStyle(document.documentElement);
  return style.getPropertyValue(`--span-${cls}`).trim() || style.getPropertyValue("--span-step").trim();
}

function tokenColor(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function tokenColorOr(name: string, fallbackName: string): string {
  return tokenColor(name) || tokenColor(fallbackName);
}

export function TimelineCanvas({ model, selectedSpanId, theme, onSelectSpan }: TimelineCanvasProps) {
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [width, setWidth] = useState(900);
  const [scrollTop, setScrollTop] = useState(0);
  const [scale, setScale] = useState(() => TimeScale.fit(model, 900));

  useEffect(() => {
    const node = viewportRef.current;
    if (!node) return;
    const resize = new ResizeObserver(([entry]) => {
      const nextWidth = Math.max(320, Math.floor(entry.contentRect.width));
      setWidth(nextWidth);
      setScale(TimeScale.fit(model, nextWidth));
    });
    resize.observe(node);
    return () => resize.disconnect();
  }, [model]);

  useEffect(() => {
    setScale(TimeScale.fit(model, width));
  }, [model, width]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.floor(width * dpr);
    canvas.height = Math.floor(VIEW_HEIGHT * dpr);
    canvas.style.width = `${width}px`;
    canvas.style.height = `${VIEW_HEIGHT}px`;

    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const colors = new Map(model.rows.map((span) => [span.cls, spanColor(span.cls)]));
    const bgColor = tokenColorOr("--bg-raised", "--bg");
    const textColor = tokenColorOr("--text", "--text-dim");
    const failureColor = tokenColorOr("--failure", "--span-error");
    const accentColor = tokenColorOr("--accent", "--span-model");
    const stepColor = tokenColorOr("--span-step", "--text-dim");
    const stateColor = tokenColorOr("--span-state", "--text-dim");
    const fontFamily = tokenColor("--font-mono") || "ui-monospace, monospace";
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, VIEW_HEIGHT);
    ctx.fillStyle = bgColor;
    ctx.fillRect(0, 0, width, VIEW_HEIGHT);

    const vp = { scale, scrollTopPx: scrollTop, heightPx: VIEW_HEIGHT };
    const culled = cull(model, vp);
    ctx.font = `11px ${fontFamily}`;
    ctx.textBaseline = "middle";

    for (const span of culled.visible) {
      const y = span.row * ROW_HEIGHT - scrollTop + 5;
      const end = span.t1 ?? model.tMax;
      const x0 = Math.max(-10, scale.toPx(span.t0));
      const x1 = Math.min(width + 10, Math.max(scale.toPx(end), x0 + 2));
      const barHeight = 12;
      ctx.fillStyle = colors.get(span.cls) ?? stepColor;
      ctx.globalAlpha = span.t1 === null ? 0.45 : 0.86;
      ctx.fillRect(x0, y, x1 - x0, barHeight);
      ctx.globalAlpha = 1;
      if (span.error) {
        ctx.fillStyle = failureColor;
        ctx.fillRect(x0, y, 2, barHeight);
      }
      if (span.spanId === selectedSpanId) {
        ctx.strokeStyle = accentColor;
        ctx.lineWidth = 2;
        ctx.strokeRect(x0 - 2, y - 2, x1 - x0 + 4, barHeight + 4);
      }
      ctx.fillStyle = textColor;
      const labelX = Math.max(x0 + 6, span.depth * 10 + 8);
      if (labelX < width - 60) ctx.fillText(span.name, labelX, y + barHeight / 2, 180);

      for (const marker of span.markers) {
        const mx = scale.toPx(marker.t);
        if (mx < -6 || mx > width + 6) continue;
        ctx.save();
        ctx.translate(mx, y + barHeight / 2);
        ctx.rotate(Math.PI / 4);
        ctx.fillStyle = colors.get(marker.cls) ?? stateColor;
        ctx.fillRect(-4, -4, 8, 8);
        ctx.restore();
      }
    }
  }, [
    model,
    scale,
    scrollTop,
    selectedSpanId,
    theme,
    width,
  ]);

  const onClick = (event: React.MouseEvent<HTMLCanvasElement>) => {
    const rect = event.currentTarget.getBoundingClientRect();
    const hit = hitTest(model, { scale, scrollTopPx: scrollTop, heightPx: VIEW_HEIGHT }, event.clientX - rect.left, event.clientY - rect.top);
    if (hit.kind === "span" || hit.kind === "marker") onSelectSpan(hit.span.spanId);
  };

  const onWheel = (event: React.WheelEvent<HTMLCanvasElement>) => {
    if (!event.metaKey && !event.ctrlKey && !event.shiftKey) return;
    event.preventDefault();
    const rect = event.currentTarget.getBoundingClientRect();
    const factor = event.deltaY < 0 ? 1.25 : 0.8;
    setScale((current) => current.zoomAt(event.clientX - rect.left, factor));
  };

  return (
    <div className="timeline-panel">
      <div className="timeline-panel__axis">
        <span>{new Date(model.tMin).toLocaleTimeString()}</span>
        <strong>Timeline</strong>
        <span>{new Date(model.tMax).toLocaleTimeString()}</span>
      </div>
      <div
        ref={viewportRef}
        className="timeline-viewport"
        onScroll={(event) => setScrollTop(event.currentTarget.scrollTop)}
      >
        <canvas ref={canvasRef} onClick={onClick} onWheel={onWheel} />
        <div style={{ height: `${Math.max(VIEW_HEIGHT, model.rows.length * ROW_HEIGHT)}px` }} />
      </div>
    </div>
  );
}
