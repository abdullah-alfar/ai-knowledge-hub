<?php

namespace Database\Factories;

use App\Models\User;
use Illuminate\Database\Eloquent\Factories\Factory;

class DocumentFactory extends Factory
{
    public function definition(): array
    {
        return ['user_id' => User::factory(), 'original_filename' => 'policy.txt', 'storage_path' => 'fixtures/'.fake()->uuid().'.txt', 'mime_type' => 'text/plain', 'file_size' => 100, 'content_hash' => hash('sha256', 'Fictional learning policy'), 'status' => 'pending', 'total_chunks' => 0];
    }
}
