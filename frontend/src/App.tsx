import { useEffect, useState } from "react";
import { api, getStoredToken, setStoredToken } from "./api/client";
import { AuthPortal } from "./pages/AuthPortal";
import { CitizenPortal } from "./pages/CitizenPortal";
import { InspectorPortal } from "./pages/InspectorPortal";
import { Language, User } from "./types";

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [isDemo, setIsDemo] = useState(false);
  const [language, setLanguage] = useState<Language>("en");
  const [booting, setBooting] = useState(true);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setBooting(false);
      return;
    }
    api
      .getMe()
      .then((u) => {
        setUser(u);
        setIsDemo(Boolean(u.is_demo));
        if (u.preferred_language === "en" || u.preferred_language === "ta" || u.preferred_language === "hi") {
          setLanguage(u.preferred_language);
        }
      })
      .catch((err: any) => {
        if (err?.status === 401 || err?.status === 403 || err?.status === 404) {
          setStoredToken(null);
        }
      })
      .finally(() => setBooting(false));
  }, []);

  const handleLogout = () => {
    setStoredToken(null);
    setUser(null);
    setIsDemo(false);
  };

  if (booting) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-900 text-slate-100 text-sm font-semibold">
        Loading CIVICLENS...
      </div>
    );
  }

  if (!user) {
    return (
      <AuthPortal
        language={language}
        onChangeLanguage={setLanguage}
        onAuthenticated={(u, demo) => {
          setUser(u);
          setIsDemo(demo);
          if (u.preferred_language === "en" || u.preferred_language === "ta" || u.preferred_language === "hi") {
            setLanguage(u.preferred_language);
          }
        }}
      />
    );
  }

  if (user.role === "inspector" || user.role === "admin") {
    return (
      <InspectorPortal
        user={user}
        language={language}
        onChangeLanguage={setLanguage}
        onLogout={handleLogout}
      />
    );
  }

  return (
    <CitizenPortal
      user={user}
      isDemo={isDemo}
      language={language}
      onChangeLanguage={setLanguage}
      onLogout={handleLogout}
      onUserRefresh={setUser}
    />
  );
}
