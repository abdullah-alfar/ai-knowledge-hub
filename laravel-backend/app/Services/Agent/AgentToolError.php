<?php

namespace App\Services\Agent;

/** A tool that was allowed but could not produce a result. The reason code is shown to the model. */
class AgentToolError extends \RuntimeException
{
    public function __construct(public readonly string $reason)
    {
        parent::__construct($reason);
    }
}
