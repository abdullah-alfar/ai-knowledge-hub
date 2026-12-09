<?php

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Requests\UploadDocumentRequest;
use App\Http\Resources\DocumentResource;
use App\Models\Document;
use App\Services\DocumentService;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Gate;
use Illuminate\Support\Facades\Storage;

class DocumentController extends Controller
{
    public function __construct(private DocumentService $documents) {}

    public function index(Request $request)
    {
        $data = $request->validate(['search' => 'sometimes|nullable|string|max:255', 'status' => 'sometimes|in:pending,processing,indexed,failed,deleting,delete_failed', 'page' => 'sometimes|integer|min:1']);

        return DocumentResource::collection($request->user()->documents()
            ->when($data['search'] ?? null, fn ($query, $value) => $query->where('original_filename', 'like', '%'.addcslashes($value, '%_\\').'%'))
            ->when($data['status'] ?? null, fn ($query, $value) => $query->where('status', $value))
            ->latest()->paginate(20)->withQueryString());
    }

    public function store(UploadDocumentRequest $request)
    {
        return (new DocumentResource($this->documents->upload($request->user(), $request->file('file'))))->response()->setStatusCode(202);
    }

    public function show(Document $document)
    {
        Gate::authorize('view', $document);

        return new DocumentResource($document);
    }

    public function download(Document $document)
    {
        Gate::authorize('view', $document);
        abort_unless(Storage::disk('documents')->exists($document->storage_path), 404, 'Original file unavailable.');

        return Storage::disk('documents')->download($document->storage_path, $document->original_filename);
    }

    public function retry(Document $document)
    {
        Gate::authorize('update', $document);

        return (new DocumentResource($this->documents->retry($document)))->response()->setStatusCode(202);
    }

    public function destroy(Document $document)
    {
        Gate::authorize('delete', $document);

        return (new DocumentResource($this->documents->delete($document)))->response()->setStatusCode(202);
    }
}
