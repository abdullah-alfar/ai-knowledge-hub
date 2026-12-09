<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class DocumentResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return ['id' => $this->id, 'original_filename' => $this->original_filename, 'mime_type' => $this->mime_type,
            'file_size' => $this->file_size, 'content_hash' => $this->content_hash, 'status' => $this->status->value,
            'total_chunks' => $this->total_chunks, 'indexing_ms' => $this->indexing_ms, 'indexing_error' => $this->indexing_error, 'indexed_at' => $this->indexed_at,
            'created_at' => $this->created_at, 'updated_at' => $this->updated_at];
    }
}
