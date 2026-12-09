import { AlertCircle, FileSearch, RefreshCw } from "lucide-react";
import { Button, Card, Skeleton } from "./ui/primitives";
export function ErrorState({
  error,
  retry,
}: {
  error: Error | null;
  retry?: () => void;
}) {
  return (
    <div role="alert" className="error-box">
      <AlertCircle size={18} />
      <span>{error?.message || "Something went wrong."}</span>
      {retry && (
        <Button variant="outline" onClick={retry}>
          <RefreshCw size={14} />
          Retry
        </Button>
      )}
    </div>
  );
}
export function Loading() {
  return (
    <div className="stack">
      <Skeleton className="h-20" />
      <Skeleton className="h-48" />
      <Skeleton className="h-32" />
    </div>
  );
}
export function Empty({
  title,
  children,
}: {
  title: string;
  children?: React.ReactNode;
}) {
  return (
    <div className="empty">
      <FileSearch size={32} />
      <h3>{title}</h3>
      {children && <p className="muted">{children}</p>}
    </div>
  );
}
export function Heading({
  eyebrow,
  title,
  description,
  action,
}: {
  eyebrow?: string;
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="page-heading">
      <div>
        {eyebrow && <div className="eyebrow">{eyebrow}</div>}
        <h1>{title}</h1>
        <p className="muted">{description}</p>
      </div>
      {action}
    </div>
  );
}
export function Stat({
  label,
  value,
  note,
}: {
  label: string;
  value: string | number;
  note?: string;
}) {
  return (
    <Card className="stat">
      <span className="muted text-sm">{label}</span>
      <strong>{value}</strong>
      {note && <small className="muted">{note}</small>}
    </Card>
  );
}
