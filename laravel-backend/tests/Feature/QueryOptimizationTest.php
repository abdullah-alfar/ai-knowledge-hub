<?php

namespace Tests\Feature;

use App\Models\Document;
use App\Models\User;
use Illuminate\Foundation\Testing\DatabaseMigrations;
use Illuminate\Http\Client\Factory;
use Illuminate\Support\Facades\Http;
use Tests\TestCase;

class QueryOptimizationTest extends TestCase
{
    use DatabaseMigrations;

    protected function beforeRefreshingDatabase(): void
    {
        if (config('database.connections.mysql.database') !== 'ai_knowledge_hub_test') {
            throw new \RuntimeException('Tests may only migrate ai_knowledge_hub_test.');
        }
    }

    public function test_options_forward_empty_results_and_nested_ownership(): void
    {
        config(['ai.api_key' => 'test-key', 'ai.url' => 'http://ai.test']);
        $user = User::factory()->create();
        $doc = Document::factory()->create(['user_id' => $user->id, 'status' => 'indexed']);
        $other = Document::factory()->create(['status' => 'indexed']);
        $conv = $user->conversations()->create(['title' => 'Optimization']);
        $path = '/api/conversations/'.$conv->id.'/preview';
        $this->actingAs($user, 'sanctum');
        $input = ['question' => 'Policy?', 'query_rewriting_enabled' => true, 'multi_query_enabled' => true, 'query_count' => 3, 'context_compression_enabled' => true, 'compression_min_similarity' => 0.35, 'compression_target_ratio' => 0.6, 'compression_min_sentences' => 2];
        Http::preventStrayRequests();
        foreach ([['query_count' => 6], ['query_rewriting_enabled' => 'yes'], ['compression_target_ratio' => 0], ['compression_min_similarity' => 2], ['compression_min_sentences' => 0]] as $invalid) {
            $this->postJson($path, array_replace($input, $invalid))->assertUnprocessable();
        }
        Http::assertNothingSent();
        $response = ['question' => 'Policy?', 'sources' => [], 'retrieved_chunks' => [], 'messages' => [['role' => 'system', 'content' => 'Test']], 'metrics' => ['execution_ms' => 1.2], 'token_budget' => ['estimated' => true], 'query_optimization' => ['status' => 'completed', 'effective_queries' => ['Policy?']], 'per_query_retrieval' => [['query' => 'Policy?', 'results' => []]], 'compression' => ['chunks' => []]];
        Http::fake(['ai.test/rag/preview' => Http::response($response)]);
        $this->postJson($path, $input)->assertOk()->assertJsonPath('per_query_retrieval.0.results', []);
        Http::assertSent(fn ($r) => $r['query_rewriting_enabled'] === true && $r['query_count'] === 3 && $r['compression_target_ratio'] === 0.6 && $r['document_ids'] === [$doc->id]);
        foreach (['per_query', 'compression', 'metrics'] as $location) {
            $malicious = $response;
            if ($location === 'per_query') {
                $malicious['per_query_retrieval'][0]['results'] = [['payload' => ['document_id' => $other->id]]];
            } elseif ($location === 'compression') {
                $malicious['compression']['chunks'] = [['document_id' => $other->id, 'original_text' => 'secret', 'compressed_text' => 'secret']];
            } else {
                $malicious['metrics']['inspection']['nested']['document_id'] = $other->id;
            }
            Http::swap(new Factory);
            Http::fake(['ai.test/rag/preview' => Http::response($malicious)]);
            $this->postJson($path, $input)->assertStatus(502);
        }
        $this->assertSame(0, $conv->messages()->count());
    }

    public function test_optimization_metrics_and_original_source_snapshots_are_persisted(): void
    {
        config(['ai.api_key' => 'test-key', 'ai.url' => 'http://ai.test']);
        $user = User::factory()->create();
        $doc = Document::factory()->create(['user_id' => $user->id, 'status' => 'indexed']);
        $conv = $user->conversations()->create(['title' => 'Snapshots']);
        $metrics = ['optimization' => ['status' => 'completed', 'llm_calls' => 1], 'compression' => ['status' => 'completed', 'estimated_token_savings' => 12], 'inspection' => ['original_context' => 'Original wording', 'context' => 'Selected wording']];
        Http::fake(['ai.test/rag/ask' => Http::response(['question' => 'Policy?', 'status' => 'answered', 'answer' => 'Policy. [1]', 'cited_source_ids' => [1], 'prompt_version' => 'test', 'metrics' => $metrics, 'sources' => [['source_id' => 1, 'document_id' => $doc->id, 'chunk_id' => 'chunk-a', 'filename' => 'policy.txt', 'similarity' => 0.9, 'text' => 'Original source wording.']]])]);
        $this->actingAs($user, 'sanctum')->postJson('/api/conversations/'.$conv->id.'/ask', ['question' => 'Policy?', 'context_compression_enabled' => true])->assertOk()->assertJsonPath('data.query_optimization.llm_calls', 1)->assertJsonPath('data.inspection.original_context', 'Original wording');
        $message = $conv->messages()->where('role', 'assistant')->firstOrFail();
        $this->assertSame($metrics, $message->metrics);
        $this->assertSame('Original source wording.', $message->sources()->firstOrFail()->source_text);
    }
}
