import { useEffect, useRef } from 'react';
import { useTheme } from '../../app/theme';

export interface AtlasPoint {
  x: number;
  y: number;
  family: number;
}

/**
 * The Paragraph Atlas as a 2-D canvas (D18: the 3-D atlas is cut). P5a draws the frame and grid only; the corpus
 * builder decodes atlas.bin into points and colours them by family. Decorative for screen readers: the table twin
 * carries the same data.
 */
export function AtlasCanvas({ points, label }: { points: AtlasPoint[]; label: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const { theme } = useTheme();

  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas?.getContext?.('2d');
    if (!canvas || !ctx) return;
    const draw = () => {
      const dpr = window.devicePixelRatio || 1;
      const { width, height } = canvas.getBoundingClientRect();
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const css = getComputedStyle(canvas);
      const rule = css.getPropertyValue('--rule-soft').trim() || 'rgba(0,0,0,.1)';
      const ink = css.getPropertyValue('--archive').trim() || '#4A5A6A';
      ctx.clearRect(0, 0, width, height);
      ctx.strokeStyle = rule;
      ctx.lineWidth = 1;
      const step = 48;
      for (let x = step; x < width; x += step) {
        ctx.beginPath();
        ctx.moveTo(Math.round(x) + 0.5, 0);
        ctx.lineTo(Math.round(x) + 0.5, height);
        ctx.stroke();
      }
      for (let y = step; y < height; y += step) {
        ctx.beginPath();
        ctx.moveTo(0, Math.round(y) + 0.5);
        ctx.lineTo(width, Math.round(y) + 0.5);
        ctx.stroke();
      }
      ctx.fillStyle = ink;
      for (const p of points) {
        ctx.beginPath();
        ctx.arc(p.x * width, p.y * height, 1.6, 0, Math.PI * 2);
        ctx.fill();
      }
    };
    draw();
    const ro = new ResizeObserver(draw);
    ro.observe(canvas);
    return () => ro.disconnect();
  }, [points, theme]);

  return <canvas ref={ref} className="atlas__canvas" role="img" aria-label={label} />;
}
