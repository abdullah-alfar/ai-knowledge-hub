<?php

namespace Database\Seeders;

use App\Enums\DocumentStatus;
use App\Models\Conversation;
use App\Models\Document;
use App\Models\User;
use App\Services\ChatService;
use App\Services\DocumentService;
use Illuminate\Database\Seeder;
use Illuminate\Http\UploadedFile;

class LearningWorkflowSeeder extends Seeder
{
    public function run(): void
    {
        // Opt-in real fixtures: first seed queues a PDF; seed again after the worker.
        // Messages, metrics and source snapshots come only from the real AI service.
        if (! app()->environment('local') || ! filter_var(env('DEMO_SEED_WORKFLOW', false), FILTER_VALIDATE_BOOLEAN)) {
            return;
        }
        $user = User::where('email', env('DEMO_USER_EMAIL'))->firstOrFail();
        $document = Document::where('user_id', $user->id)->where('original_filename', 'policies.pdf')->first();
        if (! $document) {
            $path = base_path('../python-ai-service/examples/samples/policies.pdf');
            $document = app(DocumentService::class)->upload($user, new UploadedFile($path, 'policies.pdf', 'application/pdf', null, true));
        }
        $conversation = Conversation::firstOrCreate(['user_id' => $user->id, 'title' => 'Real seeded policy walkthrough']);
        if ($document->status === DocumentStatus::Indexed && ! $conversation->messages()->exists()) {
            app(ChatService::class)->ask($conversation, ['question' => 'How many vacation days do employees receive?']);
        }
    }
}
