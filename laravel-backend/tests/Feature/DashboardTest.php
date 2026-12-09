<?php

namespace Tests\Feature;

use App\Models\Document;
use App\Models\User;
use Illuminate\Foundation\Testing\DatabaseMigrations;
use Illuminate\Support\Facades\Http;
use Tests\TestCase;

class DashboardTest extends TestCase
{
    use DatabaseMigrations;

    protected function beforeRefreshingDatabase(): void
    {
        if (config('database.connections.mysql.database') !== 'ai_knowledge_hub_test') {
            throw new \RuntimeException('Tests may only migrate ai_knowledge_hub_test.');
        }
    }

    protected function setUp(): void
    {
        parent::setUp();
        config(['ai.api_key' => 'test-key', 'ai.url' => 'http://ai.test']);
        Http::preventStrayRequests();
    }

    public function test_statistics_are_owned_and_missing_metrics_remain_null(): void
    {
        $user = User::factory()->create();
        $other = User::factory()->create();
        Document::factory()->create(['user_id' => $user->id, 'status' => 'indexed', 'total_chunks' => 3]);
        Document::factory()->create(['user_id' => $other->id, 'total_chunks' => 999]);
        $conversation = $user->conversations()->create(['title' => 'Owned']);
        $conversation->messages()->create(['role' => 'user', 'content' => 'Question', 'status' => 'completed']);
        $conversation->messages()->create(['role' => 'assistant', 'content' => 'Answer', 'status' => 'answered', 'metrics' => ['execution_ms' => 40, 'input_tokens' => 100, 'output_tokens' => 10]]);
        $other->conversations()->create(['title' => 'Private'])->messages()->create(['role' => 'assistant', 'content' => 'Secret', 'status' => 'failed', 'metrics' => ['execution_ms' => 9999]]);
        $this->getJson('/api/dashboard')->assertUnauthorized();
        $this->actingAs($user, 'sanctum')->getJson('/api/dashboard')->assertOk()
            ->assertJsonPath('documents.total', 1)->assertJsonPath('documents.chunks', 3)
            ->assertJsonPath('questions', 1)->assertJsonPath('conversations', 1)
            ->assertJsonPath('averages.execution_ms', 40)->assertJsonPath('averages.embedding_ms', null)
            ->assertJsonPath('tokens.input_tokens', 100)->assertJsonPath('activity.0.questions', 1);
        $this->getJson('/api/dashboard?from=2000-01-01&to=2000-01-02')->assertOk()->assertJsonPath('questions', 0)->assertJsonPath('tokens.input_tokens', null);
        $this->getJson('/api/dashboard?to=2099-01-01')->assertOk();
        $this->getJson('/api/dashboard?from=2026-10-10&to=2026-01-01')->assertUnprocessable();
    }

    public function test_settings_allowlist_and_service_failures(): void
    {
        $this->actingAs(User::factory()->create(), 'sanctum');
        Http::fake(['ai.test/internal/dashboard' => Http::response(['embedding_model' => 'nomic-embed-text', 'api_key' => 'secret', 'services' => ['python' => true, 'qdrant' => true, 'credentials' => 'secret']])]);
        $this->getJson('/api/settings')->assertOk()->assertJsonPath('embedding_model', 'nomic-embed-text')->assertJsonMissingPath('api_key')->assertJsonMissingPath('services.credentials');
        Http::assertSent(fn ($request) => $request->hasHeader('Authorization', 'Bearer test-key'));
        Http::fake(['*' => Http::failedConnection()]);
        $this->getJson('/api/settings')->assertStatus(503)->assertJsonPath('services.python', false);
    }

    public function test_document_selection_rejects_other_users_and_pending_documents(): void
    {
        $user = User::factory()->create();
        $this->actingAs($user, 'sanctum');
        $conv = $user->conversations()->create(['title' => 'Scope']);
        $other = Document::factory()->create(['status' => 'indexed']);
        $pending = Document::factory()->create(['user_id' => $user->id, 'status' => 'pending']);
        foreach ([$other, $pending] as $doc) {
            $this->postJson('/api/conversations/'.$conv->id.'/preview', ['question' => 'Scope?', 'selected_document_ids' => [$doc->id]])->assertUnprocessable();
            $this->postJson('/api/conversations/'.$conv->id.'/ask', ['question' => 'Scope?', 'selected_document_ids' => [$doc->id]])->assertUnprocessable();
        }
        $this->postJson('/api/conversations/'.$conv->id.'/ask', ['question' => 'Scope?', 'selected_document_ids' => []])->assertOk()->assertJsonPath('data.status', 'insufficient_context');
        Http::assertNothingSent();
    }

    public function test_generation_options_and_search_validation(): void
    {
        $user = User::factory()->create();
        $this->actingAs($user, 'sanctum');
        $doc = Document::factory()->create(['user_id' => $user->id, 'status' => 'indexed', 'original_filename' => 'holiday.txt']);
        Document::factory()->create(['user_id' => $user->id, 'status' => 'pending', 'original_filename' => 'other.txt']);
        $this->getJson('/api/documents?search=holiday&status=indexed')->assertOk()->assertJsonCount(1, 'data')->assertJsonPath('data.0.id', $doc->id);
        $this->getJson('/api/documents?search=')->assertOk()->assertJsonCount(2, 'data');
        $this->getJson('/api/documents?status=invalid')->assertUnprocessable();
        $conv = $user->conversations()->create(['title' => 'Options']);
        Http::fake(['ai.test/rag/preview' => Http::response(['question' => 'Options?', 'sources' => [], 'retrieved_chunks' => [], 'messages' => [['role' => 'system', 'content' => 'Test']], 'metrics' => ['execution_ms' => 1], 'token_budget' => ['estimated' => true]])]);
        $this->postJson('/api/conversations/'.$conv->id.'/preview', ['question' => 'Options?', 'temperature' => 0.2, 'top_p' => 0.8, 'max_output_tokens' => 250])->assertOk();
        Http::assertSent(fn ($r) => $r['temperature'] === 0.2 && $r['top_p'] === 0.8 && $r['max_output_tokens'] === 250 && $r['document_ids'] === [$doc->id]);
        $this->postJson('/api/conversations/'.$conv->id.'/preview', ['question' => 'Options?', 'temperature' => 3])->assertUnprocessable();
    }
}
