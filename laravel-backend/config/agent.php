<?php

// Phase 4.9 agent limits. max_steps / max_seconds / max_observation_chars must equal
// contracts/agent_tools.json (asserted by tests). The job must time out after the run's own
// deadline and before the queue's retry_after, so a run is never executed twice.
return [
    'max_steps' => 5,
    'max_seconds' => 120,
    'max_observation_chars' => 3000,
    'job_timeout' => (int) env('AGENT_JOB_TIMEOUT', 180),
    'queue' => env('AGENT_QUEUE', 'default'),
    // An active run older than this is treated as abandoned (worker killed) and released.
    'stale_after' => (int) env('AGENT_STALE_AFTER', 900),
];
