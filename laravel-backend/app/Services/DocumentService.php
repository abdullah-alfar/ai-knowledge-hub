<?php

namespace App\Services;

use App\Enums\DocumentStatus;
use App\Jobs\DeleteDocumentJob;
use App\Jobs\IndexDocumentJob;
use App\Models\Document;
use App\Models\User;
use Illuminate\Http\UploadedFile;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Storage;
use Illuminate\Support\Str;
use Throwable;

class DocumentService
{
    public function upload(User $user, UploadedFile $file): Document
    {
        $name = $file->getClientOriginalName();
        $id = (string) Str::uuid();
        $path = $file->storeAs((string) $user->id, $id.'.'.strtolower($file->getClientOriginalExtension()), 'documents');
        try {
            return DB::transaction(function () use ($user, $file, $name, $path, $id) {
                $document = new Document([
                    'user_id' => $user->id, 'original_filename' => $name, 'storage_path' => $path,
                    'mime_type' => $file->getMimeType(), 'file_size' => $file->getSize(),
                    'content_hash' => hash_file('sha256', $file->getRealPath()), 'status' => DocumentStatus::Pending,
                ]);
                $document->id = $id;
                $document->save();
                IndexDocumentJob::dispatch($id)->afterCommit();

                return $document;
            });
        } catch (Throwable $e) {
            // A dispatch-after-commit error can leave a recoverable pending row.
            if (! Document::find($id)) {
                Storage::disk('documents')->delete($path);
            }
            throw $e;
        }
    }

    public function retry(Document $document): Document
    {
        return DB::transaction(function () use ($document) {
            $fresh = Document::lockForUpdate()->findOrFail($document->id);
            abort_unless(in_array($fresh->status, [DocumentStatus::Failed, DocumentStatus::Pending]), 409, 'Only failed or pending documents may be retried.');
            $fresh->update(['status' => DocumentStatus::Pending, 'indexing_error' => null]);
            IndexDocumentJob::dispatch($fresh->id)->afterCommit();

            return $fresh;
        });
    }

    public function delete(Document $document): Document
    {
        return DB::transaction(function () use ($document) {
            $fresh = Document::lockForUpdate()->findOrFail($document->id);
            $fresh->update(['status' => DocumentStatus::Deleting, 'indexing_error' => null]);
            DeleteDocumentJob::dispatch($fresh->id)->afterCommit();

            return $fresh;
        });
    }
}
