import { workspaceCopy as copy } from '../../content/workspace';

export const MAX_UPLOAD_BYTES = 50 * 1024 * 1024;

/** Client-side check before the upload leaves; the API checks again (413 file_too_large, 415 unsupported_media_type). */
export function checkPdf(file: File): string | null {
  const isPdf = file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf');
  if (!isPdf) return copy.uploadWrongType;
  if (file.size > MAX_UPLOAD_BYTES) return copy.uploadTooLarge;
  return null;
}
