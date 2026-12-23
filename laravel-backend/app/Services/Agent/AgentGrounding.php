<?php

namespace App\Services\Agent;

/**
 * Deterministic checks on a final answer, and the summary shown when a run stops early.
 *
 * A number or filename in the answer must appear in the question or in a tool result the
 * model saw. These are string checks: they catch invented counts and filenames, not every
 * wrong claim.
 */
class AgentGrounding
{
    private const DIGITS = ['٠' => '0', '١' => '1', '٢' => '2', '٣' => '3', '٤' => '4', '٥' => '5', '٦' => '6', '٧' => '7', '٨' => '8', '٩' => '9',
        '۰' => '0', '۱' => '1', '۲' => '2', '۳' => '3', '۴' => '4', '۵' => '5', '۶' => '6', '۷' => '7', '۸' => '8', '۹' => '9'];

    private const NUMBER = '/\d+(?:[.,]\d+)*/u';

    private const FILENAME = '/[\p{L}\p{N}_\-.()]+\.(?:pdf|docx|doc|txt|md|markdown)\b/iu';

    private static function western(string $text): string
    {
        return strtr($text, self::DIGITS);
    }

    /** @return string[] normalized numbers: "1,000" and "1000" are the same number. */
    private static function numbers(string $text): array
    {
        preg_match_all(self::NUMBER, self::western($text), $matches);

        return array_values(array_unique(array_map(fn ($n) => str_replace(',', '', $n), $matches[0])));
    }

    /**
     * @param  array[]  $observations  tool results exactly as the model saw them
     * @param  string[]  $ownFilenames  every filename of the run owner's documents
     * @return ?string null when grounded, otherwise a short reason
     */
    public static function check(string $answer, string $question, array $observations, array $ownFilenames): ?string
    {
        if (! $observations) {
            return 'no_successful_tool_result';
        }
        $evidence = $question."\n".implode("\n", array_map(fn ($o) => AgentTools::encode($o), $observations));
        // Results are JSON-encoded; compare against their decoded text too.
        $evidence .= "\n".implode("\n", array_map(fn ($o) => implode(' ', self::strings($o)), $observations));
        $allowed = array_flip(self::numbers($evidence));
        foreach (self::numbers($answer) as $number) {
            if (! isset($allowed[$number])) {
                return 'ungrounded_number: '.mb_substr($number, 0, 20);
            }
        }
        preg_match_all(self::FILENAME, $answer, $matches);
        foreach ($matches[0] as $filename) {
            if (! str_contains($evidence, $filename)) {
                return 'ungrounded_filename';
            }
        }
        foreach ($ownFilenames as $filename) {
            if ($filename !== '' && mb_strlen($filename) >= 4 && str_contains($answer, $filename) && ! str_contains($evidence, $filename)) {
                return 'ungrounded_filename';
            }
        }

        return null;
    }

    private static function strings(mixed $value): array
    {
        if (is_array($value)) {
            return array_merge(...array_map(fn ($v) => self::strings($v), array_values($value)) ?: [[]]);
        }

        return is_scalar($value) ? [(string) $value] : [];
    }

    private const REASONS = [
        'max_steps' => ['the step limit (%d steps) was reached', 'تم بلوغ الحد الأقصى للخطوات (%d)'],
        'timeout' => ['the time limit (%d seconds) was reached', 'تم بلوغ الحد الزمني (%d ثانية)'],
        'repeated_step' => ['the same tool call was requested twice', 'طُلب استدعاء الأداة نفسه مرتين'],
        'ungrounded_answer' => ['the drafted answer contained numbers or filenames not found in the tool results',
            'احتوت الإجابة المقترحة على أرقام أو أسماء ملفات غير موجودة في نتائج الأدوات'],
        'failed' => ['the AI service failed', 'تعذّر الوصول إلى خدمة الذكاء الاصطناعي'],
    ];

    private static function describe(string $tool, array $result): string
    {
        return match ($tool) {
            'count_documents' => $result['count'].' '.($result['count'] === 1 ? 'document' : 'documents')
                .($result['status'] ? " with status {$result['status']}" : ''),
            'list_documents' => $result['documents']
                ? implode(', ', array_map(fn ($d) => "{$d['filename']} ({$d['status']}, ".substr($d['uploaded_at'], 0, 10).')', $result['documents']))
                : 'no documents',
            'get_document_details' => "{$result['filename']}: {$result['status']}, uploaded ".substr($result['uploaded_at'], 0, 10)
                .", {$result['chunk_count']} chunks".($result['failure_reason'] ? ", failure reason: {$result['failure_reason']}" : ''),
            'search_documents' => $result['status'] === 'answered'
                ? 'answer: '.mb_substr($result['answer'], 0, 300).($result['sources'] ? ' (sources: '.implode(', ', array_unique(array_column($result['sources'], 'filename'))).')' : '')
                : 'no relevant information found',
            default => 'result recorded',
        };
    }

    /**
     * The deterministic answer for a run that did not complete. Built from saved results only.
     *
     * @param  array<int, array{number: int, tool: string, arguments: ?array, result: array}>  $succeeded
     */
    public static function summary(string $outcome, string $question, array $succeeded): string
    {
        $arabic = preg_match('/\p{Arabic}/u', $question) === 1;
        $limit = $outcome === 'timeout' ? config('agent.max_seconds') : config('agent.max_steps');
        $reason = sprintf(self::REASONS[$outcome][$arabic ? 1 : 0] ?? $outcome, $limit);
        $lines = [$arabic ? "توقف الوكيل مبكرًا ({$reason})، لذا هذه ليست إجابة كاملة." : "The agent stopped early ({$reason}), so this is not a complete answer."];
        $lines[] = $arabic ? 'ما تم العثور عليه:' : 'What was found:';
        foreach ($succeeded as $step) {
            $arguments = implode(', ', array_map(fn ($k, $v) => "{$k}: ".($v ?? 'any'), array_keys($step['arguments'] ?? []), $step['arguments'] ?? []));
            $lines[] = "- Step {$step['number']}, {$step['tool']}".($arguments ? " ({$arguments})" : '').': '.self::describe($step['tool'], $step['result']);
        }
        if (! $succeeded) {
            $lines[] = $arabic ? '- لا شيء: لم تُرجع أي أداة نتيجة.' : '- Nothing: no tool returned a result.';
        }
        $lines[] = $arabic ? 'ما تعذّر تحديده: إجابة كاملة وموثقة عن السؤال.' : 'Could not be determined: a complete, verified answer to the question.';

        return implode("\n", $lines);
    }
}
