<?php

namespace Tests\Feature;

use App\Enums\DocumentStatus;
use App\Exceptions\AiServiceException;
use App\Jobs\DeleteDocumentJob;
use App\Jobs\IndexDocumentJob;
use App\Models\Conversation;
use App\Models\Document;
use App\Models\MessageSource;
use App\Models\User;
use App\Services\AiServiceClient;
use Illuminate\Contracts\Queue\Job;
use Illuminate\Foundation\Testing\DatabaseMigrations;
use Illuminate\Http\Client\Factory;
use Illuminate\Http\UploadedFile;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Http;
use Illuminate\Support\Facades\Queue;
use Illuminate\Support\Facades\Storage;
use Illuminate\Support\Str;
use Tests\TestCase;

class KnowledgeHubTest extends TestCase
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
        config(['ai.api_key' => 'test-internal-key', 'ai.url' => 'http://ai.test']);
        Storage::fake('documents');
        Http::preventStrayRequests();
    }

    private function login(): User
    {
        $user = User::factory()->create();
        $this->actingAs($user, 'sanctum');

        return $user;
    }

    private function document(User $user, string $status = 'pending'): Document
    {
        $doc = Document::factory()->create(['user_id' => $user->id, 'status' => $status]);
        Storage::disk('documents')->put($doc->storage_path, 'Fictional employees receive twenty days annual leave.');

        return $doc;
    }

    private function answer(Document $doc): array
    {
        return ['question' => 'How many leave days?', 'status' => 'answered', 'answer' => 'Employees receive twenty days. [1]',
            'cited_source_ids' => [1], 'prompt_version' => 'test-v1', 'generation_model' => 'test-model',
            'metrics' => ['execution_ms' => 20.1, 'generation' => ['execution_ms' => 10.1]],
            'sources' => [['source_id' => 1, 'document_id' => $doc->id, 'chunk_id' => 'chunk-a', 'filename' => 'policy.txt', 'page_number' => null,
                'similarity' => 0.91, 'text' => 'Employees receive twenty days.']]];
    }

    public function test_register_login_token_logout_and_authentication(): void
    {
        $this->getJson('/api/documents')->assertUnauthorized();
        $data = ['name' => 'Learner', 'email' => 'learner@example.test', 'password' => 'learning-password', 'password_confirmation' => 'learning-password'];
        $token = $this->postJson('/api/register', $data)->assertCreated()->assertJsonMissingPath('user.password')->json('token');
        $this->withToken($token)->getJson('/api/me')->assertOk()->assertJsonPath('user.email', $data['email']);
        $this->withToken($token)->postJson('/api/logout')->assertNoContent();
        $this->assertDatabaseCount('personal_access_tokens', 0);
        $this->postJson('/api/login', ['email' => $data['email'], 'password' => 'wrong'])->assertUnprocessable();
        $this->postJson('/api/login', $data)->assertOk()->assertJsonStructure(['token']);
    }

    public function test_upload_private_storage_dispatch_and_download(): void
    {
        $user = $this->login();
        Queue::fake();
        $response = $this->post('/api/documents', ['file' => UploadedFile::fake()->createWithContent('policy.md', '# Fictional leave policy')], ['Accept' => 'application/json']);
        $response->assertStatus(202)->assertJsonPath('data.status', 'pending')->assertJsonMissingPath('data.storage_path');
        $doc = Document::findOrFail($response->json('data.id'));
        $this->assertSame($user->id, $doc->user_id);
        Storage::disk('documents')->assertExists($doc->storage_path);
        $this->assertSame(hash('sha256', '# Fictional leave policy'), $doc->content_hash);
        Queue::assertPushed(IndexDocumentJob::class, fn ($job) => $job->documentId === $doc->id && $job->afterCommit === true);
        $this->get('/api/documents/'.$doc->id.'/download')->assertDownload('policy.md');
        Http::assertNothingSent();
    }

    public function test_invalid_uploads_are_rejected(): void
    {
        $this->login();
        Queue::fake();
        foreach (['policy.exe', '../unsafe.txt', 'fake.pdf'] as $name) {
            $this->post('/api/documents', ['file' => UploadedFile::fake()->createWithContent($name, 'plain text')->mimeType('text/plain')], ['Accept' => 'application/json'])->assertUnprocessable();
        }
        config(['ai.max_upload_kb' => 1]);
        $this->post('/api/documents', ['file' => UploadedFile::fake()->createWithContent('large.txt', str_repeat('x', 2048))], ['Accept' => 'application/json'])->assertUnprocessable();
        $this->assertDatabaseCount('documents', 0);
        Queue::assertNothingPushed();
    }

    public function test_cross_user_documents_and_conversations_are_forbidden(): void
    {
        $owner = User::factory()->create();
        $doc = $this->document($owner);
        $conversation = Conversation::factory()->create(['user_id' => $owner->id]);
        $this->login();
        foreach (['', '/download'] as $suffix) {
            $this->getJson('/api/documents/'.$doc->id.$suffix)->assertForbidden();
        }
        $this->postJson('/api/documents/'.$doc->id.'/retry')->assertForbidden();
        $this->deleteJson('/api/documents/'.$doc->id)->assertForbidden();
        $this->getJson('/api/documents')->assertJsonCount(0, 'data');
        $this->getJson('/api/conversations/'.$conversation->id.'/messages')->assertForbidden();
        $this->postJson('/api/conversations/'.$conversation->id.'/ask', ['question' => 'hello'])->assertForbidden();
        $this->deleteJson('/api/conversations/'.$conversation->id)->assertForbidden();
        Http::assertNothingSent();
    }

    public function test_index_success_reuses_uuid_and_duplicate_job_is_noop(): void
    {
        $doc = $this->document($this->login());
        Http::fake(['ai.test/*' => Http::response(['document_id' => $doc->id, 'total_chunks' => 2, 'dimensions' => 768, 'embedding_model' => 'nomic-embed-text', 'metrics' => ['execution_ms' => 20]])]);
        $job = new IndexDocumentJob($doc->id);
        $job->handle(app(AiServiceClient::class));
        $job->handle(app(AiServiceClient::class));
        $this->assertSame(DocumentStatus::Indexed, $doc->fresh()->status);
        $this->assertSame(2, $doc->fresh()->total_chunks);
        $this->assertGreaterThanOrEqual(0, $doc->fresh()->indexing_ms);
        $this->assertNotNull($doc->fresh()->indexed_at);
        Http::assertSent(fn ($request) => $request->hasHeader('Authorization', 'Bearer test-internal-key') && collect($request->data())->firstWhere('name', 'document_id')['contents'] === $doc->id);
        Http::assertSentCount(1);
    }

    public function test_connection_failure_is_sanitized_and_retry_is_idempotent(): void
    {
        $doc = $this->document($this->login());
        Http::fake(['ai.test/*' => Http::failedConnection('secret test-internal-key')]);
        $job = new IndexDocumentJob($doc->id);
        try {
            $job->handle(app(AiServiceClient::class));
            $this->fail('Expected provider error');
        } catch (AiServiceException $e) {
            $job->failed($e);
        }
        $this->assertSame(DocumentStatus::Failed, $doc->fresh()->status);
        $this->assertStringNotContainsString('test-internal-key', $doc->fresh()->indexing_error);
        Queue::fake();
        $this->postJson('/api/documents/'.$doc->id.'/retry')->assertStatus(202)->assertJsonPath('data.status', 'pending');
        Queue::assertPushed(IndexDocumentJob::class);
        Http::swap(new Factory);
        Http::fake(['ai.test/*' => Http::response(['document_id' => $doc->id, 'total_chunks' => 2, 'dimensions' => 768, 'embedding_model' => 'nomic-embed-text', 'metrics' => ['execution_ms' => 20]])]);
        $job->handle(app(AiServiceClient::class));
        $this->assertSame(DocumentStatus::Indexed, $doc->fresh()->status);
        $this->assertSame(3, $job->tries);
        $this->assertSame([10, 30, 60], $job->backoff());
    }

    public function test_bad_index_response_never_marks_indexed(): void
    {
        $doc = $this->document($this->login());
        Http::fake(['ai.test/*' => Http::response(['document_id' => 'wrong', 'total_chunks' => 0])]);
        $job = new IndexDocumentJob($doc->id);
        try {
            $job->handle(app(AiServiceClient::class));
            $this->fail();
        } catch (AiServiceException $e) {
            $job->failed($e);
        }
        $this->assertSame(DocumentStatus::Failed, $doc->fresh()->status);
    }

    public function test_delete_cleans_remote_then_file_then_row_preserving_source_snapshot(): void
    {
        $doc = $this->document($this->login(), 'indexed');
        $source = MessageSource::factory()->create(['document_id' => $doc->id]);
        Queue::fake();
        $this->deleteJson('/api/documents/'.$doc->id)->assertStatus(202)->assertJsonPath('data.status', 'deleting');
        Queue::assertPushed(DeleteDocumentJob::class);
        Http::fake(['ai.test/*' => Http::response(['deleted_document' => $doc->id, 'deleted_chunks' => 2])]);
        $job = new DeleteDocumentJob($doc->id);
        $job->handle(app(AiServiceClient::class));
        $job->handle(app(AiServiceClient::class));
        $this->assertDatabaseMissing('documents', ['id' => $doc->id]);
        Storage::disk('documents')->assertMissing($doc->storage_path);
        $this->assertDatabaseHas('message_sources', ['id' => $source->id, 'document_id' => $doc->id]);
        Http::assertSentCount(1);
    }

    public function test_delete_failure_preserves_file_and_row_and_supports_retry_with_remote_404(): void
    {
        $doc = $this->document($this->login(), 'deleting');
        Http::fake(['ai.test/*' => Http::response(['detail' => 'private secret'], 503)]);
        $job = new DeleteDocumentJob($doc->id);
        try {
            $job->handle(app(AiServiceClient::class));
            $this->fail();
        } catch (AiServiceException $e) {
            $job->failed($e);
        }
        $this->assertSame(DocumentStatus::DeleteFailed, $doc->fresh()->status);
        Storage::disk('documents')->assertExists($doc->storage_path);
        Queue::fake();
        $this->deleteJson('/api/documents/'.$doc->id)->assertStatus(202);
        Http::swap(new Factory);
        Http::fake(['ai.test/*' => Http::response([], 404)]);
        $job->handle(app(AiServiceClient::class));
        $this->assertDatabaseMissing('documents', ['id' => $doc->id]);
    }

    public function test_index_job_skips_documents_already_deleting(): void
    {
        $doc = $this->document($this->login(), 'deleting');
        (new IndexDocumentJob($doc->id))->handle(app(AiServiceClient::class));
        Http::assertNothingSent();
    }

    public function test_rag_persists_question_answer_sources_metrics_and_only_owned_ids(): void
    {
        $user = $this->login();
        $doc = $this->document($user, 'indexed');
        $this->document(User::factory()->create(), 'indexed');
        $this->document($user, 'pending');
        $answer = $this->answer($doc);
        Http::fake(['ai.test/rag/ask' => Http::response($answer)]);
        $conversation = $this->postJson('/api/conversations', ['title' => 'Leave policies'])->assertCreated()->json('data.id');
        $this->postJson('/api/conversations/'.$conversation.'/ask', ['question' => $answer['question']])->assertOk()->assertJsonPath('data.status', 'answered')->assertJsonCount(1, 'data.sources');
        Http::assertSent(fn ($request) => $request['document_ids'] === [$doc->id] && ! $request->offsetExists('messages'));
        $this->assertDatabaseCount('messages', 2);
        $this->assertDatabaseCount('message_sources', 1);
        $this->getJson('/api/conversations/'.$conversation.'/messages')->assertOk()->assertJsonCount(2, 'data');
        $this->assertDatabaseHas('messages', ['role' => 'assistant', 'model' => 'test-model']);
        $this->deleteJson('/api/conversations/'.$conversation)->assertNoContent();
        $this->assertDatabaseCount('messages', 0);
        $this->assertDatabaseCount('message_sources', 0);
    }

    public function test_empty_authorized_documents_never_call_python(): void
    {
        $this->document(User::factory()->create(), 'indexed');
        $user = $this->login();
        $conversation = Conversation::factory()->create(['user_id' => $user->id]);
        $this->postJson('/api/conversations/'.$conversation->id.'/ask', ['question' => 'What is private?'])->assertOk()->assertJsonPath('data.status', 'insufficient_context')->assertJsonCount(0, 'data.sources');
        $this->postJson('/api/conversations/'.$conversation->id.'/preview', ['question' => 'What is private?'])->assertOk()->assertJsonPath('status', 'insufficient_context');
        Http::assertNothingSent();
    }

    public function test_unowned_returned_source_is_rejected_and_not_persisted(): void
    {
        $user = $this->login();
        $this->document($user, 'indexed');
        $other = $this->document(User::factory()->create(), 'indexed');
        $conversation = Conversation::factory()->create(['user_id' => $user->id]);
        Http::fake(['ai.test/*' => Http::response($this->answer($other))]);
        $this->postJson('/api/conversations/'.$conversation->id.'/ask', ['question' => 'How many leave days?'])->assertOk()->assertJsonPath('data.status', 'failed')->assertJsonMissing(['content' => 'Employees receive twenty days. [1]']);
        $this->assertDatabaseCount('message_sources', 0);
    }

    public function test_invalid_rag_and_connection_failure_are_saved_as_failed(): void
    {
        $user = $this->login();
        $doc = $this->document($user, 'indexed');
        $conversation = Conversation::factory()->create(['user_id' => $user->id]);
        $answer = $this->answer($doc);
        $answer['cited_source_ids'] = [99];
        Http::fake(['ai.test/*' => Http::response($answer)]);
        $this->postJson('/api/conversations/'.$conversation->id.'/ask', ['question' => $answer['question']])->assertOk()->assertJsonPath('data.status', 'failed');
        Http::swap(new Factory);
        Http::fake(['ai.test/*' => Http::failedConnection()]);
        $this->postJson('/api/conversations/'.$conversation->id.'/ask', ['question' => $answer['question']])->assertOk()->assertJsonPath('data.status', 'failed');
        $this->assertDatabaseCount('messages', 4);
        $this->assertDatabaseCount('message_sources', 0);
    }

    public function test_client_cannot_override_retrieval_scope_or_supply_history(): void
    {
        $user = $this->login();
        $conversation = Conversation::factory()->create(['user_id' => $user->id]);
        foreach (['document_ids' => ['other'], 'document_id' => 'other', 'messages' => [['role' => 'user', 'content' => 'secret']]] as $key => $value) {
            $this->postJson('/api/conversations/'.$conversation->id.'/ask', ['question' => 'hello', $key => $value])->assertUnprocessable();
        } Http::assertNothingSent();
    }

    public function test_database_queue_only_publishes_after_commit(): void
    {
        config(['queue.default' => 'database']);
        DB::beginTransaction();
        IndexDocumentJob::dispatch((string) Str::uuid())->afterCommit();
        $this->assertDatabaseCount('jobs', 0);
        DB::commit();
        $this->assertDatabaseCount('jobs', 1);
    }

    public function test_indexing_waits_for_another_mariadb_connection_lock(): void
    {
        $doc = $this->document($this->login());
        $connection = config('database.connections.mysql');
        $pdo = new \PDO('mysql:host='.$connection['host'].';port='.$connection['port'].';dbname='.$connection['database'], $connection['username'], $connection['password']);
        $name = 'hub-document:'.$doc->id;
        $statement = $pdo->prepare('SELECT GET_LOCK(?, 0)');
        $statement->execute([$name]);
        $this->assertSame(1, (int) $statement->fetchColumn());
        try {
            $job = new IndexDocumentJob($doc->id);
            $queued = \Mockery::mock(Job::class);
            $queued->shouldReceive('release')->once()->with(10);
            $job->setJob($queued);
            $job->handle(app(AiServiceClient::class));
            $this->assertSame(DocumentStatus::Pending, $doc->fresh()->status);
            Http::assertNothingSent();
        } finally {
            $statement = $pdo->prepare('SELECT RELEASE_LOCK(?)');
            $statement->execute([$name]);
        }
    }

    public function test_preview_rejects_unowned_retrieved_chunks_and_does_not_save_messages(): void
    {
        $user = $this->login();
        $doc = $this->document($user, 'indexed');
        $other = $this->document(User::factory()->create(), 'indexed');
        $conversation = Conversation::factory()->create(['user_id' => $user->id]);
        Http::fake(['ai.test/rag/preview' => Http::response([
            'question' => 'How many leave days?', 'sources' => $this->answer($doc)['sources'],
            'retrieved_chunks' => [['payload' => ['document_id' => $other->id]]],
            'messages' => [['role' => 'system', 'content' => 'test prompt']],
            'metrics' => ['execution_ms' => 1], 'token_budget' => ['context_window' => 8192],
        ])]);
        $this->postJson('/api/conversations/'.$conversation->id.'/preview', ['question' => 'How many leave days?'])->assertStatus(502);
        $this->assertDatabaseCount('messages', 0);
        Http::assertSent(fn ($request) => $request['document_ids'] === [$doc->id]);
    }

    public function test_missing_service_credentials_fail_closed(): void
    {
        config(['ai.api_key' => null]);
        $this->expectException(AiServiceException::class);
        app(AiServiceClient::class)->information('id');
    }
}
