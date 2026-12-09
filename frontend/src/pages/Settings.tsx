import { useQuery } from "@tanstack/react-query";
import { ShieldCheck } from "lucide-react";
import { api } from "../api";
import type { Settings as Configuration } from "../types";
import { Card, Badge } from "../components/ui/primitives";
import { Heading, Loading, ErrorState } from "../components/shared";
export default function Settings() {
  const q = useQuery({
    queryKey: ["settings"],
    queryFn: () => api<Configuration>("/settings"),
    refetchInterval: 30000,
  });
  return (
    <>
      <Heading
        eyebrow="WORKSPACE CONFIGURATION"
        title="Settings"
        description="A read-only view of the infrastructure behind your answers."
      />
      {q.isPending ? (
        <Loading />
      ) : q.error ? (
        <ErrorState error={q.error} retry={() => void q.refetch()} />
      ) : (
        <>
          <Card>
            <h3>Service availability</h3>
            <p className="muted">
              Live connectivity and model installation checks. No generation
              requests are made.
            </p>
            <div className="service-grid">
              {Object.entries({ laravel: true, ...q.data.services }).map(
                ([name, ready]) => (
                  <div className="service" key={name}>
                    <span
                      className={`status-dot ${ready ? "online" : "offline"}`}
                    />
                    <strong>{name}</strong>
                    <Badge
                      className={ready ? "status-indexed" : "status-failed"}
                    >
                      {ready ? "Available" : "Unavailable"}
                    </Badge>
                  </div>
                ),
              )}
            </div>
          </Card>
          <Card>
            <h3>AI configuration</h3>
            <dl className="config-list">
              {Object.entries(q.data)
                .filter(([key]) => key !== "services" && key !== "message")
                .map(([key, value]) => (
                  <div key={key}>
                    <dt>{key.replaceAll("_", " ")}</dt>
                    <dd>{value == null ? "Unavailable" : String(value)}</dd>
                  </div>
                ))}
            </dl>
          </Card>
        </>
      )}
      <Card className="security-note">
        <ShieldCheck />
        <div>
          <h3>Configuration stays on the server</h3>
          <p className="muted">
            Passwords, API keys and internal service URLs are never sent to this
            dashboard. Contact the administrator to change infrastructure
            settings.
          </p>
        </div>
      </Card>
    </>
  );
}
