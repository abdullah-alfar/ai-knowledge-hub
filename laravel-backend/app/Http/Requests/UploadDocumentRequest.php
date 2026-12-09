<?php

namespace App\Http\Requests;

use Illuminate\Foundation\Http\FormRequest;

class UploadDocumentRequest extends FormRequest
{
    public function authorize(): bool
    {
        return true;
    }

    public function rules(): array
    {
        return ['file' => ['required', 'file', 'max:'.config('ai.max_upload_kb'), function ($attribute, $file, $fail) {
            $name = $file->getClientOriginalName();
            // Symfony removes directory components; inspect the original name too.
            $original = $this->files->get('file')?->getClientOriginalPath() ?? $file->getClientOriginalPath();
            if (strlen($name) > 255 || preg_match('/[\\\\\/\x00-\x1f\x7f]/', $original) || str_contains($name, '..') || trim($name) === '') {
                $fail('Use a safe filename without paths or control characters.');

                return;
            }
            $types = [
                'pdf' => ['application/pdf'],
                'docx' => ['application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'application/zip'],
                'txt' => ['text/plain'], 'md' => ['text/plain', 'text/markdown'],
            ];
            $extension = strtolower(pathinfo($name, PATHINFO_EXTENSION));
            if (! isset($types[$extension]) || ! in_array($file->getMimeType(), $types[$extension], true)) {
                $fail('Only PDF, DOCX, TXT and Markdown files with matching content types are supported.');
            }
        }]];
    }
}
