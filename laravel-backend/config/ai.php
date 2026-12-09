<?php

return [
    'url' => env('AI_SERVICE_URL', 'http://127.0.0.1:8001'),
    'api_key' => env('AI_SERVICE_API_KEY'),
    'timeout' => (int) env('AI_SERVICE_TIMEOUT', 240),
    'index_timeout' => (int) env('AI_SERVICE_INDEX_TIMEOUT', 600),
    'job_timeout' => (int) env('AI_JOB_TIMEOUT', 900),
    'attempts' => (int) env('AI_JOB_ATTEMPTS', 3),
    'backoff' => array_map('intval', explode(',', env('AI_JOB_BACKOFF', '10,30,60'))),
    'max_upload_kb' => (int) env('DOCUMENT_MAX_UPLOAD_KB', 9765),
];
