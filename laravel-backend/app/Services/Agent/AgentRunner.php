<?php

namespace App\Services\Agent;

use App\Exceptions\AiServiceException;
use App\Models\AgentRun;
use App\Models\AgentStep;
use App\Models\Document;
use App\Services\AiServiceClient;
use Throwable;

/**
 * The agent loop. Laravel owns it: Python only proposes the next step.
 *
 * Before every step the step and time limits are checked. A proposed call is validated
 * again here and is never executed when invalid, unknown, repeated or pointing at a
 * document reference that this run has not returned.
 */
class AgentRunner
{
    private const MESSAGES = [
        'unknown_tool' => 'Unknown tool. Use only count_documents, list_documents, get_document_details or search_documents.',
        'invalid_arguments' => 'Invalid arguments. Check the tool definition.',
        'multiple_tool_calls' => 'Call exactly one tool per reply.',
        'unknown_document_ref' => 'Unknown document_ref. Use only references returned by earlier tool results in this run.',
        'document_not_found' => 'That document no longer exists.',
        'document_not_indexed' => 'That document is not indexed, so it cannot be searched.',
        'too_many_documents' => 'Too many documents to search at once.',
        'search_unavailable' => 'Document search is unavailable right now.',
        'search_failed' => 'Document search could not produce a validated answer.',
        'final_answer_without_tool_result' => 'A final answer needs at least one successful tool result. Call a tool first.',
        'empty_response' => 'Empty reply. Call one tool or give the final answer.',
        'answer_too_long' => 'The final answer is too long. Keep it short.',
    ];

    public function __construct(private AiServiceClient $client, private AgentTools $tools) {}

    private static function ms(int $start): float
    {
        return round((hrtime(true) - $start) / 1e6, 1);
    }

    private static function object(?array $value): ?object
    {
        return $value === null ? null : (object) $value;
    }

    public function run(int $runId): void
    {
        // Atomic claim: a run is executed at most once, whatever the queue delivers.
        if (AgentRun::whereKey($runId)->where('status', 'queued')->update(['status' => 'running', 'started_at' => now()]) !== 1) {
            return;
        }
        $run = AgentRun::findOrFail($runId);
        $started = hrtime(true);
        $state = new AgentState;
        try {
            $this->loop($run, $state, $started);
        } catch (Throwable $e) {
            report($e);
            $this->finalize($run, 'failed', error: 'internal_error', state: $state, started: $started);
        }
    }

    private function loop(AgentRun $run, AgentState $state, int $started): void
    {
        $maxSteps = config('agent.max_steps');
        $maxSeconds = config('agent.max_seconds');
        $elapsed = fn () => (hrtime(true) - $started) / 1e9;
        for (; ;) {
            $number = count($state->payload) + 1;
            if ($number > $maxSteps) {
                $this->finalize($run, 'max_steps', state: $state, started: $started);

                return;
            }
            $remaining = $maxSeconds - $elapsed();
            if ($remaining < 1) {
                $this->finalize($run, 'timeout', state: $state, started: $started);

                return;
            }
            $t = hrtime(true);
            try {
                $decision = $this->client->agentStep($run->question, $state->payload, $remaining);
            } catch (AiServiceException) {
                $this->finalize($run, $elapsed() >= $maxSeconds ? 'timeout' : 'failed', error: 'ai_service_unavailable', state: $state, started: $started);

                return;
            }
            $latency = ['model' => self::ms($t), 'execution' => null];
            $run->forceFill(['model' => $decision['model'], 'prompt_version' => $decision['prompt_version']]);

            if ($decision['type'] === 'failed') {
                $this->finalize($run, 'failed', error: 'model_failed', state: $state, started: $started);

                return;
            }
            if ($decision['type'] === 'final') {
                if (! $state->observations) {
                    $this->save($run, $number, 'final', 'rejected', error: 'final_answer_without_tool_result', answer: $decision['answer'], latency: $latency);
                    $state->payload[] = ['type' => 'final', 'answer' => $decision['answer'],
                        'error' => self::MESSAGES['final_answer_without_tool_result']];

                    continue;
                }
                $own = Document::where('user_id', $run->user_id)->pluck('original_filename')->all();
                $reason = AgentGrounding::check($decision['answer'], $run->question, $state->observations, $own);
                if ($reason !== null) {
                    $this->save($run, $number, 'final', 'ungrounded', error: $reason, answer: $decision['answer'], latency: $latency);
                    $this->finalize($run, 'ungrounded_answer', error: $reason, state: $state, started: $started);

                    return;
                }
                $this->save($run, $number, 'final', 'accepted', answer: $decision['answer'], latency: $latency);
                $this->finalize($run, 'completed', answer: $decision['answer'], state: $state, started: $started);

                return;
            }
            if ($decision['type'] === 'invalid' && $decision['proposed_tool'] === null && in_array($decision['reason'], ['empty_response', 'answer_too_long'], true)) {
                $this->save($run, $number, 'final', 'rejected', error: $decision['reason'], latency: $latency);
                $state->payload[] = ['type' => 'final', 'answer' => '', 'error' => self::MESSAGES[$decision['reason']]];

                continue;
            }

            // A tool call, valid in Python's view or not. Laravel decides.
            $tool = $decision['type'] === 'tool_call' ? $decision['tool'] : $decision['proposed_tool'];
            $arguments = $decision['type'] === 'tool_call' ? $decision['arguments'] : $decision['proposed_arguments'];
            $signature = AgentTools::encode([$tool, $arguments ?? []]);
            if (isset($state->signatures[$signature])) {
                $this->save($run, $number, 'tool_call', 'repeated', tool: $tool, arguments: $arguments, error: 'repeated_step', latency: $latency);
                $this->finalize($run, 'repeated_step', state: $state, started: $started);

                return;
            }
            $state->signatures[$signature] = true;
            if ($decision['type'] === 'invalid') {
                $code = in_array($decision['reason'], ['unknown_tool', 'invalid_arguments', 'multiple_tool_calls'], true) ? $decision['reason'] : 'invalid_arguments';
                $this->reject($run, $state, $number, $tool, $arguments, $code, $decision['invalid_fields'], $latency);

                continue;
            }
            [$normalized, $code, $fields] = $this->tools->validate($tool, $arguments, $state->refs);
            if ($code !== null) {
                $this->reject($run, $state, $number, $tool, $arguments, $code, $fields, $latency);

                continue;
            }
            $remaining = $maxSeconds - $elapsed();
            if ($remaining < 1) {
                $this->finalize($run, 'timeout', state: $state, started: $started);

                return;
            }
            $t = hrtime(true);
            try {
                $result = $this->tools->execute($tool, $normalized, $run, $state->refs, $remaining);
            } catch (AgentToolError $e) {
                $latency['execution'] = self::ms($t);
                $this->save($run, $number, 'tool_call', 'error', tool: $tool, arguments: $normalized, error: $e->reason, latency: $latency);
                $state->payload[] = ['type' => 'tool_call', 'tool' => $tool, 'arguments' => self::object($normalized), 'error' => self::MESSAGES[$e->reason]];

                continue;
            }
            $latency['execution'] = self::ms($t);
            [$observation, $truncated] = AgentTools::observation($result);
            $this->save($run, $number, 'tool_call', 'succeeded', tool: $tool, arguments: $normalized, result: $result,
                observation: $observation, truncated: $truncated, latency: $latency);
            $state->observations[] = $observation;
            $state->succeeded[] = ['number' => $number, 'tool' => $tool, 'arguments' => $normalized, 'result' => $result];
            $state->payload[] = ['type' => 'tool_call', 'tool' => $tool, 'arguments' => self::object($normalized), 'observation' => $observation];
        }
    }

    private function reject(AgentRun $run, AgentState $state, int $number, ?string $tool, ?array $arguments, string $code, array $fields, array $latency): void
    {
        $name = $tool ?? 'unknown';
        if ($arguments !== null && mb_strlen(AgentTools::encode($arguments)) > 900) {
            $arguments = ['_omitted' => 'arguments too large'];
        }
        $this->save($run, $number, 'tool_call', 'rejected', tool: $name, arguments: $arguments, error: $code, latency: $latency);
        $message = self::MESSAGES[$code].($fields ? ' Fields: '.implode(', ', $fields).'.' : '');
        // Arguments are model output: replayed as the model's own call, bounded by Python's copy.
        $state->payload[] = ['type' => 'tool_call', 'tool' => $name, 'arguments' => self::object($arguments ?? []), 'error' => mb_substr($message, 0, 300)];
    }

    private function save(AgentRun $run, int $number, string $type, string $status, ?string $tool = null, ?array $arguments = null,
        ?array $result = null, ?array $observation = null, bool $truncated = false, ?string $error = null, ?string $answer = null, array $latency = []): void
    {
        AgentStep::create(['agent_run_id' => $run->id, 'number' => $number, 'type' => $type, 'status' => $status,
            'tool' => $tool === null ? null : mb_substr($tool, 0, 64), 'arguments' => $arguments, 'result' => $result,
            'observation' => $observation, 'truncated' => $truncated, 'error' => $error === null ? null : mb_substr($error, 0, 255),
            'answer' => $answer, 'latency_ms' => $latency]);
        $run->forceFill(['step_count' => $number])->save();
    }

    /** Ends a run exactly once. Anything but "completed" gets the deterministic summary. */
    public function finalize(AgentRun $run, string $outcome, ?string $answer = null, ?string $error = null, ?AgentState $state = null, ?int $started = null): void
    {
        $succeeded = $state?->succeeded ?? $run->steps()->where('status', 'succeeded')->get()
            ->map(fn (AgentStep $s) => ['number' => $s->number, 'tool' => $s->tool, 'arguments' => $s->arguments, 'result' => $s->result])->all();
        AgentRun::whereKey($run->id)->whereIn('status', AgentRun::ACTIVE)->update([
            'status' => $outcome,
            'answer' => $outcome === 'completed' ? $answer : AgentGrounding::summary($outcome, $run->question, $succeeded),
            'answer_source' => $outcome === 'completed' ? 'model' : 'summary',
            'error' => $error, 'refs' => $state ? AgentTools::encode((object) $state->refs) : $run->getRawOriginal('refs'),
            'step_count' => $run->steps()->count(), 'model' => $run->model, 'prompt_version' => $run->prompt_version,
            'latency_ms' => $started ? self::ms($started) : null, 'finished_at' => now(), 'active_user_id' => null,
            'updated_at' => now(),
        ]);
    }
}
