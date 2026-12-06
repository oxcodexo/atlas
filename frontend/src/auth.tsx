import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import * as api from "./api";
import i18n, { type Language } from "./i18n";

type AuthStatus = "loading" | "authenticated" | "anonymous";

interface AuthContextValue {
  status: AuthStatus;
  user: api.User | null;
  login: (username: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  updateLanguage: (language: Language) => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>("loading");
  const [user, setUser] = useState<api.User | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .getSession()
      .then((session) => {
        if (!cancelled) {
          setUser(session.user);
          setStatus("authenticated");
          void i18n.changeLanguage(session.user.language);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setUser(null);
          setStatus("anonymous");
          void i18n.changeLanguage("en");
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const login = useCallback(async (username: string, password: string) => {
    const session = await api.login(username, password);
    await i18n.changeLanguage(session.user.language);
    setUser(session.user);
    setStatus("authenticated");
  }, []);

  const logout = useCallback(async () => {
    try {
      await api.logout();
    } finally {
      await i18n.changeLanguage("en");
      setUser(null);
      setStatus("anonymous");
    }
  }, []);

  const updateLanguage = useCallback(async (language: Language) => {
    const updated = await api.updateLanguage(language);
    await i18n.changeLanguage(updated.language);
    setUser(updated);
  }, []);

  const value = useMemo(
    () => ({ status, user, login, logout, updateLanguage }),
    [status, user, login, logout, updateLanguage],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (context === null) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return context;
}
