interface VoiceWaveformProps {
  isPlaying: boolean;
  audioLevel: number;
  bars?: number;
}

export function VoiceWaveform({ isPlaying, audioLevel, bars = 24 }: VoiceWaveformProps) {
  return (
    <div className="flex h-8 items-center gap-1" aria-hidden="true">
      {Array.from({ length: bars }, (_, idx) => {
        const centerDist = Math.abs(idx - bars / 2) / (bars / 2);
        const envelope = 1 - centerDist * 0.55;
        const heightPct = isPlaying
          ? Math.max(18, Math.min(100, (0.28 + audioLevel * 0.95 * envelope) * 100 * (0.65 + 0.35 * Math.sin(idx * 1.3 + audioLevel * 8))))
          : 18 + envelope * 14;

        return (
          <span
            key={idx}
            className="w-1 rounded-full bg-[#2DD4BF] transition-all duration-100"
            style={{
              height: `${heightPct}%`,
              opacity: isPlaying ? 0.95 : 0.3,
            }}
          />
        );
      })}
    </div>
  );
}
