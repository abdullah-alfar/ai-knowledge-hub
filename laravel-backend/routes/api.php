<?php

use App\Http\Controllers\Api\AgentController;
use App\Http\Controllers\Api\AuthController;
use App\Http\Controllers\Api\ConversationController;
use App\Http\Controllers\Api\DashboardController;
use App\Http\Controllers\Api\DocumentController;
use App\Http\Controllers\Api\EvaluationController;
use Illuminate\Support\Facades\Route;

Route::post('/register', [AuthController::class, 'register'])->middleware('throttle:10,1');
Route::post('/login', [AuthController::class, 'login'])->middleware('throttle:10,1');
Route::middleware('auth:sanctum')->group(function () {
    Route::get('/dashboard', [DashboardController::class, 'index']);
    Route::get('/settings', [DashboardController::class, 'settings']);
    Route::get('/evaluation/runs', [EvaluationController::class, 'index']);
    Route::get('/evaluation/runs/{runId}', [EvaluationController::class, 'show']);
    Route::get('/me', [AuthController::class, 'me']);
    Route::post('/logout', [AuthController::class, 'logout']);
    Route::get('/documents', [DocumentController::class, 'index']);
    Route::post('/documents', [DocumentController::class, 'store']);
    Route::get('/documents/{document}', [DocumentController::class, 'show']);
    Route::get('/documents/{document}/download', [DocumentController::class, 'download']);
    Route::post('/documents/{document}/retry', [DocumentController::class, 'retry']);
    Route::delete('/documents/{document}', [DocumentController::class, 'destroy']);
    Route::get('/conversations', [ConversationController::class, 'index']);
    Route::post('/conversations', [ConversationController::class, 'store']);
    Route::get('/conversations/{conversation}/messages', [ConversationController::class, 'messages']);
    Route::post('/conversations/{conversation}/ask', [ConversationController::class, 'ask']);
    Route::post('/conversations/{conversation}/preview', [ConversationController::class, 'preview']);
    Route::delete('/conversations/{conversation}', [ConversationController::class, 'destroy']);
    Route::get('/agent/runs', [AgentController::class, 'index']);
    Route::post('/agent/runs', [AgentController::class, 'store'])->middleware('throttle:10,1');
    Route::get('/agent/runs/{agentRun}', [AgentController::class, 'show']);
});
