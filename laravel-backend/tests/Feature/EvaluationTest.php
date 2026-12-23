<?php

namespace Tests\Feature;

use App\Models\User;
use Illuminate\Foundation\Testing\DatabaseMigrations;
use Illuminate\Support\Facades\Http;
use Tests\TestCase;

class EvaluationTest extends TestCase
{
    use DatabaseMigrations;

    private const RUN = '20261222T070113Z-e2fd3a';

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

    public function test_requires_sanctum_authentication(): void
    {
        $this->getJson('/api/evaluation/runs')->assertUnauthorized();
        $this->getJson('/api/evaluation/runs/'.self::RUN)->assertUnauthorized();
        Http::assertNothingSent();
    }

    public function test_lists_and_shows_runs_with_the_internal_key(): void
    {
        $this->actingAs(User::factory()->create(), 'sanctum');
        Http::fake([
            'ai.test/internal/evaluation/runs' => Http::response(['runs' => [['run_id' => self::RUN, 'status' => 'completed']]]),
            'ai.test/internal/evaluation/runs/'.self::RUN => Http::response(['run_id' => self::RUN, 'results' => [], 'aggregates' => [], 'judge' => null]),
        ]);
        $this->getJson('/api/evaluation/runs')->assertOk()->assertJsonPath('runs.0.run_id', self::RUN);
        $this->getJson('/api/evaluation/runs/'.self::RUN)->assertOk()->assertJsonPath('run_id', self::RUN);
        Http::assertSent(fn ($request) => $request->hasHeader('Authorization', 'Bearer test-key') && $request->method() === 'GET');
    }

    public function test_rejects_path_traversal_before_proxying(): void
    {
        $this->actingAs(User::factory()->create(), 'sanctum');
        foreach (['..%2F..%2Fetc%2Fpasswd', '%2E%2E', 'secret', self::RUN.'.json', strtoupper(self::RUN)] as $id) {
            $this->getJson('/api/evaluation/runs/'.$id)->assertNotFound();
        }
        Http::assertNothingSent();
    }

    public function test_missing_runs_invalid_responses_and_outages(): void
    {
        $this->actingAs(User::factory()->create(), 'sanctum');
        Http::fake(['ai.test/internal/evaluation/runs/*' => Http::response(['detail' => 'Run not found'], 404)]);
        $this->getJson('/api/evaluation/runs/'.self::RUN)->assertNotFound();
        Http::fake(['ai.test/internal/evaluation/runs' => Http::response(['runs' => [['run_id' => '../x']]])]);
        $this->getJson('/api/evaluation/runs')->assertStatus(503);
        Http::fake(['*' => Http::failedConnection()]);
        $this->getJson('/api/evaluation/runs')->assertStatus(503)->assertJsonMissingPath('runs');
    }
}
