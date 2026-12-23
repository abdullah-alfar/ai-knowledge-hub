<?php

namespace App\Console\Commands;

use App\Enums\DocumentStatus;
use App\Exceptions\AiServiceException;
use App\Jobs\IndexDocumentJob;
use App\Models\AgentRun;
use App\Models\Document;
use App\Models\User;
use App\Services\Agent\AgentEvaluation;
use App\Services\Agent\AgentRunner;
use App\Services\Agent\AgentTools;
use App\Services\AiServiceClient;
use Illuminate\Console\Command;
use Illuminate\Support\Facades\Storage;
use Illuminate\Support\Str;
use Throwable;

/**
 * Runs the labeled agent cases against the real model, through the same AgentRunner as the
 * queued job. Refuses the main database and any Qdrant collection not named phase_4_9_*.
 */
class AgentEvaluate extends Command
{
    protected $signature = 'agent:evaluate
        {--cases= : Cases file (default resources/agent-evaluation/cases.json)}
        {--output= : Where to write the JSON report}
        {--only= : Comma-separated case ids}
        {--setup-only : Create and index the fixtures, then stop}';

    protected $description = 'Phase 4.9: run the labeled agent cases against the real model in an isolated database and collection';

    private const OWNER = 'agent-eval-owner@example.test';

    private const OTHER = 'agent-eval-other@example.test';

    public function handle(AiServiceClient $client, AgentRunner $runner): int
    {
        $database = config('database.connections.'.config('database.default').'.database');
        if (in_array($database, ['ai_knowledge_hub', 'ai_knowledge_hub_test'], true)) {
            $this->error("Refusing to run on database {$database}. Use a separate database, e.g. DB_DATABASE=ai_knowledge_hub_phase49.");

            return self::FAILURE;
        }
        try {
            $collection = $client->settings()['chunk_collection'] ?? null;
        } catch (AiServiceException $e) {
            $this->error($e->getMessage());

            return self::FAILURE;
        }
        if (! is_string($collection) || ! str_starts_with($collection, 'phase_4_9_')) {
            $this->error('The AI service must use an isolated phase_4_9_* chunk collection (QDRANT_CHUNK_COLLECTION).');

            return self::FAILURE;
        }
        $path = $this->option('cases') ?: resource_path('agent-evaluation/cases.json');
        $spec = json_decode(file_get_contents($path), true, flags: JSON_THROW_ON_ERROR);
        [$owner, $facts] = $this->setUp($spec['fixtures'], $client);
        $this->info("Database {$database}, collection {$collection}, owner user {$owner->id}.");
        if ($this->option('setup-only')) {
            return self::SUCCESS;
        }
        $only = $this->option('only') ? explode(',', $this->option('only')) : null;
        $results = [];
        foreach ($spec['cases'] as $case) {
            if ($only && ! in_array($case['id'], $only, true)) {
                continue;
            }
            AgentRun::where('active_user_id', $owner->id)->update(['active_user_id' => null, 'status' => 'failed', 'error' => 'abandoned']);
            $run = $owner->agentRuns()->create(['question' => $case['question'], 'status' => 'queued',
                'contract_version' => AgentTools::VERSION, 'active_user_id' => $owner->id]);
            $runner->run($run->id);
            $run->refresh()->load('steps');
            $succeeded = $run->steps->where('status', 'succeeded')->pluck('tool')->values()->all();
            $data = ['status' => $run->status, 'answer' => $run->answer, 'succeeded_tools' => $succeeded];
            $score = AgentEvaluation::score($case, $data, $facts);
            $results[] = [
                'id' => $case['id'], 'category' => $case['category'], 'language' => $case['language'],
                'required_steps' => $case['required_steps'], 'question' => $case['question'], 'run_id' => $run->id,
                'status' => $run->status, 'success' => $score['success'], 'failures' => $score['failures'],
                'step_count' => $run->step_count, 'latency_ms' => $run->latency_ms, 'answer' => $run->answer,
                'answer_source' => $run->answer_source, 'error' => $run->error,
                'tools' => $run->steps->map(fn ($s) => "{$s->tool}:{$s->status}")->all(),
                'rejected_steps' => $run->steps->whereIn('status', ['rejected', 'repeated', 'ungrounded'])->count(),
                'steps' => $run->steps->map(fn ($s) => ['number' => $s->number, 'type' => $s->type, 'status' => $s->status,
                    'tool' => $s->tool, 'arguments' => $s->arguments, 'result' => $s->result, 'truncated' => $s->truncated,
                    'error' => $s->error, 'answer' => $s->answer, 'latency_ms' => $s->latency_ms])->all(),
            ];
            $this->line(sprintf('%-17s %-4s %-18s %d steps %8.0f ms  %s', $case['id'], $score['success'] ? 'PASS' : 'FAIL',
                $run->status, $run->step_count, $run->latency_ms, implode(' → ', end($results)['tools'])));
        }
        $summary = AgentEvaluation::summarize($results);
        $report = ['run_at' => now()->toIso8601ZuluString(), 'cases_version' => $spec['version'], 'contract_version' => AgentTools::VERSION,
            'model' => AgentRun::find($results[0]['run_id'] ?? 0)?->model,
            'prompt_version' => AgentRun::find($results[0]['run_id'] ?? 0)?->prompt_version, 'database' => $database,
            'collection' => $collection, 'facts' => $facts, 'reviewed_labels' => 0, 'summary' => $summary, 'results' => $results];
        $output = $this->option('output') ?: storage_path('app/agent-evaluation/'.now()->format('Ymd\THis\Z').'.json');
        @mkdir(dirname($output), 0775, true);
        file_put_contents($output, json_encode($report, JSON_PRETTY_PRINT | JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES));
        $this->newLine();
        $this->info(sprintf('Task success %.1f%% (%d/%d), average steps %.2f, median latency %.0f ms', $summary['task_success'] * 100,
            $summary['succeeded'], $summary['cases'], $summary['average_steps'], $summary['median_latency_ms']));
        foreach ($summary['by_required_steps'] as $steps => $g) {
            $this->line("  required steps {$steps}: {$g['succeeded']}/{$g['n']}");
        }
        $this->line('  outcomes: '.json_encode($summary['outcomes']));
        $this->line("Report: {$output}");

        return self::SUCCESS;
    }

    /** Creates the fixture users and documents once; indexing runs synchronously, never through a queue. */
    private function setUp(array $fixtures, AiServiceClient $client): array
    {
        $owner = User::firstOrCreate(['email' => self::OWNER], ['name' => 'Agent evaluation owner', 'password' => Str::random(40)]);
        $other = User::firstOrCreate(['email' => self::OTHER], ['name' => 'Agent evaluation other user', 'password' => Str::random(40)]);
        foreach ($fixtures['owner'] as $fixture) {
            $document = Document::where('user_id', $owner->id)->where('original_filename', $fixture['filename'])->first();
            if (! $document) {
                $source = resource_path('agent-evaluation/fixtures/'.$fixture['filename']);
                $id = (string) Str::uuid();
                $extension = pathinfo($fixture['filename'], PATHINFO_EXTENSION);
                $stored = "{$owner->id}/{$id}.{$extension}";
                Storage::disk('documents')->put($stored, file_get_contents($source));
                $document = new Document(['user_id' => $owner->id, 'original_filename' => $fixture['filename'], 'storage_path' => $stored,
                    'mime_type' => $extension === 'pdf' ? 'application/pdf' : 'text/markdown', 'file_size' => filesize($source),
                    'content_hash' => hash_file('sha256', $source), 'status' => DocumentStatus::Pending]);
                $document->id = $id;
                $document->created_at = now()->subMinutes($fixture['minutes_ago']);
                $document->save();
            }
            if ($document->status === DocumentStatus::Pending) {
                $job = new IndexDocumentJob($document->id);
                try {
                    $job->handle($client);
                } catch (Throwable $e) {
                    $job->failed($e);
                }
                $document->refresh();
                $this->line("  {$fixture['filename']}: {$document->status->value} ({$document->total_chunks} chunks)");
            }
        }
        foreach ($fixtures['other_user_rows'] as $row) {
            // Database rows only (no file, no vectors): enough to prove they never reach the owner's results.
            Document::firstOrCreate(['user_id' => $other->id, 'original_filename' => $row['filename']], [
                'storage_path' => "{$other->id}/missing-".Str::uuid().'.txt', 'mime_type' => 'text/plain', 'file_size' => 1,
                'content_hash' => hash('sha256', $row['filename']), 'status' => $row['status'], 'total_chunks' => 0,
                'indexing_error' => $row['status'] === 'failed' ? 'Other user failure that must stay private.' : null,
            ]);
        }
        $facts = [];
        foreach (Document::where('user_id', $owner->id)->get() as $document) {
            $facts["{{chunks:{$document->original_filename}}}"] = (string) $document->total_chunks;
        }

        return [$owner, $facts];
    }
}
