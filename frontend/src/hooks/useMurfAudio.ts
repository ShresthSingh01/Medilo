import { useCallback, useEffect, useRef, useState } from 'react';
import type { Language } from '../types/medilo';

interface UseMurfAudioReturn {
  isPlaying: boolean;
  audioLevel: number;
  currentTime: number;
  duration: number;
  activeSourceId: string | null;
  playAudio: (
    audioUrl: string | null | undefined,
    sourceId: string,
    fallbackText?: string,
    language?: Language
  ) => void;
  togglePlayPause: () => void;
  stop: () => void;
  seek: (time: number) => void;
}

export function useMurfAudio(): UseMurfAudioReturn {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const rafRef = useRef<number | null>(null);
  const analyserRef = useRef<AnalyserNode | null>(null);
  const dataArrayRef = useRef<Uint8Array<ArrayBuffer> | null>(null);

  const [isPlaying, setIsPlaying] = useState(false);
  const [audioLevel, setAudioLevel] = useState(0);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [activeSourceId, setActiveSourceId] = useState<string | null>(null);

  const stopMeter = useCallback(() => {
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    setAudioLevel(0);
  }, []);

  const startMeter = useCallback(() => {
    stopMeter();
    const tick = (now: number) => {
      if (analyserRef.current && dataArrayRef.current) {
        analyserRef.current.getByteFrequencyData(dataArrayRef.current);
        let sum = 0;
        const len = Math.min(24, dataArrayRef.current.length);
        for (let i = 0; i < len; i++) {
          sum += dataArrayRef.current[i];
        }
        const normalized = Math.min(1, sum / (len * 180));
        // If CORS zeroes out analyser, use smooth harmonic envelope
        if (normalized > 0.01) {
          setAudioLevel(normalized);
        } else {
          setAudioLevel(0.28 + Math.abs(Math.sin(now * 0.008)) * 0.45);
        }
      } else {
        setAudioLevel(0.28 + Math.abs(Math.sin(now * 0.008)) * 0.45);
      }
      rafRef.current = requestAnimationFrame(tick);
    };
    rafRef.current = requestAnimationFrame(tick);
  }, [stopMeter]);

  const stop = useCallback(() => {
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.currentTime = 0;
    }
    if ('speechSynthesis' in window) {
      window.speechSynthesis.cancel();
    }
    stopMeter();
    setIsPlaying(false);
    setCurrentTime(0);
    setActiveSourceId(null);
  }, [stopMeter]);

  const speakWithBrowserFallback = useCallback(
    (text: string, language: Language, sourceId: string) => {
      if (!('speechSynthesis' in window) || !text) {
        setIsPlaying(false);
        setActiveSourceId(null);
        return;
      }
      window.speechSynthesis.cancel();
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.lang = language === 'hi' ? 'hi-IN' : 'en-IN';
      utterance.rate = 0.94;
      utterance.onstart = () => {
        setIsPlaying(true);
        setActiveSourceId(sourceId);
        startMeter();
      };
      utterance.onend = () => {
        stopMeter();
        setIsPlaying(false);
        setActiveSourceId(null);
      };
      utterance.onerror = () => {
        stopMeter();
        setIsPlaying(false);
        setActiveSourceId(null);
      };
      window.speechSynthesis.speak(utterance);
    },
    [startMeter, stopMeter]
  );

  const playAudio = useCallback(
    (
      audioUrl: string | null | undefined,
      sourceId: string,
      fallbackText = '',
      language: Language = 'en'
    ) => {
      stop();

      if (!audioUrl) {
        if (fallbackText) {
          speakWithBrowserFallback(fallbackText, language, sourceId);
        }
        return;
      }

      const audio = new Audio(audioUrl);
      audio.crossOrigin = 'anonymous';
      audioRef.current = audio;
      setActiveSourceId(sourceId);

      // Attach Web Audio Analyser when permitted
      try {
        const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
        if (AudioCtx) {
          const ctx = new AudioCtx();
          const source = ctx.createMediaElementSource(audio);
          const analyser = ctx.createAnalyser();
          analyser.fftSize = 64;
          source.connect(analyser);
          analyser.connect(ctx.destination);
          analyserRef.current = analyser;
          dataArrayRef.current = new Uint8Array(analyser.frequencyBinCount);
        }
      } catch {
        analyserRef.current = null;
      }

      audio.onloadedmetadata = () => setDuration(audio.duration || 0);
      audio.ontimeupdate = () => setCurrentTime(audio.currentTime || 0);
      audio.onplay = () => {
        setIsPlaying(true);
        startMeter();
      };
      audio.onpause = () => {
        setIsPlaying(false);
        stopMeter();
      };
      audio.onended = () => {
        setIsPlaying(false);
        setCurrentTime(0);
        setActiveSourceId(null);
        stopMeter();
      };
      audio.onerror = () => {
        stopMeter();
        if (fallbackText) {
          speakWithBrowserFallback(fallbackText, language, sourceId);
        } else {
          setIsPlaying(false);
          setActiveSourceId(null);
        }
      };

      audio.play().catch(() => {
        if (fallbackText) {
          speakWithBrowserFallback(fallbackText, language, sourceId);
        }
      });
    },
    [speakWithBrowserFallback, startMeter, stop, stopMeter]
  );

  const togglePlayPause = useCallback(() => {
    if (!audioRef.current) return;
    if (audioRef.current.paused) {
      audioRef.current.play().catch(() => {});
    } else {
      audioRef.current.pause();
    }
  }, []);

  const seek = useCallback((time: number) => {
    if (!audioRef.current) return;
    audioRef.current.currentTime = time;
    setCurrentTime(time);
  }, []);

  useEffect(() => stop, [stop]);

  return {
    isPlaying,
    audioLevel,
    currentTime,
    duration,
    activeSourceId,
    playAudio,
    togglePlayPause,
    stop,
    seek,
  };
}
