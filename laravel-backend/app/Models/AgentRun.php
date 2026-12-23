<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;
use Illuminate\Database\Eloquent\Relations\HasMany;

class AgentRun extends Model
{
    public const ACTIVE = ['queued', 'running'];

    public const OUTCOMES = ['completed', 'max_steps', 'timeout', 'repeated_step', 'ungrounded_answer', 'failed'];

    protected $guarded = ['id'];

    protected $hidden = ['refs', 'active_user_id'];

    protected function casts(): array
    {
        return ['refs' => 'array', 'step_count' => 'integer', 'latency_ms' => 'float',
            'started_at' => 'datetime', 'finished_at' => 'datetime'];
    }

    public function user(): BelongsTo
    {
        return $this->belongsTo(User::class);
    }

    public function steps(): HasMany
    {
        return $this->hasMany(AgentStep::class)->orderBy('number');
    }

    public function isActive(): bool
    {
        return in_array($this->status, self::ACTIVE, true);
    }
}
