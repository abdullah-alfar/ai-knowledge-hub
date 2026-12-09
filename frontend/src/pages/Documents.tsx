import { useState, useRef } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  UploadCloud,
  FileText,
  Download,
  Trash2,
  Search,
  RotateCcw,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";
import { toast } from "sonner";
import { api, post, upload, download } from "../api";
import type { Document, Page } from "../types";
import {
  Badge,
  Button,
  Card,
  Dialog,
  DialogContent,
  DialogClose,
  Table,
} from "../components/ui/primitives";
import { Heading, Loading, ErrorState, Empty } from "../components/shared";
const statuses = [
  "pending",
  "processing",
  "indexed",
  "failed",
  "deleting",
  "delete_failed",
];
export default function Documents() {
  const client = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [progress, setProgress] = useState<number | null>(null);
  const [dragging, setDragging] = useState(false);
  const [detail, setDetail] = useState<Document | null>(null);
  const [remove, setRemove] = useState<Document | null>(null);
  const [busy, setBusy] = useState(false);
  const query = useQuery({
    queryKey: ["documents", search, status, page],
    queryFn: () =>
      api<Page<Document>>(
        `/documents?${new URLSearchParams({ ...(search ? { search } : {}), ...(status ? { status } : {}), page: String(page) })}`,
      ),
    refetchInterval: 2000,
  });
  const refresh = () => {
    void client.invalidateQueries({ queryKey: ["documents"] });
    void client.invalidateQueries({ queryKey: ["indexed-documents"] });
    void client.invalidateQueries({ queryKey: ["dashboard"] });
  };
  async function addFiles(files: FileList | null) {
    if (!files || progress !== null) return;
    for (const file of Array.from(files)) {
      if (
        !/\.(pdf|docx|txt|md|markdown)$/i.test(file.name) ||
        file.size > 9_999_360
      ) {
        toast.error("Choose a PDF, DOCX, TXT, or Markdown file under 9.9 MB.");
        continue;
      }
      try {
        setProgress(0);
        await upload(file, setProgress);
        toast.success(`${file.name} uploaded. Indexing is queued.`);
        refresh();
      } catch (e) {
        toast.error((e as Error).message);
      } finally {
        setProgress(null);
      }
    }
    if (input.current) input.current.value = "";
  }
  async function retry(doc: Document) {
    try {
      await post(`/documents/${doc.id}/retry`);
      refresh();
      toast.success("Indexing queued again.");
    } catch (e) {
      toast.error((e as Error).message);
    }
  }
  async function deleteDoc() {
    if (!remove) return;
    setBusy(true);
    try {
      await api(`/documents/${remove.id}`, { method: "DELETE" });
      toast.success("Deletion queued. Document chunks will be removed.");
      setRemove(null);
      setDetail(null);
      refresh();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const currentDetail =
    query.data?.data.find((d) => d.id === detail?.id) || detail;
  return (
    <>
      <Heading
        eyebrow="KNOWLEDGE LIBRARY"
        title="Documents"
        description="The source of every grounded answer. Upload, index, and manage your files."
        action={
          <Button
            onClick={() => input.current?.click()}
            disabled={progress !== null}
          >
            <UploadCloud size={16} />
            Upload document
          </Button>
        }
      />
      <Card
        className={`upload-zone ${dragging ? "dragging" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          void addFiles(e.dataTransfer.files);
        }}
      >
        <UploadCloud size={30} />
        <div>
          <strong>
            Drop documents here, or{" "}
            <button
              className="text-link"
              onClick={() => input.current?.click()}
            >
              browse files
            </button>
          </strong>
          <p className="muted text-sm">
            PDF, DOCX, TXT, and Markdown · Up to 9.9 MB per file
          </p>
        </div>
        <input
          ref={input}
          aria-label="Upload documents"
          type="file"
          multiple
          accept=".pdf,.docx,.txt,.md,.markdown"
          hidden
          onChange={(e) => void addFiles(e.target.files)}
        />
        {progress !== null && (
          <div className="upload-progress">
            <progress max={100} value={progress} />
            <span>{progress}% uploaded</span>
          </div>
        )}
      </Card>
      <Card className="library">
        <div className="table-toolbar">
          <div>
            <h3>
              Your documents <Badge>{query.data?.meta?.total ?? "…"}</Badge>
            </h3>
            <p className="muted text-sm">Statuses refresh every 2 seconds.</p>
          </div>
          <div className="filters">
            <div className="search-field">
              <Search size={16} />
              <input
                aria-label="Search documents"
                placeholder="Search documents…"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
              />
            </div>
            <select
              aria-label="Filter status"
              value={status}
              onChange={(e) => {
                setStatus(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All statuses</option>
              {statuses.map((s) => (
                <option key={s} value={s}>
                  {s.replace("_", " ")}
                </option>
              ))}
            </select>
          </div>
        </div>
        {query.isPending ? (
          <Loading />
        ) : query.error ? (
          <ErrorState error={query.error} retry={() => void query.refetch()} />
        ) : query.data.data.length ? (
          <Table>
            <thead>
              <tr>
                <th>Document</th>
                <th>Status</th>
                <th>Size</th>
                <th>Chunks</th>
                <th>Indexed at</th>
                <th>
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {query.data.data.map((doc) => (
                <tr key={doc.id}>
                  <td>
                    <button
                      className="document-name"
                      onClick={() => setDetail(doc)}
                    >
                      <span className="file-icon">
                        <FileText size={19} />
                      </span>
                      <span>
                        <strong>{doc.original_filename}</strong>
                        <small>
                          {doc.original_filename
                            .split(".")
                            .pop()
                            ?.toUpperCase()}
                        </small>
                      </span>
                    </button>
                  </td>
                  <td>
                    <Badge className={`status-${doc.status}`}>
                      <span className="status-dot" />
                      {doc.status.replace("_", " ")}
                    </Badge>
                  </td>
                  <td>{(doc.file_size / 1024).toFixed(1)} KB</td>
                  <td>{doc.total_chunks}</td>
                  <td>
                    {doc.indexed_at
                      ? new Date(doc.indexed_at).toLocaleString()
                      : "—"}
                  </td>
                  <td>
                    <div className="row-actions">
                      <Button
                        variant="ghost"
                        aria-label={`Download ${doc.original_filename}`}
                        onClick={() =>
                          void download(doc).catch((e) =>
                            toast.error(e.message),
                          )
                        }
                      >
                        <Download size={16} />
                      </Button>
                      {doc.status === "failed" && (
                        <Button
                          variant="ghost"
                          aria-label={`Retry ${doc.original_filename}`}
                          onClick={() => void retry(doc)}
                        >
                          <RotateCcw size={16} />
                        </Button>
                      )}
                      <Button
                        variant="ghost"
                        aria-label={`Delete ${doc.original_filename}`}
                        disabled={doc.status === "deleting"}
                        onClick={() => setRemove(doc)}
                      >
                        <Trash2 size={16} />
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </Table>
        ) : (
          <Empty
            title={
              search || status
                ? "No matching documents"
                : "Build your knowledge library"
            }
          >
            Upload a document to start asking questions.
          </Empty>
        )}
        <div className="pagination">
          <span>
            Page {page} of {query.data?.meta?.last_page || 1}
          </span>
          <Button
            variant="outline"
            disabled={page === 1}
            aria-label="Previous page"
            onClick={() => setPage(page - 1)}
          >
            <ChevronLeft size={16} />
          </Button>
          <Button
            variant="outline"
            disabled={page >= (query.data?.meta?.last_page || 1)}
            aria-label="Next page"
            onClick={() => setPage(page + 1)}
          >
            <ChevronRight size={16} />
          </Button>
        </div>
      </Card>
      <Dialog
        open={!!detail}
        onOpenChange={(o) => {
          if (!o) setDetail(null);
        }}
      >
        {currentDetail && (
          <DialogContent title={currentDetail.original_filename} sheet>
            <dl className="details">
              {Object.entries({
                Status: currentDetail.status,
                "File type": currentDetail.mime_type,
                "File size": `${currentDetail.file_size} bytes`,
                Chunks: currentDetail.total_chunks,
                "Document ID": currentDetail.id,
                "Uploaded at": currentDetail.created_at,
                "Indexed at": currentDetail.indexed_at || "Not indexed",
                "Indexing execution time":
                  currentDetail.indexing_ms == null
                    ? "Unavailable for historical documents"
                    : `${currentDetail.indexing_ms.toFixed(1)} ms (Python request, excluding queue wait)`,
              }).map(([key, value]) => (
                <div key={key}>
                  <dt>{key}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
            </dl>
            {currentDetail.indexing_error && (
              <ErrorState error={new Error(currentDetail.indexing_error)} />
            )}
            <Button
              variant="outline"
              onClick={() =>
                void download(currentDetail).catch((e) =>
                  toast.error(e.message),
                )
              }
            >
              <Download size={16} />
              Download original
            </Button>
          </DialogContent>
        )}
      </Dialog>
      <Dialog
        open={!!remove}
        onOpenChange={(o) => {
          if (!o && !busy) setRemove(null);
        }}
      >
        <DialogContent
          title="Delete document?"
          description="This removes the original file and its indexed chunks. Saved conversation citations remain."
        >
          <p className="my-6">{remove?.original_filename}</p>
          <div className="row-actions">
            <DialogClose asChild>
              <Button variant="outline" disabled={busy}>
                Cancel
              </Button>
            </DialogClose>
            <Button
              variant="destructive"
              disabled={busy}
              onClick={() => void deleteDoc()}
            >
              {busy ? "Deleting…" : "Confirm deletion"}
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}
