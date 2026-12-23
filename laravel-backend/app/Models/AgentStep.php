<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;

class AgentStep extends Model
{
    protected $guarded = ['id'];

    protected function casts(): array
    {
        return ['arguments' => 'array', 'result' => 'array', 'observation' => 'array',
            'truncated' => 'boolean', 'latency_ms' => 'array', 'number' => 'integer'];
    }

    public function run(): BelongsTo
    {
        return $this->belongsTo(AgentRun::class, 'agent_run_id');
    }
}
