<?php

namespace App\Jobs;

use App\Enums\DocumentStatus;
use App\Exceptions\AiServiceException;
use App\Models\Document;
use App\Services\AiServiceClient;
use Throwable;

class IndexDocumentJob extends DocumentJob
{
    public function handle(AiServiceClient $client): void
    {
        $this->locked(function () use ($client) {
            $document = Document::find($this->documentId);
            if (! $document || ! in_array($document->status, [DocumentStatus::Pending, DocumentStatus::Processing])) {
                return;
            }
            $document->update(['status' => DocumentStatus::Processing, 'indexing_error' => null]);
            try {
                $started = hrtime(true);
                $result = $client->index($document);
                $indexingMs = (hrtime(true) - $started) / 1_000_000;
                // A deletion request made during HTTP must remain a deletion request.
                Document::whereKey($document->id)->where('status', DocumentStatus::Processing->value)->update([
                    'status' => DocumentStatus::Indexed->value, 'total_chunks' => $result['total_chunks'],
                    'indexed_at' => now(), 'indexing_error' => null, 'indexing_ms' => $indexingMs,
                ]);
            } catch (Throwable $e) {
                Document::whereKey($document->id)->where('status', DocumentStatus::Processing->value)
                    ->update(['indexing_error' => $this->safeFailure($e)]);
                throw new AiServiceException($this->safeFailure($e));
            }
        });
    }

    public function failed(?Throwable $error): void
    {
        Document::whereKey($this->documentId)->whereIn('status', ['pending', 'processing'])->update([
            'status' => DocumentStatus::Failed->value,
            'indexing_error' => $error ? $this->safeFailure($error) : 'Indexing worker stopped. Retry indexing.',
        ]);
    }
}
