<?php

namespace App\Enums;

enum DocumentStatus: string
{
    case Pending = 'pending';
    case Processing = 'processing';
    case Indexed = 'indexed';
    case Failed = 'failed';
    case Deleting = 'deleting';
    case DeleteFailed = 'delete_failed';
}
