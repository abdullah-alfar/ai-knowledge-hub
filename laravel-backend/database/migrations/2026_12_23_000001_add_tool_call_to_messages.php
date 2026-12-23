<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    // Additive and nullable: existing messages keep their data and render without a tool section.
    public function up(): void
    {
        Schema::table('messages', function (Blueprint $table) {
            $table->json('tool_call')->nullable()->after('metrics');
        });
    }

    public function down(): void
    {
        Schema::table('messages', function (Blueprint $table) {
            $table->dropColumn('tool_call');
        });
    }
};
