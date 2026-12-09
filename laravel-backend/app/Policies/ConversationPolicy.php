<?php

namespace App\Policies;

use App\Models\Conversation;
use App\Models\User;

class ConversationPolicy
{
    public function view(User $user, Conversation $record): bool
    {
        return $user->id === $record->user_id;
    }

    public function update(User $user, Conversation $record): bool
    {
        return $this->view($user, $record);
    }

    public function delete(User $user, Conversation $record): bool
    {
        return $this->view($user, $record);
    }
}
