import { useQuery } from "@tanstack/react-query";
import { indexedDocuments } from "../api";
import { ErrorState } from "./shared";
export default function DocumentSelector({
  value,
  onChange,
}: {
  value: string[] | null;
  onChange: (v: string[] | null) => void;
}) {
  const docs = useQuery({
    queryKey: ["indexed-documents"],
    queryFn: indexedDocuments,
  });
  return (
    <details className="document-selector">
      <summary>
        Search scope ·{" "}
        {value === null
          ? "All my indexed documents"
          : `${value.length} selected`}
      </summary>
      {docs.error ? (
        <ErrorState error={docs.error} />
      ) : (
        <>
          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={value === null}
              onChange={(e) => onChange(e.target.checked ? null : [])}
            />
            All my indexed documents
          </label>
          {docs.data?.map((doc) => (
            <label key={doc.id} className="checkbox-label">
              <input
                type="checkbox"
                checked={value === null || value.includes(doc.id)}
                onChange={(e) => {
                  const current = value ?? docs.data!.map((d) => d.id);
                  onChange(
                    e.target.checked
                      ? [...current, doc.id]
                      : current.filter((id) => id !== doc.id),
                  );
                }}
              />
              {doc.original_filename}
            </label>
          ))}
          {!docs.isPending && !docs.data?.length && (
            <p className="muted text-sm">
              No indexed documents. Upload a file first.
            </p>
          )}
        </>
      )}
    </details>
  );
}
