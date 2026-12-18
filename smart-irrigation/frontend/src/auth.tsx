import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, session, type Me } from "./api";
import { useI18n, type Lang } from "./i18n";

interface Auth {
  me: Me | null;
  /** True while the stored session is being checked at start-up. */
  checking: boolean;
  expired: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
  setMe: (me: Me) => void;
  setToken: (token: string) => void;
}

const Ctx = createContext<Auth | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const { lang, setLang } = useI18n();
  const [me, setMeState] = useState<Me | null>(null);
  const [checking, setChecking] = useState(Boolean(session.token));
  const [expired, setExpired] = useState(false);
  session.setLanguage(lang);

  const logout = useCallback(() => {
    session.set(null);
    setMeState(null);
  }, []);

  useEffect(() => {
    session.onUnauthorized(() => {
      session.set(null);
      setMeState(null);
      setExpired(true);
    });
    if (!session.token) return;
    api.me()
      .then(setMeState)
      .catch(() => session.set(null))
      .finally(() => setChecking(false));
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const res = await api.login(email, password);
    session.set(res.token);
    setExpired(false);
    setMeState(res.user);
    // The account's language wins on a new device, unless the user already chose one here.
    if (!localStorage.getItem("oepp.lang")) setLang(res.user.language as Lang);
  }, [setLang]);

  const value = useMemo<Auth>(() => ({
    me, checking, expired, login, logout,
    setMe: setMeState,
    setToken: (t: string) => session.set(t),
  }), [me, checking, expired, login, logout]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth(): Auth {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAuth outside AuthProvider");
  return v;
}
