import { useState, type FormEvent } from 'react';
import { motion } from 'framer-motion';
import { ArrowRight, Languages, Lock, ShieldCheck, User } from 'lucide-react';
import { loginUser, registerUser } from '../api/medilo';
import { LANGUAGE_META, type AuthUser, type Language } from '../types/medilo';

interface AuthViewProps {
  language: Language;
  onLanguageChange: (lang: Language) => void;
  onSuccess: (user: AuthUser) => void;
}

export function AuthView({ language, onLanguageChange, onSuccess }: AuthViewProps) {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [username, setUsername] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isHi = language === 'hi';

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res =
        mode === 'register'
          ? await registerUser(username, password, displayName)
          : await loginUser(username, password);
      onSuccess(res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <motion.section
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -12 }}
      transition={{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }}
      className="mx-auto grid max-w-6xl grid-cols-1 items-center gap-10 pb-12 pt-4 lg:grid-cols-12"
    >
      <div className="space-y-6 lg:col-span-6">
        <div className="space-y-3">
          <span className="inline-flex items-center gap-2 rounded-full border border-[#1f2de6]/25 bg-[#eef2ff] px-3.5 py-1 text-xs font-semibold text-[#1f2de6]">
            <ShieldCheck className="h-3.5 w-3.5" />
            {isHi ? 'निजी मेडिकल रिपोर्ट स्पेस' : 'Private Clinical Workspace'}
          </span>
          <h1 className="font-display text-4xl font-semibold leading-[1.06] tracking-[-0.04em] text-[#0b0c0e] sm:text-5xl">
            {isHi
              ? 'मेडिलो में आपका स्वागत है'
              : 'Welcome to Medilo'}
          </h1>
          <p className="max-w-[52ch] text-base leading-relaxed text-[#3e434d]">
            {isHi
              ? 'अपनी लैब रिपोर्ट जांचने और अपना निजी रिपोर्ट इतिहास सहेजने के लिए साइन इन करें या नया खाता बनाएं।'
              : 'Sign in or create a local account to analyze your lab reports and keep your personal report history separated and saved.'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#3e434d]">
            <Languages className="h-4 w-4 text-[#1f2de6]" />
            {isHi ? 'भाषा' : 'Language'}
          </span>
          <div
            role="radiogroup"
            aria-label="Language"
            className="inline-flex gap-1 rounded-xl border border-[#d0d5dd] bg-white p-1 shadow-sm"
          >
            {(['en', 'hi'] as const).map((lang) => {
              const active = language === lang;
              return (
                <button
                  key={lang}
                  type="button"
                  role="radio"
                  aria-checked={active}
                  onClick={() => onLanguageChange(lang)}
                  className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-all ${
                    active
                      ? 'bg-[#1f2de6] text-white shadow-sm'
                      : 'text-[#3e434d] hover:bg-[#eef0f3] hover:text-[#0b0c0e]'
                  }`}
                >
                  {LANGUAGE_META[lang].nativeLabel}
                </button>
              );
            })}
          </div>
        </div>

        <div className="observatory-card rounded-2xl bg-white p-6 sm:p-7">
          <div className="mb-5 grid grid-cols-2 gap-1 rounded-xl border border-[#d0d5dd] bg-[#eef0f3] p-1">
            <button
              type="button"
              onClick={() => {
                setMode('login');
                setError(null);
              }}
              className={`rounded-lg py-2.5 text-sm font-bold transition-all ${
                mode === 'login' ? 'bg-white text-[#1f2de6] shadow-xs' : 'text-[#5d6470]'
              }`}
            >
              {isHi ? 'साइन इन' : 'Sign In'}
            </button>
            <button
              type="button"
              onClick={() => {
                setMode('register');
                setError(null);
              }}
              className={`rounded-lg py-2.5 text-sm font-bold transition-all ${
                mode === 'register' ? 'bg-white text-[#1f2de6] shadow-xs' : 'text-[#5d6470]'
              }`}
            >
              {isHi ? 'नया खाता बनाएं' : 'Create Account'}
            </button>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-[#3e434d]">
                {isHi ? 'यूज़रनेम' : 'Username'}
              </label>
              <div className="relative">
                <User className="pointer-events-none absolute left-3.5 top-3.5 h-4 w-4 text-[#5d6470]" />
                <input
                  type="text"
                  required
                  minLength={3}
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder={isHi ? 'उदा. arvind_verma' : 'e.g. arvind_verma'}
                  className="w-full rounded-xl border border-[#d0d5dd] bg-white py-3 pl-10 pr-3 text-sm text-[#0b0c0e] focus:border-[#1f2de6] focus:outline-none"
                />
              </div>
            </div>

            {mode === 'register' && (
              <div>
                <label className="mb-1.5 block text-xs font-semibold text-[#3e434d]">
                  {isHi ? 'पूरा नाम (वैकल्पिक)' : 'Display Name (optional)'}
                </label>
                <input
                  type="text"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  placeholder={isHi ? 'उदा. अरविंद वर्मा' : 'e.g. Arvind Verma'}
                  className="w-full rounded-xl border border-[#d0d5dd] bg-white px-3.5 py-3 text-sm text-[#0b0c0e] focus:border-[#1f2de6] focus:outline-none"
                />
              </div>
            )}

            <div>
              <label className="mb-1.5 block text-xs font-semibold text-[#3e434d]">
                {isHi ? 'पासवर्ड' : 'Password'}
              </label>
              <div className="relative">
                <Lock className="pointer-events-none absolute left-3.5 top-3.5 h-4 w-4 text-[#5d6470]" />
                <input
                  type="password"
                  required
                  minLength={6}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••"
                  className="w-full rounded-xl border border-[#d0d5dd] bg-white py-3 pl-10 pr-3 text-sm text-[#0b0c0e] focus:border-[#1f2de6] focus:outline-none"
                />
              </div>
            </div>

            {error && (
              <div
                role="alert"
                className="rounded-xl border border-[#dc2626]/30 bg-[#fef2f2] px-3.5 py-2.5 text-xs font-semibold text-[#991b1b]"
              >
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={loading}
              className="inline-flex min-h-[50px] w-full items-center justify-center gap-2 rounded-xl bg-[#1f2de6] px-6 py-3 font-display text-base font-semibold text-white shadow-lg shadow-[#1f2de6]/20 transition-all hover:bg-[#1723bd] disabled:opacity-60"
            >
              {loading
                ? isHi
                  ? 'प्रतीक्षा करें...'
                  : 'Please wait...'
                : mode === 'login'
                  ? isHi
                    ? 'साइन इन करें'
                    : 'Sign In'
                  : isHi
                    ? 'खाता बनाएं और आगे बढ़ें'
                    : 'Create Account & Continue'}
              <ArrowRight className="h-4 w-4" />
            </button>
          </form>
        </div>
      </div>

      <div className="hidden lg:col-span-6 lg:block" />
    </motion.section>
  );
}
