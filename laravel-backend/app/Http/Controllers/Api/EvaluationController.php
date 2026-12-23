<?php

namespace App\Http\Controllers\Api;

use App\Exceptions\AiServiceException;
use App\Http\Controllers\Controller;
use App\Services\AiServiceClient;

/**
 * Read-only proxy for offline benchmark runs. Runs are produced by the Python CLI and
 * are not stored in MariaDB; they contain only the fictional evaluation corpus.
 */
class EvaluationController extends Controller
{
    public function index(AiServiceClient $client)
    {
        try {
            return response()->json($client->evaluationRuns());
        } catch (AiServiceException $e) {
            return response()->json(['message' => $e->getMessage()], 503);
        }
    }

    public function show(string $runId, AiServiceClient $client)
    {
        if (! preg_match(AiServiceClient::RUN_ID, $runId)) {
            return response()->json(['message' => 'Invalid run ID.'], 404);
        }
        try {
            $run = $client->evaluationRun($runId);
        } catch (AiServiceException $e) {
            return response()->json(['message' => $e->getMessage()], 503);
        }

        return $run === null
            ? response()->json(['message' => 'Run not found.'], 404)
            : response()->json($run);
    }
}
