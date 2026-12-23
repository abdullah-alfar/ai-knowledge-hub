<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Resources\AgentRunResource;
use App\Jobs\RunAgentJob;
use App\Models\AgentRun;
use App\Services\Agent\AgentRunner;
use App\Services\Agent\AgentTools;
use Illuminate\Database\UniqueConstraintViolationException;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Gate;

class AgentController extends Controller
{
    public function index(Request $request)
    {
        return AgentRunResource::collection($request->user()->agentRuns()->latest('id')->paginate(20));
    }

    public function show(AgentRun $agentRun)
    {
        Gate::authorize('view', $agentRun);

        return new AgentRunResource($agentRun->load('steps'));
    }

    public function store(Request $request, AgentRunner $runner)
    {
        // The owner comes only from Sanctum; nothing in the body can name a user or widen scope.
        $data = $request->validate(['question' => 'required|string|max:4000',
            'user_id' => 'prohibited', 'document_ids' => 'prohibited', 'max_steps' => 'prohibited', 'tools' => 'prohibited']);
        $user = $request->user();
        // A worker killed without running failed() must not block the user forever.
        AgentRun::where('active_user_id', $user->id)->where('updated_at', '<', now()->subSeconds(config('agent.stale_after')))
            ->get()->each(fn (AgentRun $run) => $runner->finalize($run, 'failed', error: 'abandoned'));
        try {
            $run = DB::transaction(function () use ($user, $data) {
                $run = $user->agentRuns()->create(['question' => $data['question'], 'status' => 'queued',
                    'contract_version' => AgentTools::VERSION, 'active_user_id' => $user->id]);
                RunAgentJob::dispatch($run->id);

                return $run;
            });
        } catch (UniqueConstraintViolationException) {
            abort(409, 'You already have an agent run in progress. Wait for it to finish.');
        }

        return (new AgentRunResource($run->fresh()->load('steps')))->response()->setStatusCode(202);
    }
}
