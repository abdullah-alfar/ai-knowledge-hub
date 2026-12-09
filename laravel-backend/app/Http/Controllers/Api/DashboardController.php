<?php

namespace App\Http\Controllers\Api;

use App\Exceptions\AiServiceException;
use App\Http\Controllers\Controller;
use App\Models\Message;
use App\Services\AiServiceClient;
use Illuminate\Http\Request;

class DashboardController extends Controller
{
    public function index(Request $request)
    {
        $dates = $request->validate(['from' => 'sometimes|date_format:Y-m-d', 'to' => 'sometimes|date_format:Y-m-d'.($request->filled('from') ? '|after_or_equal:from' : '')]);
        $query = Message::whereHas('conversation', fn ($q) => $q->where('user_id', $request->user()->id))
            ->when($dates['from'] ?? null, fn ($q, $date) => $q->whereDate('created_at', '>=', $date))
            ->when($dates['to'] ?? null, fn ($q, $date) => $q->whereDate('created_at', '<=', $date));
        $messages = $query->with('sources')->get();
        $answers = $messages->filter(fn ($m) => $m->role->value === 'assistant');
        $metric = fn ($key) => $answers->map(fn ($m) => data_get($m->metrics, $key))->filter(fn ($v) => is_numeric($v))->values();
        $averages = [];
        foreach (['embedding_ms', 'retrieval_ms', 'generation_ms', 'execution_ms'] as $key) {
            $averages[$key] = $metric($key)->avg();
        }
        $tokens = [];
        foreach (['input_tokens', 'output_tokens'] as $key) {
            $values = $metric($key);
            $tokens[$key] = $values->isEmpty() ? null : $values->sum();
        }
        $similarities = $answers->flatMap->sources->pluck('similarity')->filter(fn ($score) => is_numeric($score));
        $activity = $messages->groupBy(fn ($m) => $m->created_at->toDateString())->map(function ($day, $date) {
            $answers = $day->filter(fn ($m) => $m->role->value === 'assistant');
            $values = fn ($key) => $answers->map(fn ($m) => data_get($m->metrics, $key))->filter(fn ($v) => is_numeric($v));

            return ['date' => $date, 'questions' => $day->where('role.value', 'user')->count(),
                'input_tokens' => $values('input_tokens')->isEmpty() ? null : $values('input_tokens')->sum(),
                'output_tokens' => $values('output_tokens')->isEmpty() ? null : $values('output_tokens')->sum(),
                'execution_ms' => $values('execution_ms')->avg()];
        })->sortBy('date')->values();
        $documents = $request->user()->documents()->get();

        return response()->json([
            'documents' => ['total' => $documents->count(), 'chunks' => $documents->sum('total_chunks'),
                'statuses' => $documents->countBy(fn ($d) => $d->status->value)],
            'conversations' => $request->user()->conversations()->count(),
            'questions' => $messages->filter(fn ($m) => $m->role->value === 'user')->count(),
            'outcomes' => $answers->countBy('status'), 'averages' => $averages, 'tokens' => $tokens,
            'similarity' => ['average' => $similarities->avg(), 'minimum' => $similarities->min(), 'maximum' => $similarities->max(), 'count' => $similarities->count()],
            'activity' => $activity, 'range' => $dates,
        ]);
    }

    public function settings(AiServiceClient $client)
    {
        try {
            $result = $client->settings();
            $result['services'] = collect($result['services'] ?? [])->only(['python', 'ollama', 'qdrant'])->filter(fn ($value) => is_bool($value))->all();

            // Explicit allowlist: never proxy arbitrary infrastructure configuration.
            return response()->json(array_intersect_key($result, array_flip(['embedding_model', 'generation_model', 'dimensions', 'min_similarity', 'top_k', 'max_context_tokens', 'context_window', 'temperature', 'top_p', 'max_output_tokens', 'services'])));
        } catch (AiServiceException $e) {
            return response()->json(['services' => ['python' => false], 'message' => $e->getMessage()], 503);
        }
    }
}
