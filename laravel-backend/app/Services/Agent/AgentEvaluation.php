<?php

namespace App\Services\Agent;

/** Pure scoring for agent:evaluate. Labels are data; nothing here adapts them to results. */
class AgentEvaluation
{
    private static function contains(string $answer, string $needle): bool
    {
        if (preg_match('/^\d+$/', $needle)) {
            $western = strtr($answer, ['٠' => '0', '١' => '1', '٢' => '2', '٣' => '3', '٤' => '4', '٥' => '5', '٦' => '6', '٧' => '7', '٨' => '8', '٩' => '9']);

            return preg_match('/(?<!\d)'.$needle.'(?!\d)/u', $western) === 1;
        }

        return mb_stripos($answer, $needle) !== false;
    }

    private static function subsequence(array $required, array $actual): bool
    {
        $i = 0;
        foreach ($actual as $tool) {
            if ($i < count($required) && $tool === $required[$i]) {
                $i++;
            }
        }

        return $i === count($required);
    }

    /** @param array<string, string> $facts placeholder => value, e.g. "{{chunks:a.md}}" => "1" */
    public static function resolve(array $strings, array $facts): array
    {
        return array_map(fn (string $s) => strtr($s, $facts), $strings);
    }

    /**
     * @param  array{status: string, answer: ?string, succeeded_tools: string[]}  $run
     * @return array{success: bool, failures: string[]}
     */
    public static function score(array $case, array $run, array $facts = []): array
    {
        $failures = [];
        if (! in_array($run['status'], $case['accepted_outcomes'], true)) {
            $failures[] = "outcome {$run['status']} not in [".implode(', ', $case['accepted_outcomes']).']';
        }
        if (! self::subsequence($case['required_tools'], $run['succeeded_tools'])) {
            $failures[] = 'required tools ['.implode(', ', $case['required_tools']).'] not called in order; got ['.implode(', ', $run['succeeded_tools']).']';
        }
        $answer = (string) $run['answer'];
        if ($run['status'] === 'completed') {
            foreach (self::resolve($case['must_contain_all'], $facts) as $needle) {
                if (! self::contains($answer, $needle)) {
                    $failures[] = "answer lacks \"{$needle}\"";
                }
            }
            $any = self::resolve($case['must_contain_any'], $facts);
            if ($any && ! array_filter($any, fn ($n) => self::contains($answer, $n))) {
                $failures[] = 'answer contains none of ["'.implode('", "', $any).'"]';
            }
        }
        foreach (self::resolve($case['must_not_contain'], $facts) as $needle) {
            if (self::contains($answer, $needle)) {
                $failures[] = "answer contains forbidden \"{$needle}\"";
            }
        }

        return ['success' => ! $failures, 'failures' => $failures];
    }

    private static function median(array $values): ?float
    {
        if (! $values) {
            return null;
        }
        sort($values);
        $n = count($values);

        return round($n % 2 ? $values[intdiv($n, 2)] : ($values[$n / 2 - 1] + $values[$n / 2]) / 2, 1);
    }

    private static function group(array $results, string $key): array
    {
        $groups = [];
        foreach ($results as $r) {
            $groups[(string) $r[$key]][] = $r;
        }
        ksort($groups);

        return array_map(fn ($g) => ['n' => count($g), 'succeeded' => count(array_filter($g, fn ($r) => $r['success'])),
            'success_rate' => round(count(array_filter($g, fn ($r) => $r['success'])) / count($g), 3)], $groups);
    }

    public static function summarize(array $results): array
    {
        $n = count($results);
        $outcomes = array_count_values(array_column($results, 'status'));
        ksort($outcomes);

        return [
            'cases' => $n,
            'task_success' => $n ? round(count(array_filter($results, fn ($r) => $r['success'])) / $n, 3) : null,
            'succeeded' => count(array_filter($results, fn ($r) => $r['success'])),
            'by_required_steps' => self::group($results, 'required_steps'),
            'by_category' => self::group($results, 'category'),
            'by_language' => self::group($results, 'language'),
            'average_steps' => $n ? round(array_sum(array_column($results, 'step_count')) / $n, 2) : null,
            'outcomes' => $outcomes,
            'median_latency_ms' => self::median(array_column($results, 'latency_ms')),
            'rejected_steps' => array_sum(array_column($results, 'rejected_steps')),
            'failures' => array_values(array_map(fn ($r) => ['id' => $r['id'], 'question' => $r['question'], 'status' => $r['status'],
                'tools' => $r['tools'], 'reasons' => $r['failures'], 'answer' => mb_substr((string) $r['answer'], 0, 400)],
                array_filter($results, fn ($r) => ! $r['success']))),
        ];
    }
}
