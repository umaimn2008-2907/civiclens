import { Language } from "../types";
import { TRANSLATIONS } from "../i18n/translations";
import { LogOut, ShieldAlert } from "lucide-react";

interface Props {
  language: Language;
  onChangeLanguage: (lang: Language) => void;
  portalLabel?: string;
  userName?: string;
  isDemo?: boolean;
  onLogout?: () => void;
}

export function LogoHeader({
  language,
  onChangeLanguage,
  portalLabel,
  userName,
  isDemo,
  onLogout,
}: Props) {
  const t = TRANSLATIONS[language];
  return (
    <header className="bg-slate-900 text-slate-50 border-b border-slate-800 road-stripe-bg">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="h-11 w-11 rounded-full bg-white p-0.5 shadow-sm overflow-hidden flex items-center justify-center shrink-0">
            <img
              src="/civiclens-logo.png"
              alt="CIVICLENS Road Intelligence Logo"
              className="h-full w-full object-contain rounded-full"
            />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="text-lg font-bold tracking-tight text-white">CIVICLENS</span>
              {portalLabel && (
                <span className="text-[11px] font-semibold uppercase tracking-wider px-2 py-0.5 rounded-full bg-slate-800 text-amber-400 border border-slate-700">
                  {portalLabel}
                </span>
              )}
              {isDemo && (
                <span className="text-[11px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-full bg-amber-500 text-slate-950">
                  DEMO
                </span>
              )}
            </div>
            <p className="text-xs text-slate-400 hidden sm:block">{t.appTagline}</p>
          </div>
        </div>

        <div className="flex items-center gap-2.5">
          <div
            className="inline-flex rounded-lg bg-slate-800 p-0.5 border border-slate-700"
            role="group"
            aria-label={t.preferredLanguage}
          >
            {(
              [
                ["en", "EN"],
                ["ta", "தமிழ்"],
                ["hi", "हिन्दी"],
              ] as const
            ).map(([code, label]) => (
              <button
                key={code}
                type="button"
                onClick={() => onChangeLanguage(code)}
                className={`px-2.5 py-1 text-xs font-medium rounded-md transition ${
                  language === code
                    ? "bg-amber-500 text-slate-950 font-semibold"
                    : "text-slate-300 hover:text-white"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          {userName && (
            <span className="hidden md:inline-block text-xs text-slate-300 font-medium px-2">
              {userName}
            </span>
          )}

          {onLogout && (
            <button
              type="button"
              onClick={onLogout}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 transition"
            >
              <LogOut className="w-3.5 h-3.5" />
              <span>{t.logout}</span>
            </button>
          )}
        </div>
      </div>

      {isDemo && (
        <div className="bg-amber-500/15 border-t border-amber-500/30 text-amber-200 text-xs py-1.5 px-4">
          <div className="max-w-7xl mx-auto flex items-center gap-2">
            <ShieldAlert className="w-4 h-4 text-amber-400 shrink-0" />
            <span>{t.demoBanner}</span>
          </div>
        </div>
      )}
    </header>
  );
}
