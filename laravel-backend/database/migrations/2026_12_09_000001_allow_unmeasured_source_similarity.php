<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        Schema::table('message_sources', function (Blueprint $table) {
            $table->double('similarity')->nullable()->change();
        });
    }

    public function down(): void
    {
        // Keep nullable: reverting would destroy honest BM25 source snapshots.
        // Roll back the application without manufacturing missing cosine scores.
    }
};
