import { useId, useState, type DragEvent } from 'react';
import { isApiError } from '../../api/errors';
import { cx } from '../../design/primitives';
import { workspaceCopy as copy } from '../../content/workspace';
import { checkPdf } from './upload-check';

/** Upload a PDF: a file picker that is also a drop zone. API errors (413/415) show with the API's own message. */
export function UploadDrop({ disabled, onUpload }: { disabled: boolean; onUpload: (file: File) => Promise<void> }) {
  const id = useId();
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const take = async (file: File | undefined) => {
    if (!file || disabled) return;
    const bad = checkPdf(file);
    setError(bad);
    if (bad) return;
    setBusy(file.name);
    try {
      await onUpload(file);
    } catch (e) {
      setError(isApiError(e) ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  };
  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    void take(e.dataTransfer.files[0]);
  };

  return (
    <div
      className={cx('ws-upload', over && 'ws-upload--over', disabled && 'ws-upload--off')}
      onDragOver={(e) => {
        e.preventDefault();
        if (!disabled) setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={onDrop}
    >
      <input
        id={id}
        type="file"
        accept="application/pdf,.pdf"
        className="sr-only"
        disabled={disabled || busy !== null}
        aria-describedby={`${id}-hint`}
        onChange={(e) => {
          void take(e.target.files?.[0]);
          e.target.value = '';
        }}
      />
      <label htmlFor={id} className="fn-btn fn-btn--ghost fn-btn--sm">
        {copy.upload}
      </label>
      <span id={`${id}-hint`} className="ws-dim">
        {busy ? copy.uploading(busy) : copy.uploadHint}
      </span>
      {error && (
        <p className="ws-upload__err" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
