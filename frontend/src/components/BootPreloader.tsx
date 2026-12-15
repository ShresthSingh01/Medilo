import { useEffect, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { Stethoscope } from 'lucide-react';

interface BootPreloaderProps {
  onComplete?: () => void;
}

export function BootPreloader({ onComplete }: BootPreloaderProps) {
  const [visible, setVisible] = useState(() => {
    if (typeof window === 'undefined') return true;
    return !window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  });
  const [progress, setProgress] = useState(18);

  useEffect(() => {
    if (!visible) {
      onComplete?.();
      return;
    }

    const t1 = window.setTimeout(() => setProgress(68), 140);
    const t2 = window.setTimeout(() => setProgress(100), 380);
    const t3 = window.setTimeout(() => {
      setVisible(false);
      onComplete?.();
    }, 760);

    return () => {
      window.clearTimeout(t1);
      window.clearTimeout(t2);
      window.clearTimeout(t3);
    };
  }, [onComplete, visible]);

  return (
    <AnimatePresence>
      {visible && (
        <motion.div
          initial={{ y: 0, opacity: 1 }}
          exit={{ y: '-100%', opacity: 1 }}
          transition={{ duration: 0.52, ease: [0.76, 0, 0.24, 1] }}
          className="fixed inset-0 z-50 flex flex-col items-center justify-center bg-[#0b0c0e] text-[#eef0f3]"
          aria-label="Loading Medilo"
        >
          <div className="flex flex-col items-center gap-6 px-6">
            <motion.div
              initial={{ scale: 0.88, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              transition={{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }}
              className="flex items-center gap-3.5"
            >
              <span className="flex h-12 w-12 items-center justify-center rounded-xl bg-[#1f2de6] text-white shadow-lg shadow-[#1f2de6]/30">
                <Stethoscope className="h-6 w-6" />
              </span>
              <span className="font-display text-3xl font-semibold tracking-[-0.04em]">
                Medilo
              </span>
            </motion.div>

            <div className="w-56 space-y-2">
              <div className="h-[2px] w-full overflow-hidden rounded-full bg-[#252830]">
                <motion.div
                  className="h-full bg-[#1f2de6]"
                  initial={{ width: '0%' }}
                  animate={{ width: `${progress}%` }}
                  transition={{ duration: 0.3, ease: [0.22, 1, 0.36, 1] }}
                />
              </div>
              <div className="flex items-center justify-between font-mono text-[11px] text-[#8e8f92]">
                <span>CLINICAL INSTRUMENT</span>
                <span>{progress}%</span>
              </div>
            </div>
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
