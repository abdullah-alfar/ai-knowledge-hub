<?php

namespace App\Jobs;

use App\Enums\DocumentStatus;
use App\Exceptions\AiServiceException;
use App\Models\Document;
use App\Services\AiServiceClient;
use Illuminate\Support\Facades\Storage;
use Throwable;

class DeleteDocumentJob extends DocumentJob
{
    public function handle(AiServiceClient $client): void
    {
        $this->locked(function () use ($client) {
            $document = Document::find($this->documentId);
            if (! $document || $document->status !== DocumentStatus::Deleting) {
                return;
            }
            try {
                // A 404 is success on retries after a partial deletion.
                $client->delete($document->id);
                $disk = Storage::disk('documents');
                if ($disk->exists($document->storage_path) && ! $disk->delete($document->storage_path)) {
                    throw new AiServiceException('Original file deletion failed. Retry deletion.');
                }
                // Keep the DB row and file if vector deletion failed; snapshot sources have no document FK.
                $document->delete();
            } catch (Throwable $e) {
                $document->update(['indexing_error' => $this->safeFailure($e)]);
                throw new AiServiceException($this->safeFailure($e));
            }
        });
    }

    public function failed(?Throwable $error): void
    {
        Document::whereKey($this->documentId)->where('status', DocumentStatus::Deleting->value)->update([
            'status' => DocumentStatus::DeleteFailed->value,
            'indexing_error' => $error ? $this->safeFailure($error) : 'Deletion worker stopped. Retry deletion.',
        ]);
    }
}
