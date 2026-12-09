<?php

namespace Database\Seeders;

use App\Models\User;
use Illuminate\Database\Seeder;
use Illuminate\Support\Facades\Hash;

class DatabaseSeeder extends Seeder
{
    public function run(): void
    {
        // Creates no fictional indexed documents, generated answers, or credentials.
        // Set these explicitly for a local learning account; rerunning preserves its data.
        $email = env('DEMO_USER_EMAIL');
        $password = env('DEMO_USER_PASSWORD');
        if (app()->environment('local') && $email && is_string($password) && strlen($password) >= 12) {
            User::firstOrCreate(['email' => $email], ['name' => 'Local learner', 'password' => Hash::make($password)]);
            if (filter_var(env('DEMO_SEED_WORKFLOW', false), FILTER_VALIDATE_BOOLEAN)) {
                $this->call(LearningWorkflowSeeder::class);
            }
        }
    }
}
