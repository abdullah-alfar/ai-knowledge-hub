<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        Schema::create('agent_runs', function (Blueprint $table) {
            $table->id();
            $table->foreignId('user_id')->constrained()->cascadeOnDelete();
            $table->text('question');
            // queued, running, then one outcome: completed, max_steps, timeout, repeated_step, ungrounded_answer, failed.
            $table->string('status')->default('queued');
            $table->text('answer')->nullable();
            $table->string('answer_source')->nullable();
            $table->string('error')->nullable();
            // Run-scoped D1, D2… → document UUID map. Never sent to the model or the browser.
            $table->json('refs')->nullable();
            $table->unsignedTinyInteger('step_count')->default(0);
            $table->string('model')->nullable();
            $table->string('prompt_version')->nullable();
            $table->string('contract_version');
            $table->double('latency_ms')->nullable();
            // Set to user_id while queued/running; the unique index allows one active run per user.
            $table->unsignedBigInteger('active_user_id')->nullable()->unique();
            $table->timestamp('started_at')->nullable();
            $table->timestamp('finished_at')->nullable();
            $table->timestamps();
            $table->index(['user_id', 'created_at']);
        });
        Schema::create('agent_steps', function (Blueprint $table) {
            $table->id();
            $table->foreignId('agent_run_id')->constrained()->cascadeOnDelete();
            $table->unsignedTinyInteger('number');
            // tool_call or final.
            $table->string('type');
            // succeeded, error (executed, tool failed), rejected (never executed), repeated, ungrounded, accepted.
            $table->string('status');
            $table->string('tool')->nullable();
            $table->json('arguments')->nullable();
            // Full snapshot shown to the user; observation is what the model saw (possibly truncated).
            $table->json('result')->nullable();
            $table->json('observation')->nullable();
            $table->boolean('truncated')->default(false);
            $table->string('error')->nullable();
            $table->text('answer')->nullable();
            $table->json('latency_ms')->nullable();
            $table->timestamps();
            $table->unique(['agent_run_id', 'number']);
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('agent_steps');
        Schema::dropIfExists('agent_runs');
    }
};
