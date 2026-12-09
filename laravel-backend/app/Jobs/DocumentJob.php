<?php

namespace App\Jobs;

use App\Exceptions\AiServiceException;
use Illuminate\Contracts\Queue\ShouldQueue;
use Illuminate\Foundation\Queue\Queueable;
use Illuminate\Support\Facades\DB;

abstract class DocumentJob implements ShouldQueue
{
    use Queueable;

    public int $tries;

    public int $timeout;

    public bool $failOnTimeout = true;

    public function __construct(public string $documentId)
    {
        $this->tries = config('ai.attempts');
        $this->timeout = config('ai.job_timeout');
        $this->afterCommit();
    }

    public function backoff(): array
    {
        return config('ai.backoff');
    }

    protected function locked(callable $work): void
    {
        // MariaDB connection-scoped lock: survives no transaction across HTTP;
        // automatically released if a timed-out worker process exits.
        $name = 'hub-document:'.$this->documentId;
        if ((int) DB::selectOne('SELECT GET_LOCK(?, 0) AS acquired', [$name])->acquired !== 1) {
            $this->release(10);

            return;
        }
        try {
            $work();
        } finally {
            DB::selectOne('SELECT RELEASE_LOCK(?)', [$name]);
        }
    }

    protected function safeFailure(\Throwable $error): string
    {
        return $error instanceof AiServiceException ? $error->getMessage() : 'Document operation failed. Check private storage and service availability, then retry.';
    }
}
