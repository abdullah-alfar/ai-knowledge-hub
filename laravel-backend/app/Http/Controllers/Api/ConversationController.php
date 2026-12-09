<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Requests\QuestionRequest;
use App\Http\Resources\MessageResource;
use App\Models\Conversation;
use App\Services\ChatService;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Gate;

class ConversationController extends Controller
{
    public function __construct(private ChatService $chat) {}

    public function index(Request $request)
    {
        return $request->user()->conversations()->latest('updated_at')->paginate(20);
    }

    public function store(Request $request)
    {
        $data = $request->validate(['title' => 'required|string|max:255']);

        return response()->json(['data' => $request->user()->conversations()->create($data)], 201);
    }

    public function messages(Conversation $conversation)
    {
        Gate::authorize('view', $conversation);

        return MessageResource::collection($conversation->messages()->with('sources')->paginate(50));
    }

    public function ask(QuestionRequest $request, Conversation $conversation)
    {
        Gate::authorize('update', $conversation);

        return (new MessageResource($this->chat->ask($conversation, $request->validated())))->response()->setStatusCode(200);
    }

    public function preview(QuestionRequest $request, Conversation $conversation)
    {
        Gate::authorize('view', $conversation);

        return response()->json($this->chat->preview($conversation, $request->validated()));
    }

    public function destroy(Conversation $conversation)
    {
        Gate::authorize('delete', $conversation);
        $conversation->delete();

        return response()->noContent();
    }
}
