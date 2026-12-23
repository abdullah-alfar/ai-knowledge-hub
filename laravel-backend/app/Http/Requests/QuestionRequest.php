<?php

namespace App\Http\Requests;

use Illuminate\Foundation\Http\FormRequest;

class QuestionRequest extends FormRequest
{
    public function authorize(): bool
    {
        return true;
    }

    public function after(): array
    {
        return [function ($validator) {
            if ($validator->errors()->isNotEmpty()) {
                return;
            }
            $final = $this->input('final_top_k', $this->input('top_k', 5));
            if ($this->has('candidate_top_k') && $this->input('candidate_top_k') < $final) {
                $validator->errors()->add('candidate_top_k', 'Must be at least final_top_k (or top_k).');
            }
        }];
    }

    public function rules(): array
    {
        return [
            'retrieval_strategy' => 'sometimes|in:semantic,bm25,hybrid',
            'candidate_top_k' => 'sometimes|integer|min:1|max:64',
            'final_top_k' => 'sometimes|integer|min:1|max:64',
            'bm25_k1' => 'sometimes|numeric|gt:0|lte:10',
            'bm25_b' => 'sometimes|numeric|between:0,1',
            'rrf_k' => 'sometimes|integer|min:1|max:10000',
            'query_rewriting_enabled' => 'sometimes|boolean',
            'multi_query_enabled' => 'sometimes|boolean',
            'query_count' => 'sometimes|integer|between:1,5',
            'context_compression_enabled' => 'sometimes|boolean',
            'compression_min_similarity' => 'sometimes|numeric|between:-1,1',
            'compression_target_ratio' => 'sometimes|numeric|gt:0|lte:1',
            'compression_min_sentences' => 'sometimes|integer|between:1,32',
            'reranking_enabled' => 'sometimes|boolean',
            // Opt-in so RAG Playground and existing API clients keep their RAG-only behavior.
            'tool_routing' => 'sometimes|boolean',
            'question' => 'required|string|max:4000', 'top_k' => 'sometimes|integer|min:1|max:64',
            'min_similarity' => 'sometimes|numeric|between:-1,1', 'max_context_tokens' => 'sometimes|integer|min:1|max:32768',
            'filters' => 'sometimes|array:department,category', 'filters.department' => 'sometimes|nullable|string|max:200',
            'filters.category' => 'sometimes|nullable|string|max:200',
            'selected_document_ids' => 'sometimes|array|max:1000', 'selected_document_ids.*' => 'required|uuid|distinct',
            'temperature' => 'sometimes|numeric|between:0,2', 'top_p' => 'sometimes|numeric|gt:0|lte:1',
            'max_output_tokens' => 'sometimes|integer|min:1|max:32767',
            'document_id' => 'prohibited', 'document_ids' => 'prohibited', 'messages' => 'prohibited',
        ];
    }
}
