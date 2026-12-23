<?php

namespace App\Services\Tools;

use App\Enums\DocumentStatus;
use App\Models\Document;
use Illuminate\Support\Facades\Validator;

/**
 * Laravel's own allowlist for read-only chat tools (contracts/tools.json).
 *
 * A model selection is only a proposal: names and arguments are re-validated here
 * and executed for the authenticated user only. No tool accepts a user, role, SQL or path.
 */
class DocumentTools
{
    public const VERSION = 'document-tools@1.0.0';

    public const LIMIT_MIN = 1;

    public const LIMIT_MAX = 10;

    public const LIMIT_DEFAULT = 5;

    /** Tool name => argument names. Order matches contracts/tools.json. */
    public const ALLOWLIST = [
        'count_documents' => ['status'],
        'list_documents' => ['status', 'limit'],
        'search_documents' => [],
    ];

    public static function statuses(): array
    {
        return array_map(fn (DocumentStatus $status) => $status->value, DocumentStatus::cases());
    }

    /** The contract as implemented here; a test asserts it equals contracts/tools.json. */
    public static function contract(): array
    {
        $tools = [];
        foreach (self::ALLOWLIST as $name => $arguments) {
            $spec = [];
            foreach ($arguments as $argument) {
                $spec[$argument] = $argument === 'status'
                    ? ['type' => 'string', 'enum_ref' => 'statuses', 'required' => false]
                    : ['type' => 'integer', 'minimum' => self::LIMIT_MIN, 'maximum' => self::LIMIT_MAX, 'default' => self::LIMIT_DEFAULT, 'required' => false];
            }
            $tools[$name] = ['executed_by' => $name === 'search_documents' ? 'rag' : 'laravel', 'arguments' => $spec];
        }

        return ['statuses' => self::statuses(), 'tools' => $tools];
    }

    /**
     * @return array{0: ?array, 1: ?string} [normalized arguments, rejection reason]
     */
    public function validate(mixed $name, mixed $arguments): array
    {
        if (! is_string($name) || ! array_key_exists($name, self::ALLOWLIST)) {
            return [null, 'unknown_tool'];
        }
        if (! is_array($arguments) || ($arguments !== [] && array_is_list($arguments))) {
            return [null, 'invalid_arguments'];
        }
        $allowed = self::ALLOWLIST[$name];
        if (array_diff(array_keys($arguments), $allowed)) {
            return [null, 'invalid_arguments'];
        }
        $rules = [];
        if (in_array('status', $allowed, true)) {
            $rules['status'] = ['nullable', 'string', 'in:'.implode(',', self::statuses())];
        }
        if (in_array('limit', $allowed, true)) {
            // Strict integer: reject "5", 5.0 and booleans the way Python's strict model does.
            $rules['limit'] = ['sometimes', 'integer', 'min:'.self::LIMIT_MIN, 'max:'.self::LIMIT_MAX,
                fn ($attribute, $value, $fail) => is_int($value) ? null : $fail('strict integer')];
        }
        if (Validator::make($arguments, $rules)->fails()) {
            return [null, 'invalid_arguments'];
        }
        $normalized = [];
        if (in_array('status', $allowed, true)) {
            $normalized['status'] = $arguments['status'] ?? null;
        }
        if (in_array('limit', $allowed, true)) {
            $normalized['limit'] = $arguments['limit'] ?? self::LIMIT_DEFAULT;
        }

        return [$normalized, null];
    }

    /** Executes count/list for exactly this user; returns only the fields the answer needs. */
    public function execute(string $name, array $arguments, int $userId): array
    {
        $query = Document::query()->where('user_id', $userId)
            ->when($arguments['status'] ?? null, fn ($q, $status) => $q->where('status', $status));

        return match ($name) {
            'count_documents' => ['count' => $query->count(), 'status' => $arguments['status']],
            'list_documents' => [
                'documents' => $query->orderByDesc('created_at')->orderByDesc('id')->limit($arguments['limit'])
                    ->get(['original_filename', 'status', 'created_at'])
                    ->map(fn (Document $d) => ['filename' => $d->original_filename, 'status' => $d->status->value,
                        'created_at' => $d->created_at->toIso8601ZuluString()])->all(),
                'status' => $arguments['status'], 'limit' => $arguments['limit'],
            ],
        };
    }

    /** Null when verified; otherwise why the deterministic template replaces the answer. */
    public function verify(string $answer, string $name, array $result): ?string
    {
        if ($name === 'count_documents') {
            $western = strtr($answer, array_combine(
                ['٠', '١', '٢', '٣', '٤', '٥', '٦', '٧', '٨', '٩', '۰', '۱', '۲', '۳', '۴', '۵', '۶', '۷', '۸', '۹'],
                ['0', '1', '2', '3', '4', '5', '6', '7', '8', '9', '0', '1', '2', '3', '4', '5', '6', '7', '8', '9'],
            ));

            return preg_match('/(?<![0-9])'.$result['count'].'(?![0-9])/u', $western) ? null : 'count_missing';
        }
        $missing = array_filter($result['documents'], fn ($d) => ! str_contains($answer, $d['filename']));

        return $missing ? 'filenames_missing:'.count($missing) : null;
    }

    public function template(string $question, string $name, array $result): string
    {
        $arabic = preg_match('/\p{Arabic}/u', $question) === 1;
        $status = $result['status'];
        if ($name === 'count_documents') {
            if ($arabic) {
                return "لديك {$result['count']} من المستندات".($status ? " بالحالة {$status}" : '').'.';
            }

            return "You have {$result['count']} ".($result['count'] === 1 ? 'document' : 'documents').($status ? " with status {$status}" : '').'.';
        }
        if (! $result['documents']) {
            return $arabic ? 'لا توجد لديك مستندات'.($status ? " بالحالة {$status}" : '').'.'
                : 'You have no documents'.($status ? " with status {$status}" : '').'.';
        }
        $items = implode(', ', array_map(fn ($d) => "{$d['filename']} ({$d['status']}, ".substr($d['created_at'], 0, 10).')', $result['documents']));

        return $arabic ? 'أحدث مستنداتك ('.count($result['documents'])."): {$items}."
            : 'Your '.count($result['documents'])." most recent documents: {$items}.";
    }
}
