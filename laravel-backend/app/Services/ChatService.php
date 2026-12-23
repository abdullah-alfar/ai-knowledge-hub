<?php

namespace App\Services;

use App\Enums\DocumentStatus;
use App\Exceptions\AiServiceException;
use App\Models\Conversation;
use App\Models\Document;
use App\Models\Message;
use App\Services\Tools\DocumentTools;
use Illuminate\Support\Facades\DB;

class ChatService
{
    private const SELECTION_REASONS = ['no_tool_selected', 'multiple_tool_calls', 'unknown_tool', 'invalid_arguments', 'selection_failed'];

    public function __construct(private AiServiceClient $client, private DocumentTools $tools) {}

    private static function ms(int $start): float
    {
        return round((hrtime(true) - $start) / 1e6, 1);
    }

    /**
     * Selects and runs at most one read-only tool for the conversation owner.
     *
     * @return array{0: array, 1: ?string, 2: ?string} [tool record, answer text or null to continue with RAG, model]
     */
    private function route(Conversation $conversation, string $question): array
    {
        $record = ['version' => DocumentTools::VERSION, 'status' => 'rejected', 'tool' => null, 'arguments' => null,
            'proposed_tool' => null, 'rejection_reason' => null, 'result' => null, 'answer_source' => null,
            'fallback_reason' => null, 'fallback_tool' => null, 'selection_model' => null, 'answer_model' => null,
            'prompt_versions' => ['selection' => null, 'answer' => null],
            'latency_ms' => ['selection' => null, 'execution' => null, 'answering' => null]];
        $start = hrtime(true);
        try {
            $selection = $this->client->selectTool($question);
        } catch (AiServiceException) {
            $record['latency_ms']['selection'] = self::ms($start);
            $record['rejection_reason'] = 'selection_unavailable';

            return [$record, null, null];
        }
        $record['latency_ms']['selection'] = self::ms($start);
        $record['selection_model'] = $selection['model'];
        $record['prompt_versions']['selection'] = $selection['prompt_version'];
        $proposed = is_string($selection['proposed_tool'] ?? $selection['tool'] ?? null)
            ? substr(preg_replace('/[^A-Za-z0-9_\-]/', '', $selection['proposed_tool'] ?? $selection['tool']), 0, 64) : null;
        if ($selection['status'] !== 'selected') {
            $record['proposed_tool'] = $proposed ?: null;
            $record['rejection_reason'] = in_array($selection['reason'], self::SELECTION_REASONS, true) ? $selection['reason'] : 'invalid_selection';

            return [$record, null, null];
        }
        // Python's validation is not trusted: re-check name and arguments against Laravel's allowlist.
        [$arguments, $reason] = $this->tools->validate($selection['tool'], $selection['arguments'] ?? []);
        if ($reason !== null) {
            $record['proposed_tool'] = $proposed ?: null;
            $record['rejection_reason'] = $reason;

            return [$record, null, null];
        }
        $record = [...$record, 'status' => 'executed', 'tool' => $selection['tool'], 'arguments' => (object) $arguments];
        if ($selection['tool'] === 'search_documents') {
            $record['answer_source'] = 'rag';

            return [$record, null, null];
        }
        $start = hrtime(true);
        $result = $this->tools->execute($selection['tool'], $arguments, $conversation->user_id);
        $record['latency_ms']['execution'] = self::ms($start);
        $record['result'] = $result;
        $start = hrtime(true);
        try {
            $answer = $this->client->answerTool($question, $selection['tool'], $result);
            $record['answer_model'] = $answer['model'];
            $record['prompt_versions']['answer'] = $answer['prompt_version'];
            $text = $answer['answer'];
            $fallback = $this->tools->verify($text, $selection['tool'], $result);
            $record['answer_source'] = $fallback === null ? $answer['answer_source'] : 'template';
            $record['fallback_reason'] = $fallback ?? $answer['fallback_reason'];
        } catch (AiServiceException) {
            $fallback = 'answer_unavailable';
            $record['answer_source'] = 'template';
            $record['fallback_reason'] = $fallback;
        }
        $record['latency_ms']['answering'] = self::ms($start);
        if ($fallback !== null) {
            $text = $this->tools->template($question, $selection['tool'], $result);
        }

        return [$record, $text, $record['answer_model']];
    }

    private function authorized(Conversation $conversation, array $input): array
    {
        $ids = Document::where('user_id', $conversation->user_id)->where('status', DocumentStatus::Indexed)->pluck('id')->all();
        // Avoid silently truncating ownership constraints at the Python schema boundary.
        abort_if(count($ids) > 1000, 422, 'At most 1000 indexed documents are supported in this phase.');

        if (array_key_exists('selected_document_ids', $input)) {
            abort_if(count(array_diff($input['selected_document_ids'], $ids)) > 0, 422, 'Selected documents must be indexed and belong to you.');

            return $input['selected_document_ids'];
        }

        return $ids;
    }

    private function checkOwnership(array $sources, array $allowed, int $userId): void
    {
        foreach ($sources as $source) {
            if (! in_array($source['document_id'] ?? null, $allowed, true) || ! Document::whereKey($source['document_id'])
                ->where('user_id', $userId)->where('status', DocumentStatus::Indexed)->exists()) {
                throw new AiServiceException('AI service returned a source outside the authorized documents.');
            }
        }
    }

    private function checkNestedOwnership(array $data, array $allowed, int $userId): void
    {
        // Collect once: inspection snapshots repeat the same chunk at several stages.
        $ids = [];
        $collect = function (array $node) use (&$collect, &$ids): void {
            if (array_key_exists('document_id', $node)) {
                if (! is_string($node['document_id'])) {
                    throw new AiServiceException('AI service returned an invalid document identifier.');
                }
                $ids[$node['document_id']] = true;
            }
            foreach ($node as $value) {
                if (is_array($value)) {
                    $collect($value);
                }
            }
        };
        $collect($data);
        $this->checkOwnership(array_map(fn ($id) => ['document_id' => $id], array_keys($ids)), $allowed, $userId);
    }

    public function ask(Conversation $conversation, array $input): Message
    {
        $ids = $this->authorized($conversation, $input);
        $routing = (bool) ($input['tool_routing'] ?? false);
        unset($input['selected_document_ids'], $input['tool_routing']);
        $question = $conversation->messages()->create(['role' => 'user', 'content' => $input['question'], 'status' => 'completed']);
        $tool = null;
        if ($routing) {
            [$tool, $text, $model] = $this->route($conversation, $input['question']);
            if ($text !== null) {
                return DB::transaction(function () use ($conversation, $tool, $text, $model) {
                    $conversation->touch();

                    return $conversation->messages()->create([
                        'role' => 'assistant', 'status' => 'answered', 'content' => $text, 'model' => $model,
                        'prompt_version' => $tool['prompt_versions']['answer'], 'tool_call' => $tool,
                    ])->load('sources');
                });
            }
            if ($tool['status'] === 'rejected') {
                $tool['fallback_tool'] = 'search_documents';
            }
        }
        $ragStart = hrtime(true);
        $withRag = function () use (&$tool, $ragStart) {
            if ($tool !== null) {
                $tool['latency_ms']['execution'] = self::ms($ragStart);
            }

            return $tool;
        };
        try {
            if (! $ids) {
                $result = ['status' => 'insufficient_context', 'answer' => 'You have no indexed documents available to answer this question.',
                    'sources' => [], 'metrics' => null, 'prompt_version' => null];
            } else {
                // Only forward the verified document allowlist; never accept previous messages.
                $result = $this->client->ask([...$input, 'document_ids' => $ids]);
                $this->checkOwnership($result['sources'], $ids, $conversation->user_id);
                $this->checkNestedOwnership($result, $ids, $conversation->user_id);
            }

            $tool = $withRag();

            return DB::transaction(function () use ($conversation, $result, $ids, $question, $tool) {
                $this->checkOwnership($result['sources'], $ids, $conversation->user_id);
                $this->checkNestedOwnership($result, $ids, $conversation->user_id);
                $ok = in_array($result['status'], ['answered', 'insufficient_context']);
                $message = $conversation->messages()->create([
                    'role' => 'assistant', 'status' => $ok ? $result['status'] : 'failed',
                    'content' => $ok ? $result['answer'] : 'The AI service could not produce a validated answer. Please retry.',
                    'model' => $result['generation_model'] ?? null,
                    'prompt_version' => $result['prompt_version'], 'metrics' => $result['metrics'],
                    'tool_call' => $tool,
                ]);
                if ($ok) {
                    foreach ($result['sources'] as $source) {
                        $message->sources()->create([
                            'source_id' => $source['source_id'], 'document_id' => $source['document_id'], 'chunk_id' => $source['chunk_id'],
                            'filename' => $source['filename'], 'page_number' => $source['page_number'] ?? null,
                            'similarity' => $source['similarity'], 'source_text' => $source['text'],
                        ]);
                    }
                }
                $question->update(['status' => $ok ? 'completed' : 'failed']);
                $conversation->touch();

                return $message->load('sources');
            });
        } catch (AiServiceException $e) {
            $question->update(['status' => 'failed']);

            return $conversation->messages()->create(['role' => 'assistant', 'content' => $e->getMessage(), 'status' => 'failed',
                'tool_call' => $withRag()])->load('sources');
        }
    }

    public function preview(Conversation $conversation, array $input): array
    {
        $ids = $this->authorized($conversation, $input);
        unset($input['selected_document_ids']);
        if (! $ids) {
            return ['status' => 'insufficient_context', 'sources' => [], 'messages' => []];
        }
        try {
            $result = $this->client->preview([...$input, 'document_ids' => $ids]);
            $this->checkOwnership($result['sources'], $ids, $conversation->user_id);
            $this->checkOwnership(array_map(fn ($hit) => $hit['payload'] ?? [], $result['retrieved_chunks']), $ids, $conversation->user_id);

            foreach ($result['retrieval_stages'] ?? [] as $hits) {
                $this->checkOwnership(array_map(fn ($hit) => $hit['payload'] ?? [], $hits), $ids, $conversation->user_id);
            }

            $this->checkNestedOwnership($result, $ids, $conversation->user_id);

            return $result;
        } catch (AiServiceException $e) {
            abort(502, $e->getMessage());
        }
    }
}
