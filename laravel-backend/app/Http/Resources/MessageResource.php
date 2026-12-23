<?php

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

class MessageResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        return ['id' => $this->id, 'role' => $this->role->value, 'content' => $this->content, 'status' => $this->status,
            'model' => $this->model, 'prompt_version' => $this->prompt_version, 'metrics' => $this->metrics,
            'query_optimization' => $this->metrics['optimization'] ?? null,
            'compression' => $this->metrics['compression'] ?? null,
            'inspection' => $this->metrics['inspection'] ?? null,
            'tool' => $this->tool_call,
            'sources' => $this->whenLoaded('sources'), 'created_at' => $this->created_at];
    }
}
