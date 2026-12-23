<?php

namespace App\Services;

use App\Exceptions\AiServiceException;
use App\Models\Document;
use App\Services\Agent\AgentTools;
use Illuminate\Http\Client\ConnectionException;
use Illuminate\Http\Client\PendingRequest;
use Illuminate\Support\Facades\Http;
use Illuminate\Support\Facades\Storage;
use Illuminate\Support\Facades\Validator;

class AiServiceClient
{
    /** Same strict pattern as the Python service: blocks path traversal before proxying. */
    public const RUN_ID = '/^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{6}$/';

    private function http(bool $index = false, ?float $timeout = null): PendingRequest
    {
        $key = config('ai.api_key');
        if (! is_string($key) || trim($key) === '') {
            throw new AiServiceException('AI service credentials are not configured.');
        }

        return Http::baseUrl(rtrim(config('ai.url'), '/'))->acceptJson()->withToken($key)
            ->connectTimeout(min(5, $timeout ?? 5))->timeout($timeout ?? config($index ? 'ai.index_timeout' : 'ai.timeout'));
    }

    private function call(string $method, string $path, array $data = [], bool $index = false, bool $missingOk = false, ?Document $document = null, ?float $timeout = null): array
    {
        if (($data['filters'] ?? null) === []) {
            unset($data['filters']);
        }
        $stream = null;
        try {
            $http = $this->http($index, $timeout);
            if ($document) {
                $stream = Storage::disk('documents')->readStream($document->storage_path);
                $response = $http->attach('file', $stream, $document->original_filename)->post($path, [
                    'document_id' => $document->id,
                    'metadata' => json_encode(['owner_user_id' => (string) $document->user_id], JSON_THROW_ON_ERROR),
                ]);
            } else {
                $response = $http->send($method, $path, $method === 'GET' ? ['query' => $data] : ['json' => $data]);
            }
        } catch (ConnectionException $e) {
            // Never propagate provider response bodies, URLs, headers or credentials.
            throw new AiServiceException('AI service connection failed or timed out.');
        } finally {
            if (is_resource($stream)) {
                fclose($stream);
            }
        }
        if ($missingOk && $response->status() === 404) {
            return ['already_absent' => true];
        }
        if (! $response->successful()) {
            throw new AiServiceException('AI service returned HTTP '.$response->status().'.');
        }
        $result = $response->json();
        if (! is_array($result) || array_is_list($result)) {
            throw new AiServiceException('AI service returned an invalid response.');
        }

        return $result;
    }

    public function settings(): array
    {
        return $this->call('GET', '/internal/dashboard');
    }

    public function evaluationRuns(): array
    {
        $result = $this->call('GET', '/internal/evaluation/runs');
        $this->validate($result, ['runs' => 'present|array', 'runs.*.run_id' => 'required|string|regex:'.self::RUN_ID]);

        return $result;
    }

    /** Returns null when the AI service has no such run. */
    public function evaluationRun(string $runId): ?array
    {
        if (! preg_match(self::RUN_ID, $runId)) {
            return null;
        }
        $result = $this->call('GET', '/internal/evaluation/runs/'.rawurlencode($runId), missingOk: true);
        if (isset($result['already_absent'])) {
            return null;
        }
        $this->validate($result, ['run_id' => 'required|string', 'results' => 'present|array', 'aggregates' => 'present|array']);
        if ($result['run_id'] !== $runId) {
            throw new AiServiceException('AI service run identifier mismatch.');
        }

        return $result;
    }

    /** Returns the model's proposal only; ChatService re-validates it against its own allowlist. */
    public function selectTool(string $question): array
    {
        $result = $this->call('POST', '/tools/select', ['question' => $question]);
        $this->validate($result, [
            'status' => 'required|in:selected,rejected', 'tool' => 'present|nullable|string|max:64',
            'arguments' => 'present|nullable|array', 'reason' => 'present|nullable|string|max:64',
            'proposed_tool' => 'sometimes|nullable|string|max:64', 'prompt_version' => 'required|string|max:100',
            'model' => 'required|string|max:200', 'metrics' => 'present|array', 'metrics.execution_ms' => 'nullable|numeric|min:0',
        ]);

        return $result;
    }

    public function answerTool(string $question, string $tool, array $result): array
    {
        $answer = $this->call('POST', '/tools/answer', ['question' => $question, 'tool' => $tool, 'result' => $result]);
        $this->validate($answer, [
            'answer' => 'required|string|max:4000', 'answer_source' => 'required|in:llm,template',
            'fallback_reason' => 'present|nullable|string|max:64', 'prompt_version' => 'required|string|max:100',
            'model' => 'present|nullable|string|max:200', 'metrics' => 'present|array', 'metrics.execution_ms' => 'nullable|numeric|min:0',
        ]);

        return $answer;
    }

    public function index(Document $document): array
    {
        $result = $this->call('POST', '/api/v1/chunks/documents', index: true, document: $document);
        $this->validate($result, [
            'document_id' => 'required|string', 'total_chunks' => 'required|integer|min:1',
            'dimensions' => 'required|integer|min:1', 'embedding_model' => 'required|string', 'metrics' => 'required|array',
        ]);
        if ($result['document_id'] !== $document->id) {
            throw new AiServiceException('AI service document identifier mismatch.');
        }

        return $result;
    }

    public function information(string $id): array
    {
        $result = $this->call('GET', '/api/v1/chunks/documents/'.rawurlencode($id));
        $this->validate($result, ['document_id' => 'required|string', 'chunks' => 'present|array']);
        if ($result['document_id'] !== $id) {
            throw new AiServiceException('AI service document identifier mismatch.');
        }

        return $result;
    }

    public function delete(string $id): array
    {
        $result = $this->call('DELETE', '/api/v1/chunks/documents/'.rawurlencode($id), index: true, missingOk: true);
        if (! isset($result['already_absent']) && ($result['deleted_document'] ?? null) !== $id) {
            throw new AiServiceException('AI service deletion confirmation is invalid.');
        }

        return $result;
    }

    /** One agent decision. The result is a proposal only; AgentRunner re-validates it. */
    public function agentStep(string $question, array $steps, float $timeout): array
    {
        $result = $this->call('POST', '/agent/step', ['question' => $question, 'steps' => $steps,
            'timeout_seconds' => round($timeout, 1)], timeout: $timeout + 2);
        $this->validate($result, [
            'type' => 'required|in:tool_call,final,invalid,failed', 'tool' => 'present|nullable|string|max:64',
            'arguments' => 'present|nullable|array', 'answer' => 'present|nullable|string|max:4000',
            'reason' => 'present|nullable|string|max:64', 'proposed_tool' => 'present|nullable|string|max:64',
            'proposed_arguments' => 'present|nullable|array|max:8', 'invalid_fields' => 'present|array|max:5',
            'invalid_fields.*' => 'string|max:100', 'contract_version' => 'required|string|in:'.AgentTools::VERSION,
            'prompt_version' => 'required|string|max:100', 'model' => 'required|string|max:200',
            'metrics' => 'present|array', 'metrics.execution_ms' => 'nullable|numeric|min:0',
        ]);

        return $result;
    }

    public function ask(array $input, ?float $timeout = null): array
    {
        $result = $this->call('POST', '/rag/ask', $input, timeout: $timeout);
        $this->validate($result, [
            'question' => 'required|string', 'status' => 'required|in:answered,insufficient_context,invalid_generated_output,generation_failed',
            'answer' => 'present|nullable|string', 'sources' => 'present|array|max:64',
            'cited_source_ids' => 'present|array|max:64', 'cited_source_ids.*' => 'integer|min:1|distinct',
            'prompt_version' => 'required|string|max:255', 'generation_model' => 'nullable|string|max:255',
            'metrics' => 'required|array',
        ]);
        $this->validateSources($result['sources']);
        $this->validateOptimization($result);
        if (isset($result['retrieval_stages'])) {
            $this->validate($result, [
                'retrieval_stages' => 'array:semantic,bm25,rrf,candidates,reranked,final',
                'retrieval_stages.*' => 'array|max:128',
                'retrieval_stages.*.*.payload.document_id' => 'required|uuid',
            ]);
        }
        if ($result['question'] !== $input['question']) {
            throw new AiServiceException('AI service question mismatch.');
        }
        if (in_array($result['status'], ['answered', 'insufficient_context']) && (! is_string($result['answer']) || ! trim($result['answer']))) {
            throw new AiServiceException('AI service returned an empty answer.');
        }
        $ids = array_column($result['sources'], 'source_id');
        if (count($ids) !== count(array_unique($ids)) || array_diff($result['cited_source_ids'], $ids)) {
            throw new AiServiceException('AI service returned invalid citations.');
        }
        if ($result['status'] === 'answered' && ! $result['cited_source_ids']) {
            throw new AiServiceException('AI service answered without citations.');
        }
        if (in_array($result['status'], ['answered', 'insufficient_context'])) {
            preg_match_all('/\[(\d+)\]/', $result['answer'], $matches);
            $inAnswer = array_values(array_unique(array_map('intval', $matches[1])));
            $cited = $result['cited_source_ids'];
            sort($inAnswer);
            sort($cited);
            if ($inAnswer !== $cited) {
                throw new AiServiceException('AI service citation mapping is invalid.');
            }
        }

        return $result;
    }

    public function preview(array $input): array
    {
        $result = $this->call('POST', '/rag/preview', $input);
        $this->validate($result, ['question' => 'required|string', 'sources' => 'present|array|max:64', 'retrieved_chunks' => 'present|array|max:64', 'messages' => 'required|array', 'metrics' => 'required|array', 'token_budget' => 'required|array']);
        $this->validateSources($result['sources']);
        $this->validateOptimization($result);
        if (isset($result['retrieval_stages'])) {
            $this->validate($result, [
                'retrieval_stages' => 'array:semantic,bm25,rrf,candidates,reranked,final',
                'retrieval_stages.*' => 'array|max:128',
                'retrieval_stages.*.*.payload.document_id' => 'required|uuid',
            ]);
        }
        if ($result['question'] !== $input['question']) {
            throw new AiServiceException('AI service question mismatch.');
        }

        return $result;
    }

    private function validateOptimization(array $result): void
    {
        // Optional fields keep older Python responses compatible.
        $this->validate($result, [
            'query_optimization' => 'sometimes|array',
            'query_optimization.status' => 'required_with:query_optimization|in:disabled,skipped,completed,partial,failed',
            'query_optimization.effective_queries' => 'required_with:query_optimization|array|min:1|max:5',
            'query_optimization.effective_queries.*' => 'string|max:4000',
            'per_query_retrieval' => 'sometimes|array|max:5',
            'per_query_retrieval.*.query' => 'required|string|max:4000',
            'per_query_retrieval.*.results' => 'present|array|max:64',
            'per_query_retrieval.*.results.*.payload.document_id' => 'required|uuid',
            'per_query_retrieval.*.stages' => 'sometimes|array:semantic,bm25,rrf,candidates,reranked,final',
            'per_query_retrieval.*.stages.*' => 'array|max:128',
            'per_query_retrieval.*.stages.*.*.payload.document_id' => 'required|uuid',
            'compression' => 'sometimes|array',
            'compression.chunks' => 'sometimes|array|max:64',
            'compression.chunks.*.document_id' => 'required|uuid',
            'compression.chunks.*.original_text' => 'required|string',
            'compression.chunks.*.compressed_text' => 'required|string',
            'original_context' => 'sometimes|string',
        ]);
    }

    private function validateSources(array $sources): void
    {
        $this->validate(['sources' => $sources], [
            'sources.*.source_id' => 'required|integer|min:1', 'sources.*.document_id' => 'required|uuid',
            'sources.*.chunk_id' => 'required|string|max:255', 'sources.*.filename' => 'required|string|max:255',
            'sources.*.page_number' => 'nullable|integer|min:1', 'sources.*.similarity' => 'present|nullable|numeric|between:-1,1',
            'sources.*.text' => 'required|string',
        ]);
    }

    private function validate(array $data, array $rules): void
    {
        if (Validator::make($data, $rules)->fails()) {
            throw new AiServiceException('AI service response does not match the expected schema.');
        }
    }
}
