<?php

namespace Tests\Feature;

use App\Models\Document;
use App\Models\User;
use Illuminate\Foundation\Testing\DatabaseMigrations;
use Illuminate\Http\Client\Factory;
use Illuminate\Support\Facades\Http;
use Tests\TestCase;

class AdvancedRetrievalTest extends TestCase
{
    use DatabaseMigrations;

    protected function beforeRefreshingDatabase(): void
    {
        if (config('database.connections.mysql.database') !== 'ai_knowledge_hub_test') {
            throw new \RuntimeException('Tests may only migrate ai_knowledge_hub_test.');
        }
    }

    public function test_parameters_are_validated_forwarded_and_stage_ownership_is_checked(): void
    {
        config(['ai.api_key' => 'test-key', 'ai.url' => 'http://ai.test']);
        Http::preventStrayRequests();
        $user = User::factory()->create();
        $doc = Document::factory()->create(['user_id' => $user->id, 'status' => 'indexed']);
        $other = Document::factory()->create(['status' => 'indexed']);
        $conv = $user->conversations()->create(['title' => 'Advanced']);
        $path = '/api/conversations/'.$conv->id.'/preview';
        $this->postJson($path, ['question' => 'Policy?'])->assertUnauthorized();
        $this->actingAs($user, 'sanctum');
        $input = ['question' => 'Policy?', 'retrieval_strategy' => 'hybrid', 'candidate_top_k' => 20, 'final_top_k' => 5, 'min_similarity' => -1, 'bm25_k1' => 1.5, 'bm25_b' => 0.75, 'rrf_k' => 60, 'reranking_enabled' => true];
        foreach ([['retrieval_strategy' => 'unknown'], ['bm25_b' => 2], ['bm25_k1' => 0], ['rrf_k' => 0], ['candidate_top_k' => 1], ['reranking_enabled' => 'yes']] as $invalid) {
            $this->postJson($path, array_replace($input, $invalid))->assertUnprocessable();
        }
        Http::assertNothingSent();
        $response = ['question' => 'Policy?', 'sources' => [], 'retrieved_chunks' => [], 'messages' => [['role' => 'system', 'content' => 'Test']], 'metrics' => ['retrieval_strategy' => 'hybrid'], 'token_budget' => ['estimated' => true], 'retrieval_stages' => ['bm25' => [['payload' => ['document_id' => $doc->id]]]]];
        Http::fake(['ai.test/rag/preview' => Http::response($response)]);
        $this->postJson($path, [...$input, 'unvalidated' => 'discard'])->assertOk()->assertJsonPath('retrieval_stages.bm25.0.payload.document_id', $doc->id);
        Http::assertSent(fn ($r) => $r['document_ids'] === [$doc->id] && $r['retrieval_strategy'] === 'hybrid' && $r['reranking_enabled'] === true && $r['rrf_k'] === 60 && ! $r->offsetExists('unvalidated'));
        $response['retrieval_stages']['bm25'][0]['payload']['document_id'] = $other->id;
        Http::swap(new Factory);
        Http::fake(['ai.test/rag/preview' => Http::response($response)]);
        $this->postJson($path, $input)->assertStatus(502);
        $this->assertSame(0, $conv->messages()->count());
    }

    public function test_bm25_sources_and_strategy_metrics_are_persisted_without_invented_cosine(): void
    {
        config(['ai.api_key' => 'test-key', 'ai.url' => 'http://ai.test']);
        $user = User::factory()->create();
        $doc = Document::factory()->create(['user_id' => $user->id, 'status' => 'indexed']);
        $conv = $user->conversations()->create(['title' => 'BM25']);
        Http::fake(['ai.test/rag/ask' => Http::response(['question' => 'Policy?', 'status' => 'answered', 'answer' => 'Policy text. [1]', 'cited_source_ids' => [1], 'prompt_version' => 'test', 'metrics' => ['retrieval_strategy' => 'bm25', 'embedding_ms' => null, 'bm25_ms' => 1.23], 'sources' => [['source_id' => 1, 'document_id' => $doc->id, 'chunk_id' => 'chunk-a', 'filename' => 'policy.txt', 'similarity' => null, 'text' => 'Policy text.']]])]);
        $this->actingAs($user, 'sanctum')->postJson('/api/conversations/'.$conv->id.'/ask', ['question' => 'Policy?', 'retrieval_strategy' => 'bm25'])->assertOk()->assertJsonPath('data.status', 'answered')->assertJsonPath('data.metrics.retrieval_strategy', 'bm25')->assertJsonPath('data.sources.0.similarity', null);
        $message = $conv->messages()->where('role', 'assistant')->firstOrFail();
        $this->assertNull($message->sources()->firstOrFail()->similarity);
        $this->assertSame('bm25', $message->metrics['retrieval_strategy']);
    }
}
