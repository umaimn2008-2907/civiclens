import React, { useState } from "react";
import { api, setStoredToken } from "../api/client";
import { LogoHeader } from "../components/LogoHeader";
import { TRANSLATIONS } from "../i18n/translations";
import { Language, User } from "../types";
import { Compass, Lock, PlayCircle, Shield, UserPlus } from "lucide-react";

interface AuthPortalProps {
  language: Language;
  onChangeLanguage: (lang: Language) => void;
  onAuthenticated: (user: User, isDemo: boolean) => void;
}

export const AuthPortal: React.FC<AuthPortalProps> = ({
  language,
  onChangeLanguage,
  onAuthenticated,
}) => {
  const t = TRANSLATIONS[language];
  const [tab, setTab] = useState<"citizen_login" | "citizen_register" | "inspector_login">("citizen_login");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Login states (separated so Citizen and Inspector tabs never overwrite each other)
  const [citIdentifier, setCitIdentifier] = useState("");
  const [citPassword, setCitPassword] = useState("");
  const [inspIdentifier, setInspIdentifier] = useState("");
  const [inspPassword, setInspPassword] = useState("");

  // Register states
  const [fullName, setFullName] = useState("");
  const [mobile, setMobile] = useState("");
  const [email, setEmail] = useState("");
  const [regPassword, setRegPassword] = useState("");
  const [regLang, setRegLang] = useState<Language>(language);

  const handleCitizenLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await api.loginCitizen(citIdentifier.trim(), citPassword);
      setStoredToken(res.access_token);
      onAuthenticated(res.user, Boolean(res.is_demo));
    } catch (err: any) {
      setError(err.message || "Sign in failed.");
    } finally {
      setLoading(false);
    }
  };

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await api.registerCitizen({
        full_name: fullName.trim(),
        mobile_number: mobile.trim(),
        email: email.trim() || undefined,
        password: regPassword,
        preferred_language: regLang,
      });
      setStoredToken(res.access_token);
      onChangeLanguage(regLang);
      onAuthenticated(res.user, false);
    } catch (err: any) {
      setError(err.message || "Registration failed.");
    } finally {
      setLoading(false);
    }
  };

  const handleInspectorLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await api.loginInspector(inspIdentifier.trim(), inspPassword);
      setStoredToken(res.access_token);
      onAuthenticated(res.user, false);
    } catch (err: any) {
      setError(err.message || "Inspector sign in failed.");
    } finally {
      setLoading(false);
    }
  };

  const handleTryDemo = async () => {
    setError(null);
    setLoading(true);
    try {
      const res = await api.startDemo(language);
      setStoredToken(res.access_token);
      onAuthenticated(res.user, true);
    } catch (err: any) {
      setError(err.message || "Could not start demo session.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex flex-col bg-slate-100">
      <LogoHeader language={language} onChangeLanguage={onChangeLanguage} />

      <main className="flex-1 max-w-5xl w-full mx-auto px-4 py-8 grid grid-cols-1 lg:grid-cols-12 gap-8 items-center">
        {/* Left Road-Themed Value Proposition */}
        <section className="lg:col-span-5 space-y-5">
          <div className="rounded-2xl bg-slate-900 text-slate-100 p-6 border border-slate-800 shadow-lg space-y-4">
            <div className="flex items-center gap-3">
              <img
                src="/civiclens-logo.png"
                alt="CIVICLENS Logo"
                className="w-16 h-16 rounded-full bg-white p-1 object-contain"
              />
              <div>
                <h1 className="text-2xl font-bold tracking-tight text-white">CIVICLENS</h1>
                <p className="text-xs font-semibold uppercase tracking-wider text-amber-400">
                  Report · Verify · Prioritise · Resolve
                </p>
              </div>
            </div>
            <p className="text-sm text-slate-300 leading-relaxed">
              Transparent municipal accountability connecting citizens, field technicians, and inspectors with live camera evidence, 50m duplicate intelligence, and regional road-priority scoring.
            </p>
            <div className="grid grid-cols-2 gap-2.5 text-xs">
              <div className="rounded-lg bg-slate-800/80 border border-slate-700 p-3">
                <div className="font-semibold text-amber-400">50m Geo-Cluster</div>
                <div className="text-slate-400 mt-0.5">GPS + pHash + NLP dedup</div>
              </div>
              <div className="rounded-lg bg-slate-800/80 border border-slate-700 p-3">
                <div className="font-semibold text-amber-400">Priority Engine</div>
                <div className="text-slate-400 mt-0.5">0.40S + 0.35R + 0.25D</div>
              </div>
              <div className="rounded-lg bg-slate-800/80 border border-slate-700 p-3">
                <div className="font-semibold text-amber-400">3 Languages</div>
                <div className="text-slate-400 mt-0.5">English · தமிழ் · हिन्दी</div>
              </div>
              <div className="rounded-lg bg-slate-800/80 border border-slate-700 p-3">
                <div className="font-semibold text-amber-400">Civil Score</div>
                <div className="text-slate-400 mt-0.5">+3 report · +2 feedback</div>
              </div>
            </div>
          </div>

          <div className="rounded-xl bg-white border border-slate-200 p-4 text-xs text-slate-600 space-y-1.5 shadow-sm">
            <div className="font-semibold text-slate-800 flex items-center gap-1.5">
              <Compass className="w-4 h-4 text-slate-700" /> Quick Sandbox & Staff Access
            </div>
            <div>• <b>Citizen Demo:</b> Click <b>{t.tryDemo}</b> (zero setup, isolated sandbox)</div>
            <div className="flex flex-wrap items-center gap-2">
              <span>• <b>Citizen:</b> <code className="bg-slate-100 px-1 rounded">+919840012345</code> / <code className="bg-slate-100 px-1 rounded">Citizen@123</code></span>
              <button
                type="button"
                onClick={() => {
                  setTab("citizen_login");
                  setCitIdentifier("+919840012345");
                  setCitPassword("Citizen@123");
                  setError(null);
                }}
                className="text-[11px] font-semibold text-amber-700 hover:underline"
              >
                Auto-fill
              </button>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <span>• <b>Inspector:</b> <code className="bg-slate-100 px-1 rounded">INSP-101</code> / <code className="bg-slate-100 px-1 rounded">Inspector@123</code></span>
              <button
                type="button"
                onClick={() => {
                  setTab("inspector_login");
                  setInspIdentifier("INSP-101");
                  setInspPassword("Inspector@123");
                  setError(null);
                }}
                className="text-[11px] font-semibold text-amber-700 hover:underline"
              >
                Auto-fill
              </button>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <span>• <b>Admin:</b> <code className="bg-slate-100 px-1 rounded">+919000000001</code> / <code className="bg-slate-100 px-1 rounded">Admin@123</code></span>
              <button
                type="button"
                onClick={() => {
                  setTab("inspector_login");
                  setInspIdentifier("+919000000001");
                  setInspPassword("Admin@123");
                  setError(null);
                }}
                className="text-[11px] font-semibold text-amber-700 hover:underline"
              >
                Auto-fill
              </button>
            </div>
          </div>
        </section>

        {/* Right Auth Card */}
        <section className="lg:col-span-7">
          <div className="rounded-2xl bg-white border border-slate-200 shadow-sm overflow-hidden">
            <div className="grid grid-cols-3 border-b border-slate-200 bg-slate-50 text-xs sm:text-sm font-semibold">
              <button
                type="button"
                onClick={() => { setTab("citizen_login"); setError(null); }}
                className={`py-3.5 px-2 text-center border-b-2 transition ${
                  tab === "citizen_login"
                    ? "border-slate-900 text-slate-900 bg-white"
                    : "border-transparent text-slate-500 hover:text-slate-800"
                }`}
              >
                {t.citizenPortal}
              </button>
              <button
                type="button"
                onClick={() => { setTab("citizen_register"); setError(null); }}
                className={`py-3.5 px-2 text-center border-b-2 transition flex items-center justify-center gap-1.5 ${
                  tab === "citizen_register"
                    ? "border-slate-900 text-slate-900 bg-white"
                    : "border-transparent text-slate-500 hover:text-slate-800"
                }`}
              >
                <UserPlus className="w-4 h-4 hidden sm:inline" />
                <span>{t.register}</span>
              </button>
              <button
                type="button"
                onClick={() => { setTab("inspector_login"); setError(null); }}
                className={`py-3.5 px-2 text-center border-b-2 transition flex items-center justify-center gap-1.5 ${
                  tab === "inspector_login"
                    ? "border-amber-500 text-slate-900 bg-white"
                    : "border-transparent text-slate-500 hover:text-slate-800"
                }`}
              >
                <Shield className="w-4 h-4 hidden sm:inline" />
                <span>{t.inspectorPortal}</span>
              </button>
            </div>

            <div className="p-6 sm:p-8 space-y-5">
              {error && (
                <div className="p-3 rounded-lg bg-red-50 border border-red-200 text-red-700 text-sm font-medium">
                  {error}
                </div>
              )}

              {tab === "citizen_login" && (
                <form onSubmit={handleCitizenLogin} autoComplete="on" className="space-y-4">
                  <div>
                    <label htmlFor="cit-identifier" className="block text-xs font-semibold text-slate-700 mb-1">
                      {t.mobileNumber} / Email
                    </label>
                    <input
                      id="cit-identifier"
                      name="username"
                      type="text"
                      autoComplete="username"
                      required
                      value={citIdentifier}
                      onChange={(e) => setCitIdentifier(e.target.value)}
                      placeholder="+919840012345"
                      className="w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-slate-800"
                    />
                  </div>
                  <div>
                    <label htmlFor="cit-password" className="block text-xs font-semibold text-slate-700 mb-1">{t.password}</label>
                    <input
                      id="cit-password"
                      name="password"
                      type="password"
                      autoComplete="current-password"
                      required
                      value={citPassword}
                      onChange={(e) => setCitPassword(e.target.value)}
                      placeholder="••••••••"
                      className="w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-slate-800"
                    />
                  </div>
                  <button
                    type="submit"
                    disabled={loading}
                    className="w-full py-2.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white font-semibold text-sm transition disabled:opacity-60"
                  >
                    {loading ? "..." : t.signIn}
                  </button>

                  <div className="relative py-2">
                    <div className="absolute inset-0 flex items-center">
                      <div className="w-full border-t border-slate-200" />
                    </div>
                    <div className="relative flex justify-center text-xs uppercase">
                      <span className="bg-white px-3 text-slate-400 font-semibold">Judge / Guest Preview</span>
                    </div>
                  </div>

                  <button
                    type="button"
                    onClick={handleTryDemo}
                    disabled={loading}
                    className="w-full py-2.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold text-sm flex items-center justify-center gap-2 transition"
                  >
                    <PlayCircle className="w-4 h-4" />
                    <span>{t.tryDemo}</span>
                  </button>
                </form>
              )}

              {tab === "citizen_register" && (
                <form onSubmit={handleRegister} autoComplete="on" className="space-y-4">
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div>
                      <label htmlFor="reg-fullname" className="block text-xs font-semibold text-slate-700 mb-1">{t.fullName}</label>
                      <input
                        id="reg-fullname"
                        name="name"
                        type="text"
                        autoComplete="name"
                        required
                        value={fullName}
                        onChange={(e) => setFullName(e.target.value)}
                        className="w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-slate-800"
                      />
                    </div>
                    <div>
                      <label htmlFor="reg-mobile" className="block text-xs font-semibold text-slate-700 mb-1">{t.mobileNumber}</label>
                      <input
                        id="reg-mobile"
                        name="tel"
                        type="tel"
                        autoComplete="tel"
                        required
                        value={mobile}
                        onChange={(e) => setMobile(e.target.value)}
                        placeholder="+91..."
                        className="w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-slate-800"
                      />
                    </div>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div>
                      <label htmlFor="reg-email" className="block text-xs font-semibold text-slate-700 mb-1">{t.emailOptional}</label>
                      <input
                        id="reg-email"
                        name="email"
                        type="email"
                        autoComplete="email"
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                        className="w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-slate-800"
                      />
                    </div>
                    <div>
                      <label htmlFor="reg-lang" className="block text-xs font-semibold text-slate-700 mb-1">{t.preferredLanguage}</label>
                      <select
                        id="reg-lang"
                        value={regLang}
                        onChange={(e) => setRegLang(e.target.value as Language)}
                        className="w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-slate-800"
                      >
                        <option value="en">English</option>
                        <option value="ta">தமிழ் (Tamil)</option>
                        <option value="hi">हिन्दी (Hindi)</option>
                      </select>
                    </div>
                  </div>
                  <div>
                    <label htmlFor="reg-password" className="block text-xs font-semibold text-slate-700 mb-1">{t.password}</label>
                    <input
                      id="reg-password"
                      name="new-password"
                      type="password"
                      autoComplete="new-password"
                      required
                      minLength={6}
                      value={regPassword}
                      onChange={(e) => setRegPassword(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-slate-800"
                    />
                  </div>
                  <button
                    type="submit"
                    disabled={loading}
                    className="w-full py-2.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white font-semibold text-sm transition"
                  >
                    {loading ? "..." : t.register}
                  </button>
                </form>
              )}

              {tab === "inspector_login" && (
                <form onSubmit={handleInspectorLogin} autoComplete="on" className="space-y-4">
                  <div className="p-3 rounded-lg bg-slate-100 border border-slate-200 text-xs text-slate-700 flex items-start gap-2">
                    <Lock className="w-4 h-4 text-slate-800 shrink-0 mt-0.5" />
                    <span>{t.inspectorLoginHint}</span>
                  </div>
                  <div>
                    <label htmlFor="insp-identifier" className="block text-xs font-semibold text-slate-700 mb-1">{t.badgeOrMobile}</label>
                    <input
                      id="insp-identifier"
                      name="username"
                      type="text"
                      autoComplete="username"
                      required
                      value={inspIdentifier}
                      onChange={(e) => setInspIdentifier(e.target.value)}
                      placeholder="INSP-101 or +919000000002"
                      className="w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-slate-800"
                    />
                  </div>
                  <div>
                    <label htmlFor="insp-password" className="block text-xs font-semibold text-slate-700 mb-1">{t.password}</label>
                    <input
                      id="insp-password"
                      name="password"
                      type="password"
                      autoComplete="current-password"
                      required
                      value={inspPassword}
                      onChange={(e) => setInspPassword(e.target.value)}
                      placeholder="••••••••"
                      className="w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-slate-800"
                    />
                  </div>
                  <button
                    type="submit"
                    disabled={loading}
                    className="w-full py-2.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white font-semibold text-sm transition"
                  >
                    {loading ? "..." : `${t.signIn} · ${t.inspectorPortal}`}
                  </button>
                </form>
              )}
            </div>
          </div>
        </section>
      </main>
    </div>
  );
};
