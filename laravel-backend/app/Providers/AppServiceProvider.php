<?php

namespace App\Providers;

use Illuminate\Support\ServiceProvider;

class AppServiceProvider extends ServiceProvider
{
    /**
     * Register any application services.
     */
    public function register(): void
    {
        //
    }

    /**
     * Bootstrap any application services.
     */
    public function boot(): void
    {
        $http = config('ai.index_timeout');
        $job = config('ai.job_timeout');
        $retry = config('queue.connections.database.retry_after');
        if ($http <= 0 || config('ai.timeout') <= 0 || $job <= $http || $retry <= $job
            || config('ai.attempts') < 1 || config('ai.max_upload_kb') < 1
            || ! config('ai.backoff') || min(config('ai.backoff')) < 0) {
            throw new \RuntimeException('AI timeouts must satisfy index HTTP < job < database retry_after, with positive limits and nonnegative backoff.');
        }
        // An agent job must stop (its own deadline, then its timeout) before the queue could redeliver it.
        $agentRetry = config('queue.connections.'.config('queue.default').'.retry_after', $retry);
        if (config('agent.max_seconds') <= 0 || config('agent.job_timeout') <= config('agent.max_seconds') + 10
            || ($agentRetry !== null && $agentRetry <= config('agent.job_timeout'))) {
            throw new \RuntimeException('Agent limits must satisfy max_seconds + 10 < job_timeout < queue retry_after.');
        }
    }
}
