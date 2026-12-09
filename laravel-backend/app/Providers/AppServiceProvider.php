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
    }
}
