import { createContext, useContext, useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, post, token } from "./api";
import type { User } from "./types";
const Context = createContext<{
  user: User | undefined;
  loading: boolean;
  error: Error | null;
  refresh: () => void;
  signin: (token: string) => void;
  logout: () => Promise<void>;
}>({
  user: undefined,
  loading: true,
  error: null,
  refresh: () => {},
  signin: () => {},
  logout: async () => {},
});
export function AuthProvider({ children }: { children: React.ReactNode }) {
  const client = useQueryClient();
  const [hasToken, setHasToken] = useState(!!token());
  const me = useQuery({
    queryKey: ["me"],
    queryFn: ({ signal }) =>
      api<{ user: User }>("/me", { signal, timeoutMs: 15_000 }),
    // Attempt the request even when the browser reports offline, so it can fail
    // with a retry action instead of leaving authentication paused forever.
    networkMode: "always",
    enabled: hasToken,
    retry: false,
  });
  useEffect(() => {
    const expired = () => {
      setHasToken(false);
      client.clear();
    };
    window.addEventListener("hub:expired", expired);
    return () => window.removeEventListener("hub:expired", expired);
  }, [client]);
  return (
    <Context.Provider
      value={{
        user: hasToken ? me.data?.user : undefined,
        loading: hasToken && me.isPending,
        error: hasToken ? me.error : null,
        refresh: () => {
          void me.refetch();
        },
        signin: (value) => {
          client.clear();
          sessionStorage.setItem("hub.token", value);
          setHasToken(true);
        },
        logout: async () => {
          await post("/logout");
          sessionStorage.removeItem("hub.token");
          setHasToken(false);
          client.clear();
        },
      }}
    >
      {children}
    </Context.Provider>
  );
}
export function useAuth() {
  return useContext(Context);
}
