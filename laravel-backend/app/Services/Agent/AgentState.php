<?php

namespace App\Services\Agent;

/** In-memory state of one run; every step is also saved to agent_steps as it happens. */
class AgentState
{
    /** @var array[] steps as sent back to Python */
    public array $payload = [];

    /** @var array<string, string> run-scoped reference => document UUID */
    public array $refs = [];

    /** @var array[] observations the model saw, for grounding */
    public array $observations = [];

    /** @var array[] successful steps, for the deterministic summary */
    public array $succeeded = [];

    /** @var array<string, true> tool + arguments already requested */
    public array $signatures = [];
}
