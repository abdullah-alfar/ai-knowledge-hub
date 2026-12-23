<?php

namespace App\Http\Resources;

use App\Models\AgentRun;
use App\Models\AgentStep;
use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

/** Tool calls and results only: no document UUIDs, no rejected model drafts, no claimed reasoning. */
class AgentRunResource extends JsonResource
{
    public function toArray(Request $request): array
    {
        $active = in_array($this->status, AgentRun::ACTIVE, true);

        return ['id' => $this->id, 'question' => $this->question, 'status' => $this->status,
            'active' => $active, 'complete' => $this->status === 'completed',
            'stopped_early' => ! $active && $this->status !== 'completed',
            'answer' => $this->answer, 'answer_source' => $this->answer_source, 'error' => $this->error,
            'step_count' => $this->step_count, 'model' => $this->model, 'prompt_version' => $this->prompt_version,
            'contract_version' => $this->contract_version, 'latency_ms' => $this->latency_ms,
            'limits' => ['max_steps' => config('agent.max_steps'), 'max_seconds' => config('agent.max_seconds')],
            'created_at' => $this->created_at, 'started_at' => $this->started_at, 'finished_at' => $this->finished_at,
            'steps' => $this->whenLoaded('steps', fn () => $this->steps->map(fn (AgentStep $s) => [
                'number' => $s->number, 'type' => $s->type, 'status' => $s->status, 'tool' => $s->tool,
                'arguments' => $s->arguments, 'result' => $s->result, 'truncated' => $s->truncated,
                'error' => $s->error, 'latency_ms' => $s->latency_ms, 'created_at' => $s->created_at,
            ])),
        ];
    }
}
