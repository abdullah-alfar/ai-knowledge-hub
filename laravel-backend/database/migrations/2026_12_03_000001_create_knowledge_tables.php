<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        Schema::create('documents', function (Blueprint $table) {
            $table->uuid('id')->primary();
            $table->foreignId('user_id')->constrained()->restrictOnDelete();
            $table->string('original_filename');
            $table->string('storage_path');
            $table->string('mime_type');
            $table->unsignedBigInteger('file_size');
            $table->char('content_hash', 64);
            $table->string('status')->default('pending');
            $table->unsignedInteger('total_chunks')->default(0);
            $table->text('indexing_error')->nullable();
            $table->timestamp('indexed_at')->nullable();
            $table->timestamps();
            $table->index(['user_id', 'status']);
        });
        Schema::create('conversations', function (Blueprint $table) {
            $table->id();
            $table->foreignId('user_id')->constrained()->cascadeOnDelete();
            $table->string('title');
            $table->timestamps();
        });
        Schema::create('messages', function (Blueprint $table) {
            $table->id();
            $table->foreignId('conversation_id')->constrained()->cascadeOnDelete();
            $table->string('role');
            $table->text('content');
            $table->string('status');
            $table->string('model')->nullable();
            $table->string('prompt_version')->nullable();
            $table->json('metrics')->nullable();
            $table->timestamps();
        });
        Schema::create('message_sources', function (Blueprint $table) {
            $table->id();
            $table->foreignId('message_id')->constrained()->cascadeOnDelete();
            $table->unsignedInteger('source_id');
            // Historical snapshot: deliberately no FK to the deletable document row.
            $table->uuid('document_id')->index();
            $table->string('chunk_id');
            $table->string('filename');
            $table->unsignedInteger('page_number')->nullable();
            $table->double('similarity');
            $table->longText('source_text');
            $table->timestamps();
            $table->unique(['message_id', 'source_id']);
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('message_sources');
        Schema::dropIfExists('messages');
        Schema::dropIfExists('conversations');
        Schema::dropIfExists('documents');
    }
};
