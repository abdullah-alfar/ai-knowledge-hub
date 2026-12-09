import { useState } from "react";
import { FileText, ExternalLink } from "lucide-react";
import type { Source } from "../types";
import { Button, Dialog, DialogContent } from "./ui/primitives";
export function Sources({ sources }: { sources: Source[] }) {
  const [selected, setSelected] = useState<Source | null>(null);
  return (
    <>
      <div className="sources">
        {sources.map((s) => (
          <Button
            key={s.source_id}
            variant="outline"
            className="source-button"
            onClick={() => setSelected(s)}
          >
            <span className="citation-index">{s.source_id}</span>
            <FileText size={14} />
            {s.filename}
            <small>{s.similarity?.toFixed(3) ?? "Cosine unavailable"}</small>
            <ExternalLink size={12} />
          </Button>
        ))}
      </div>
      <Dialog
        open={!!selected}
        onOpenChange={(o) => {
          if (!o) setSelected(null);
        }}
      >
        {selected && (
          <DialogContent
            title={`Source [${selected.source_id}]`}
            description={selected.filename}
            sheet
          >
            <dl className="details">
              {Object.entries({
                Filename: selected.filename,
                "Page number": selected.page_number ?? "Not available",
                "Source ID": selected.source_id,
                "Chunk ID": selected.chunk_id,
                "Document ID": selected.document_id,
                "Similarity score": selected.similarity ?? "Unavailable",
              }).map(([k, v]) => (
                <div key={k}>
                  <dt>{k}</dt>
                  <dd>{v}</dd>
                </div>
              ))}
            </dl>
            <h3>Original source text</h3>
            <pre className="source-text">
              {selected.source_text ?? selected.text}
            </pre>
            <h3>Document metadata</h3>
            <pre>
              {selected.metadata
                ? JSON.stringify(selected.metadata, null, 2)
                : "No metadata in this saved source snapshot."}
            </pre>
          </DialogContent>
        )}
      </Dialog>
    </>
  );
}
