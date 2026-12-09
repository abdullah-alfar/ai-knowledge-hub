<?php

namespace Database\Factories;

use App\Models\Message;
use Illuminate\Database\Eloquent\Factories\Factory;
use Illuminate\Support\Str;

class MessageSourceFactory extends Factory
{
    public function definition(): array
    {
        return ['message_id' => Message::factory(), 'source_id' => 1, 'document_id' => (string) Str::uuid(), 'chunk_id' => 'example-chunk', 'filename' => 'policy.txt', 'page_number' => null, 'similarity' => 0.8, 'source_text' => 'A fictional policy snapshot.'];
    }
}
