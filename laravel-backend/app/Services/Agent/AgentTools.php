<?php

namespace App\Services\Agent;

use App\Enums\DocumentStatus;
use App\Exceptions\AiServiceException;
use App\Models\AgentRun;
use App\Models\Document;
use App\Services\AiServiceClient;
use App\Services\Tools\DocumentTools;

/**
 * Laravel's own allowlist for the Agent page (contracts/agent_tools.json).
 *
 * A proposed call is re-validated here and executed for the run's owner only. The model
 * never sees document UUIDs: it gets run-scoped references (D1, D2…) that are valid only
 * after a tool result in the same run returned them.
 */
class AgentTools
{
    public const VERSION = 'agent-tools@1.0.0';

    public const REF_PATTERN = '^D[1-9][0-9]{0,2}$';

    public const QUERY_MAX = 500;

    /** Tool name => [argument => required]. Order matches contracts/agent_tools.json. */
    public const ALLOWLIST = [
        'count_documents' => ['status' => false],
        'list_documents' => ['status' => false, 'limit' => false],
        'get_document_details' => ['document_ref' => true],
        'search_documents' => ['query' => true, 'document_ref' => false],
    ];

    public function __construct(private AiServiceClient $client) {}

    /** The contract as implemented here; a test asserts it equals contracts/agent_tools.json. */
    public static function contract(): array
    {
        $tools = [];
        foreach (self::ALLOWLIST as $name => $arguments) {
            $spec = [];
            foreach ($arguments as $argument => $required) {
                $spec[$argument] = match ($argument) {
                    'status' => ['type' => 'string', 'enum_ref' => 'statuses', 'required' => $required],
                    'limit' => ['type' => 'integer', 'minimum' => DocumentTools::LIMIT_MIN, 'maximum' => DocumentTools::LIMIT_MAX,
                        'default' => DocumentTools::LIMIT_DEFAULT, 'required' => $required],
                    'document_ref' => ['type' => 'string', 'pattern_ref' => 'document_ref_pattern', 'required' => $required],
                    'query' => ['type' => 'string', 'min_length' => 1, 'max_length' => self::QUERY_MAX, 'required' => $required],
                };
            }
            $tools[$name] = ['arguments' => $spec];
        }

        return [
            'version' => self::VERSION,
            'statuses' => DocumentTools::statuses(),
            'document_ref_pattern' => self::REF_PATTERN,
            'limits' => ['max_steps' => config('agent.max_steps'), 'max_seconds' => config('agent.max_seconds'),
                'max_observation_chars' => config('agent.max_observation_chars')],
            'tools' => $tools,
        ];
    }

    /**
     * @param  array<string, string>  $refs  run-scoped reference => document UUID
     * @return array{0: ?array, 1: ?string, 2: array} [normalized arguments, error code, invalid fields]
     */
    public function validate(mixed $name, mixed $arguments, array $refs): array
    {
        if (! is_string($name) || ! array_key_exists($name, self::ALLOWLIST)) {
            return [null, 'unknown_tool', []];
        }
        $arguments ??= [];
        if (! is_array($arguments) || ($arguments !== [] && array_is_list($arguments))) {
            return [null, 'invalid_arguments', ['arguments']];
        }
        $allowed = self::ALLOWLIST[$name];
        $invalid = array_values(array_diff(array_keys($arguments), array_keys($allowed)));
        foreach ($allowed as $argument => $required) {
            $value = $arguments[$argument] ?? null;
            if ($value === null) {
                if ($required) {
                    $invalid[] = $argument;
                }

                continue;
            }
            $ok = match ($argument) {
                'status' => is_string($value) && in_array($value, DocumentTools::statuses(), true),
                // Strict integer, like Python's strict model: no "5", 5.0 or booleans.
                'limit' => is_int($value) && $value >= DocumentTools::LIMIT_MIN && $value <= DocumentTools::LIMIT_MAX,
                'document_ref' => is_string($value) && preg_match('/'.self::REF_PATTERN.'/', $value) === 1,
                'query' => is_string($value) && trim($value) !== '' && mb_strlen($value) <= self::QUERY_MAX,
            };
            if (! $ok) {
                $invalid[] = $argument;
            }
        }
        if ($invalid) {
            return [null, 'invalid_arguments', array_slice(array_map(fn ($f) => substr((string) $f, 0, 40), $invalid), 0, 5)];
        }
        $ref = $arguments['document_ref'] ?? null;
        if ($ref !== null && ! array_key_exists($ref, $refs)) {
            return [null, 'unknown_document_ref', ['document_ref']];
        }
        $normalized = match ($name) {
            'count_documents' => ['status' => $arguments['status'] ?? null],
            'list_documents' => ['status' => $arguments['status'] ?? null, 'limit' => $arguments['limit'] ?? DocumentTools::LIMIT_DEFAULT],
            'get_document_details' => ['document_ref' => $ref],
            'search_documents' => ['query' => trim($arguments['query']), 'document_ref' => $ref],
        };

        return [$normalized, null, []];
    }

    /** Returns the existing reference for a document, or assigns the next one. */
    private function ref(array &$refs, string $documentId): string
    {
        $existing = array_search($documentId, $refs, true);
        if ($existing !== false) {
            return $existing;
        }
        $ref = 'D'.(count($refs) + 1);
        $refs[$ref] = $documentId;

        return $ref;
    }

    public static function failureReason(?string $error): ?string
    {
        if ($error === null) {
            return null;
        }
        $clean = trim(preg_replace('/\s+/u', ' ', preg_replace('/[\x00-\x1F\x7F]/u', ' ', $error)));

        return $clean === '' ? null : mb_substr($clean, 0, 300);
    }

    /**
     * Executes a validated call for the run's owner. Returns only fields the answer needs:
     * never UUIDs, storage paths, hashes or internal errors.
     *
     * @throws AgentToolError
     */
    public function execute(string $name, array $arguments, AgentRun $run, array &$refs, float $timeout): array
    {
        $owned = Document::query()->where('user_id', $run->user_id);
        $document = null;
        if (($arguments['document_ref'] ?? null) !== null) {
            $document = (clone $owned)->whereKey($refs[$arguments['document_ref']])->first();
            if (! $document) {
                throw new AgentToolError('document_not_found');
            }
        }

        return match ($name) {
            'count_documents' => [
                'count' => $owned->when($arguments['status'], fn ($q, $s) => $q->where('status', $s))->count(),
                'status' => $arguments['status'],
            ],
            'list_documents' => [
                'documents' => $owned->when($arguments['status'], fn ($q, $s) => $q->where('status', $s))
                    ->orderByDesc('created_at')->orderByDesc('id')->limit($arguments['limit'])
                    ->get(['id', 'original_filename', 'status', 'created_at'])
                    ->map(function (Document $d) use (&$refs) {
                        return ['ref' => $this->ref($refs, $d->id), 'filename' => $d->original_filename,
                            'status' => $d->status->value, 'uploaded_at' => $d->created_at->toIso8601ZuluString()];
                    })->all(),
                'status' => $arguments['status'], 'limit' => $arguments['limit'],
            ],
            'get_document_details' => [
                'ref' => $arguments['document_ref'], 'filename' => $document->original_filename,
                'status' => $document->status->value, 'uploaded_at' => $document->created_at->toIso8601ZuluString(),
                'chunk_count' => $document->total_chunks,
                'failure_reason' => in_array($document->status, [DocumentStatus::Failed, DocumentStatus::DeleteFailed], true)
                    ? self::failureReason($document->indexing_error) : null,
            ],
            'search_documents' => $this->search($arguments, $owned, $document, $refs, $timeout),
        };
    }

    private function search(array $arguments, $owned, ?Document $document, array &$refs, float $timeout): array
    {
        if ($document && $document->status !== DocumentStatus::Indexed) {
            throw new AgentToolError('document_not_indexed');
        }
        $ids = $document ? [$document->id] : (clone $owned)->where('status', DocumentStatus::Indexed)->limit(1001)->pluck('id')->all();
        $base = ['query' => $arguments['query'], 'document_ref' => $arguments['document_ref']];
        if (! $ids) {
            return [...$base, 'status' => 'insufficient_context', 'answer' => 'No indexed documents are available to search.', 'sources' => []];
        }
        if (count($ids) > 1000) {
            throw new AgentToolError('too_many_documents');
        }
        try {
            // The existing authorized RAG flow: only this user's indexed documents are searchable.
            $result = $this->client->ask(['question' => $arguments['query'], 'document_ids' => $ids], $timeout);
        } catch (AiServiceException) {
            throw new AgentToolError('search_unavailable');
        }
        if (! in_array($result['status'], ['answered', 'insufficient_context'], true)) {
            throw new AgentToolError('search_failed');
        }
        $sources = [];
        foreach ($result['sources'] as $source) {
            if (! in_array($source['document_id'], $ids, true)) {
                throw new AgentToolError('search_failed');
            }
            $sources[] = ['source_id' => $source['source_id'], 'ref' => $this->ref($refs, $source['document_id']),
                'filename' => $source['filename'], 'excerpt' => mb_substr(trim($source['text']), 0, 400)];
        }

        return [...$base, 'status' => $result['status'], 'answer' => $result['answer'], 'sources' => $sources];
    }

    public static function encode(mixed $value): string
    {
        return json_encode($value, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES | JSON_THROW_ON_ERROR);
    }

    /**
     * What the model sees: the result, shrunk to max_observation_chars when needed.
     *
     * @return array{0: array, 1: bool} [observation, truncated]
     */
    public static function observation(array $result): array
    {
        $max = config('agent.max_observation_chars');
        $fits = fn (array $value) => mb_strlen(self::encode($value)) <= $max;
        if ($fits($result)) {
            return [$result, false];
        }
        $shrunk = [...$result, 'truncated' => true];
        // Shorten free text first, then drop trailing items; filenames are never cut.
        foreach ([200, 80] as $length) {
            foreach ($shrunk['sources'] ?? [] as $i => $source) {
                $shrunk['sources'][$i]['excerpt'] = mb_substr($source['excerpt'], 0, $length);
            }
            if ($fits($shrunk)) {
                return [$shrunk, true];
            }
        }
        foreach (['sources', 'documents'] as $list) {
            while (! empty($shrunk[$list]) && ! $fits($shrunk)) {
                array_pop($shrunk[$list]);
                $shrunk['omitted_'.$list] = ($shrunk['omitted_'.$list] ?? 0) + 1;
            }
        }
        foreach (['answer', 'failure_reason'] as $field) {
            if (isset($shrunk[$field]) && ! $fits($shrunk)) {
                $over = mb_strlen(self::encode($shrunk)) - $max;
                $shrunk[$field] = mb_substr($shrunk[$field], 0, max(0, mb_strlen($shrunk[$field]) - $over - 20)).'…';
            }
        }

        return $fits($shrunk) ? [$shrunk, true] : [['truncated' => true, 'note' => 'The result was too large to show.'], true];
    }
}
