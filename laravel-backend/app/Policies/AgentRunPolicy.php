<?php

namespace App\Policies;

use App\Models\AgentRun;
use App\Models\User;

class AgentRunPolicy
{
    public function view(User $user, AgentRun $run): bool
    {
        return $user->id === $run->user_id;
    }
}
