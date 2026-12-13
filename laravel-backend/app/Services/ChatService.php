<?php

namespace App\Services;

use App\Enums\DocumentStatus;
use App\Exceptions\AiServiceException;
use App\Models\Conversation;
use App\Models\Document;
use App\Models\Message;
use Illuminate\Support\Facades\DB;

class ChatService
{
    public function __construct(private AiServiceClient $client) {}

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
        unset($input['selected_document_ids']);
        $question = $conversation->messages()->create(['role' => 'user', 'content' => $input['question'], 'status' => 'completed']);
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

            return DB::transaction(function () use ($conversation, $result, $ids, $question) {
                $this->checkOwnership($result['sources'], $ids, $conversation->user_id);
                $this->checkNestedOwnership($result, $ids, $conversation->user_id);
                $ok = in_array($result['status'], ['answered', 'insufficient_context']);
                $message = $conversation->messages()->create([
                    'role' => 'assistant', 'status' => $ok ? $result['status'] : 'failed',
                    'content' => $ok ? $result['answer'] : 'The AI service could not produce a validated answer. Please retry.',
                    'model' => $result['generation_model'] ?? null,
                    'prompt_version' => $result['prompt_version'], 'metrics' => $result['metrics'],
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

            return $conversation->messages()->create(['role' => 'assistant', 'content' => $e->getMessage(), 'status' => 'failed'])->load('sources');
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
