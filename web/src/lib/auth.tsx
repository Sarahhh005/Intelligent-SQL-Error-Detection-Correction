"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";

import { api, AUTH_EVENT, getToken, setToken } from "@/lib/api";
import type { LoginRequest, RegisterRequest, UserOut } from "@/lib/types";

type AuthStatus = "loading" | "authenticated" | "anonymous";

interface AuthContextValue {
  user: UserOut | null;
  status: AuthStatus;
  isAdmin: boolean;
  login: (body: LoginRequest) => Promise<UserOut>;
  register: (body: RegisterRequest) => Promise<UserOut>;
  logout: () => void;
  refresh: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [user, setUser] = useState<UserOut | null>(null);
  const [status, setStatus] = useState<AuthStatus>("loading");

  const refresh = useCallback(async () => {
    if (!getToken()) {
      setUser(null);
      setStatus("anonymous");
      return;
    }
    try {
      const me = await api.me();
      setUser(me);
      setStatus("authenticated");
    } catch {
      // A 401 already cleared the token; any other failure leaves us signed out for safety.
      setUser(null);
      setStatus(getToken() ? "authenticated" : "anonymous");
    }
  }, []);

  useEffect(() => {
    void refresh();
    const onChange = () => {
      if (!getToken()) {
        setUser(null);
        setStatus("anonymous");
      }
    };
    const onStorage = (e: StorageEvent) => {
      if (e.key === null || e.key === "sqlagent.token") void refresh();
    };
    window.addEventListener(AUTH_EVENT, onChange);
    window.addEventListener("storage", onStorage);
    return () => {
      window.removeEventListener(AUTH_EVENT, onChange);
      window.removeEventListener("storage", onStorage);
    };
  }, [refresh]);

  const login = useCallback(async (body: LoginRequest) => {
    const res = await api.login(body);
    setToken(res.access_token);
    setUser(res.user);
    setStatus("authenticated");
    return res.user;
  }, []);

  const register = useCallback(async (body: RegisterRequest) => {
    const res = await api.register(body);
    setToken(res.access_token);
    setUser(res.user);
    setStatus("authenticated");
    return res.user;
  }, []);

  const logout = useCallback(() => {
    setToken(null);
    setUser(null);
    setStatus("anonymous");
    router.replace("/login");
  }, [router]);

  const value = useMemo<AuthContextValue>(
    () => ({ user, status, isAdmin: user?.role === "admin", login, register, logout, refresh }),
    [user, status, login, register, logout, refresh],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}
