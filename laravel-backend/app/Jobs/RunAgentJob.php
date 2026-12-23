<?php

namespace App\Jobs;

use App\Models\AgentRun;
use App\Services\Agent\AgentRunner;
use Illuminate\Contracts\Queue\ShouldQueue;
use Illuminate\Foundation\Queue\Queueable;
use Throwable;

/**
 * One attempt only. The run's own deadline (agent.max_seconds) < job timeout < queue
 * retry_after (checked at boot), and AgentRunner claims the run atomically, so a run is
 * never executed twice even if the queue redelivers the job.
 */
class RunAgentJob implements ShouldQueue
{
    use Queueable;

    public int $tries = 1;

    public int $maxExceptions = 1;

    public int $timeout;

    public bool $failOnTimeout = true;

    public function __construct(public int $runId)
    {
        $this->timeout = config('agent.job_timeout');
        $this->onQueue(config('agent.queue'));
        $this->afterCommit();
    }

    public function handle(AgentRunner $runner): void
    {
        $runner->run($this->runId);
    }

    public function failed(?Throwable $error): void
    {
        $run = AgentRun::find($this->runId);
        if ($run && $run->isActive()) {
            app(AgentRunner::class)->finalize($run, 'failed', error: 'worker_failed');
        }
    }
}
