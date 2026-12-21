import type { ErrorCode } from './schemas';

/** Client-side codes on top of the API's ErrorCode list. */
export type ClientErrorCode = 'network' | 'bad_response' | 'snapshot_read_only' | 'snapshot_missing' | 'aborted' | 'timeout';

/** Every failure the console can show: an API error envelope, a transport failure, or a snapshot limit. */
export class ApiError extends Error {
  readonly code: ErrorCode | ClientErrorCode;
  readonly status: number;
  readonly requestId: string | null;
  readonly details: unknown;

  constructor(code: ErrorCode | ClientErrorCode, message: string, status = 0, requestId: string | null = null, details?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.status = status;
    this.requestId = requestId;
    this.details = details;
  }
}

export const isApiError = (e: unknown): e is ApiError => e instanceof ApiError;
