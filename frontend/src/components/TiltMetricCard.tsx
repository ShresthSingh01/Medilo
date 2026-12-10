import { useRef, useState, type MouseEvent } from 'react';
import { motion } from 'framer-motion';
import { Volume2 } from 'lucide-react';
import type { ClinicalMetric } from '../types/medilo';

interface TiltMetricCardProps {
  metric: ClinicalMetric;
  index: number;
  active: boolean;
  onClick: () => void;
}

function statusStyles(status: string) {
  const s = (status || '').toLowerCase();
  if (s === 'red') {
    return {
      dot: 'bg-[#FB7185] shadow-[0_0_10px_#FB7185]',
      badge: 'border-[#FB7185]/40 bg-[#FB7185]/15 text-[#FECDD3]',
      glow: 'rgba(251, 113, 133, 0.16)',
      label: 'Urgent',
    };
  }
  if (s === 'yellow' || s === 'amber') {
    return {
      dot: 'bg-[#F59E0B] shadow-[0_0_10px_#F59E0B]',
      badge: 'border-[#F59E0B]/40 bg-[#F59E0B]/15 text-[#FDE68A]',
      glow: 'rgba(245, 158, 11, 0.16)',
      label: 'Attention',
    };
  }
  return {
    dot: 'bg-[#34D399] shadow-[0_0_10px_#34D399]',
    badge: 'border-[#34D399]/35 bg-[#34D399]/10 text-[#A7F3D0]',
    glow: 'rgba(45, 212, 191, 0.16)',
    label: 'Normal',
  };
}

export function TiltMetricCard({ metric, index, active, onClick }: TiltMetricCardProps) {
  const cardRef = useRef<HTMLButtonElement>(null);
  const [tilt, setTilt] = useState({ rx: 0, ry: 0, mx: 50, my: 50, hovered: false });

  const st = statusStyles(metric.status);

  const handleMouseMove = (e: MouseEvent<HTMLButtonElement>) => {
    if (!cardRef.current) return;
    const rect = cardRef.current.getBoundingClientRect();
    const px = (e.clientX - rect.left) / rect.width;
    const py = (e.clientY - rect.top) / rect.height;
    setTilt({
      rx: (0.5 - py) * 10,
      ry: (px - 0.5) * 12,
      mx: px * 100,
      my: py * 100,
      hovered: true,
    });
  };

  const handleMouseLeave = () => {
    setTilt({ rx: 0, ry: 0, mx: 50, my: 50, hovered: false });
  };

  return (
    <motion.button
      ref={cardRef}
      type="button"
      initial={{ opacity: 0, y: 18 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: Math.min(0.45, index * 0.05), duration: 0.4, ease: [0.22, 1, 0.36, 1] }}
      onMouseMove={handleMouseMove}
      onMouseLeave={handleMouseLeave}
      onClick={onClick}
      style={{
        transform: `perspective(950px) rotateX(${tilt.rx}deg) rotateY(${tilt.ry}deg) translateZ(${
          tilt.hovered ? '8px' : '0px'
        })`,
        transition: tilt.hovered
          ? 'transform 80ms linear, border-color 200ms ease'
          : 'transform 380ms cubic-bezier(0.22, 1, 0.36, 1), border-color 200ms ease',
      }}
      className={`observatory-card relative flex flex-col justify-between gap-4 overflow-hidden rounded-2xl p-6 text-left will-change-transform ${
        active ? 'border-[#2DD4BF] bg-[#2DD4BF]/10' : ''
      }`}
    >
      {/* Dynamic Cursor Specular Spotlight */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 transition-opacity duration-300"
        style={{
          opacity: tilt.hovered || active ? 1 : 0,
          background: `radial-gradient(320px circle at ${tilt.mx}% ${tilt.my}%, ${st.glow}, transparent 65%)`,
        }}
      />

      <div className="relative z-10 space-y-3">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span className={`h-2.5 w-2.5 rounded-full ${st.dot}`} />
            <h3 className="font-display text-lg font-bold text-[#F1F5F9]">{metric.label}</h3>
          </div>
          <span
            className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border transition-colors ${
              active
                ? 'border-[#2DD4BF]/60 bg-[#2DD4BF]/20 text-[#2DD4BF]'
                : 'border-slate-700/70 bg-slate-900/50 text-[#64748B]'
            }`}
          >
            <Volume2 className={`h-4 w-4 ${active ? 'animate-pulse' : ''}`} />
          </span>
        </div>
        <p className="text-base leading-relaxed text-[#94A3B8]">{metric.description}</p>
      </div>

      <div className="relative z-10 flex items-center justify-between pt-2">
        <span className={`rounded-lg border px-3 py-1 font-mono text-sm font-semibold ${st.badge}`}>
          {metric.value_badge}
        </span>
        <span className="text-xs font-medium text-[#94A3B8]">{st.label}</span>
      </div>
    </motion.button>
  );
}
