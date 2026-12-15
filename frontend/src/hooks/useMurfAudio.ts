import { useCallback, useEffect, useRef, useState } from 'react';
import { LANGUAGE_META, type Language } from '../types/medilo';

interface UseMurfAudioReturn {
  isPlaying: boolean;
  audioLevel: number;
  currentTime: number;
  duration: number;
  activeSourceId: string | null;
  unlockAudio: () => void;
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

const SILENT_WAV_DATA_URI =
  'data:audio/wav;base64,UklGRigAAABXQVZFZm10IBIAAAABAAEARKwAAIhYAQACABAAAABkYXRhAgAAAAEA';

export function useMurfAudio(): UseMurfAudioReturn {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const hasAudioSrcRef = useRef(false);
  const rafRef = useRef<number | null>(null);
  const speechActiveRef = useRef(false);
  const utteranceRef = useRef<SpeechSynthesisUtterance | null>(null);
  const speakTimerRef = useRef<number | null>(null);
  const voicesRef = useRef<SpeechSynthesisVoice[]>([]);
  const lastSpeechRef = useRef<{ text: string; language: Language; sourceId: string } | null>(null);

  const [isPlaying, setIsPlaying] = useState(false);
  const [audioLevel, setAudioLevel] = useState(0);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [activeSourceId, setActiveSourceId] = useState<string | null>(null);

  // Keep speechSynthesis voice list warm across browsers
  useEffect(() => {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) return;
    const loadVoices = () => {
      voicesRef.current = window.speechSynthesis.getVoices();
    };
    loadVoices();
    window.speechSynthesis.addEventListener?.('voiceschanged', loadVoices);
    return () => {
      window.speechSynthesis.removeEventListener?.('voiceschanged', loadVoices);
    };
  }, []);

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
      const level = 0.28 + Math.abs(Math.sin(now * 0.0085)) * 0.48;
      setAudioLevel(level);
      rafRef.current = requestAnimationFrame(tick);
    };
    rafRef.current = requestAnimationFrame(tick);
  }, [stopMeter]);

  const getOrCreateAudio = useCallback(() => {
    if (typeof Audio === 'undefined') return null;
    if (!audioRef.current) {
      audioRef.current = new Audio();
    }
    return audioRef.current;
  }, []);

  const unlockAudio = useCallback(() => {
    const audio = getOrCreateAudio();
    if (!audio || hasAudioSrcRef.current) return;
    try {
      audio.muted = true;
      audio.src = SILENT_WAV_DATA_URI;
      const p = audio.play();
      if (p && typeof p.then === 'function') {
        p.then(() => {
          if (!hasAudioSrcRef.current) {
            audio.pause();
            audio.currentTime = 0;
            audio.muted = false;
          }
        }).catch(() => {
          audio.muted = false;
        });
      } else {
        audio.muted = false;
      }
    } catch {
      audio.muted = false;
    }
  }, [getOrCreateAudio]);

  const stop = useCallback(() => {
    if (speakTimerRef.current !== null) {
      window.clearTimeout(speakTimerRef.current);
      speakTimerRef.current = null;
    }
    if (audioRef.current) {
      audioRef.current.onloadedmetadata = null;
      audioRef.current.ontimeupdate = null;
      audioRef.current.onplay = null;
      audioRef.current.onpause = null;
      audioRef.current.onended = null;
      audioRef.current.onerror = null;
      audioRef.current.pause();
      audioRef.current.removeAttribute('src');
      hasAudioSrcRef.current = false;
    }
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel();
    }
    utteranceRef.current = null;
    speechActiveRef.current = false;
    stopMeter();
    setIsPlaying(false);
    setCurrentTime(0);
    setDuration(0);
    setActiveSourceId(null);
  }, [stopMeter]);

  const speakWithBrowserFallback = useCallback(
    (text: string, language: Language, sourceId: string) => {
      if (typeof window === 'undefined' || !('speechSynthesis' in window) || !text) {
        setIsPlaying(false);
        setActiveSourceId(null);
        return;
      }

      if (speakTimerRef.current !== null) {
        window.clearTimeout(speakTimerRef.current);
        speakTimerRef.current = null;
      }
      window.speechSynthesis.cancel();
      speechActiveRef.current = true;
      lastSpeechRef.current = { text, language, sourceId };

      const targetLocale = LANGUAGE_META[language]?.speechLocale ?? 'en-IN';
      const targetPrefix = targetLocale.split('-')[0].toLowerCase();

      const pickVoice = () => {
        const voices = voicesRef.current.length
          ? voicesRef.current
          : window.speechSynthesis.getVoices();
        if (!voices.length) return null;
        const preferredNames =
          targetPrefix === 'hi'
            ? ['google हिन्दी', 'hindi', 'hemant', 'kalpana', 'swara', 'madhur', 'rahul']
            : ['google india', 'ravi', 'heera', 'neerja', 'prabhat', 'rohan', 'india'];
        return (
          voices.find(
            (v) =>
              v.lang.toLowerCase() === targetLocale.toLowerCase() &&
              preferredNames.some((n) => v.name.toLowerCase().includes(n))
          ) ||
          voices.find((v) => v.lang.toLowerCase() === targetLocale.toLowerCase()) ||
          voices.find((v) => v.lang.toLowerCase().startsWith(`${targetPrefix}-`)) ||
          voices.find((v) => v.lang.toLowerCase() === targetPrefix) ||
          null
        );
      };

      const startSpeaking = () => {
        const utterance = new SpeechSynthesisUtterance(text);
        utteranceRef.current = utterance;
        utterance.lang = targetLocale;
        const matchedVoice = pickVoice();
        if (matchedVoice) {
          utterance.voice = matchedVoice;
        }
        utterance.rate = 0.92;
        utterance.onstart = () => {
          setIsPlaying(true);
          setActiveSourceId(sourceId);
          startMeter();
        };
        utterance.onend = () => {
          utteranceRef.current = null;
          speechActiveRef.current = false;
          stopMeter();
          setIsPlaying(false);
          setActiveSourceId(null);
        };
        utterance.onerror = () => {
          utteranceRef.current = null;
          speechActiveRef.current = false;
          stopMeter();
          setIsPlaying(false);
          setActiveSourceId(null);
        };
        setActiveSourceId(sourceId);
        setIsPlaying(true);
        startMeter();
        window.speechSynthesis.speak(utterance);
      };

      // Delay slightly after cancel() to avoid Chrome/Edge dropping the utterance
      speakTimerRef.current = window.setTimeout(startSpeaking, 60);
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
      if (fallbackText) {
        lastSpeechRef.current = { text: fallbackText, language, sourceId };
      }

      if (!audioUrl) {
        if (fallbackText) {
          speakWithBrowserFallback(fallbackText, language, sourceId);
        }
        return;
      }

      const audio = getOrCreateAudio();
      if (!audio) {
        if (fallbackText) {
          speakWithBrowserFallback(fallbackText, language, sourceId);
        }
        return;
      }

      audio.muted = false;
      hasAudioSrcRef.current = true;
      audio.src = audioUrl;
      setActiveSourceId(sourceId);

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
        hasAudioSrcRef.current = false;
        audio.removeAttribute('src');
        stopMeter();
        if (fallbackText) {
          speakWithBrowserFallback(fallbackText, language, sourceId);
        } else {
          setIsPlaying(false);
          setActiveSourceId(null);
        }
      };

      audio.play().catch(() => {
        hasAudioSrcRef.current = false;
        audio.removeAttribute('src');
        if (fallbackText) {
          speakWithBrowserFallback(fallbackText, language, sourceId);
        }
      });
    },
    [getOrCreateAudio, speakWithBrowserFallback, startMeter, stop, stopMeter]
  );

  const togglePlayPause = useCallback(() => {
    if (audioRef.current && hasAudioSrcRef.current) {
      if (audioRef.current.paused) {
        audioRef.current.play().catch(() => {});
      } else {
        audioRef.current.pause();
      }
      return;
    }

    if (speechActiveRef.current || isPlaying) {
      stop();
      return;
    }

    if (lastSpeechRef.current) {
      const { text, language, sourceId } = lastSpeechRef.current;
      speakWithBrowserFallback(text, language, sourceId);
    }
  }, [isPlaying, speakWithBrowserFallback, stop]);

  const seek = useCallback((time: number) => {
    if (!audioRef.current || !hasAudioSrcRef.current) return;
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
    unlockAudio,
    playAudio,
    togglePlayPause,
    stop,
    seek,
  };
}
